import json
import subprocess
import sys
from pathlib import Path

import pytest

from workflow import service
from workflow.models import Run, Workspace

PACK = Path(__file__).resolve().parents[2] / "scripts" / "pack.py"


@pytest.fixture
def submission(owner, client, tmp_path, monkeypatch):
    client.force_login(owner.user)
    monkeypatch.chdir(tmp_path)
    subprocess.run(["git", "init", "-q"], check=True)
    subprocess.run(["git", "config", "core.autocrlf", "false"], check=True)
    Path("fee.js").write_bytes(b"function calculate(n) {\r\n  return n;\r\n}")
    subprocess.run(["git", "add", "fee.js"], check=True)
    subprocess.run(
        [
            "git",
            "-c",
            "user.name=Tester",
            "-c",
            "user.email=test@example.org",
            "commit",
            "-qm",
            "test(fee): record baseline",
        ],
        check=True,
    )
    Path("fee.js").write_bytes(b"function calculate(n) {\r\n  return Math.min(n, 50);\r\n}\r\n")
    Path("cases.json").write_text('{"fee.js":[[49,49],[50,50],[51,50]]}')
    return json.loads(
        subprocess.check_output(
            [sys.executable, PACK, "cases.json", "--goal", "Cap the fee at 50 cents"]
        )
    )


def start(client, submission):
    response = client.post("/api/runs/review", submission, content_type="application/json")
    assert response.status_code == 200, response.content
    assert response.json()["base_commit"] == submission["base_commit"]
    return "/api/runs/" + response.json()["id"]


def test_apply_reviewed_bytes_from_clean_checkout(client, submission, owner):
    url = start(client, submission)
    assert service.work_once()
    assert client.get(url).json()["state"] == "review"
    assert client.get(url + "/patch").status_code == 404
    client.post(url + "/decision", {"approve": True}, content_type="application/json")
    response = client.get(url + "/patch")
    assert response.status_code == 200
    assert b"No newline at end of file" in response.content
    expected = Path("fee.js").read_bytes()
    subprocess.run(["git", "restore", "fee.js"], check=True)
    for options in (["--check"], ["--index"]):
        subprocess.run(["git", "apply", *options, "-"], input=response.content, check=True)
    assert Path("fee.js").read_bytes() == expected
    from workflow.models import Tenant

    owner.tenant = Tenant.objects.create(name="other")
    owner.save()
    assert client.get(url + "/patch").status_code == 404


def test_immutable_submission_stops_at_first_counterexample(client, submission):
    submission["proposals"]["fee.js"] = "function calculate(n) { return n; }"
    url = start(client, submission)
    assert service.work_once()
    assert not service.work_once()
    detail = client.get(url).json()
    change = detail["changes"][0]
    assert detail["state"] == "failed"
    assert (change["attempt"], change["reason"], change["passed"]) == (1, "tests_failed", 2)
    assert change["diff"]
    assert client.get(url + "/patch").status_code == 404


@pytest.mark.parametrize("path", ["extra.js", "../fee.js", "Fee.js"])
def test_path_mismatch_leaves_no_workspace(client, submission, path):
    submission["proposals"][path] = "extra"
    response = client.post("/api/runs/review", submission, content_type="application/json")
    assert response.status_code == 409
    assert not Workspace.objects.exists()
    assert not Run.objects.exists()
