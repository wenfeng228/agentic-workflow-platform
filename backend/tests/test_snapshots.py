import io
import json
import zipfile
from unittest.mock import AsyncMock

import pytest

from workflow import gateway, service
from workflow.errors import Denied
from workflow.models import Run


@pytest.fixture
def reviewed(run, monkeypatch):
    monkeypatch.setattr(gateway, "check", AsyncMock(return_value=4))
    assert service.work_once() and service.work_once()
    run.refresh_from_db()
    assert run.state == Run.State.REVIEW
    return run


def test_same_size_test_change_invalidates_approval(reviewed, owner):
    files = reviewed.workspace.files.order_by("pk")
    files.filter(pk=files.last().pk).update(cases=[[0, 0]] * 4)
    with pytest.raises(Denied, match="version_conflict"):
        service.decide(reviewed.pk, owner, True)
    assert set(files.values_list("version", flat=True)) == {1}
    assert not reviewed.effects.filter(key="published").exists()


def test_export_and_review_survive_workspace_edits(reviewed, owner, client):
    service.decide(reviewed.pk, owner, True)
    original = reviewed.workspace.files.get(path="shipping.js")
    reviewed.workspace.files.filter(pk=original.pk).update(path="renamed.js", cases=[[1, 2]])
    client.force_login(owner.user)
    url = f"/api/runs/{reviewed.pk}"
    detail = client.get(url).json()
    assert detail["changes"][0]["path"] == original.path
    assert detail["changes"][0]["total"] == len(original.cases)
    assert any(event["path"] == original.path for event in detail["events"])
    response = client.get(url + "/archive")
    with zipfile.ZipFile(io.BytesIO(b"".join(response.streaming_content))) as bundle:
        assert json.loads(bundle.read("cases.json"))[original.path] == original.cases
        assert original.path in bundle.namelist()


def test_receipt_covers_case_order_versions_and_source_bytes(reviewed, owner, client, tmp_path):
    from workflow.sandbox import verify_bundle

    service.decide(reviewed.pk, owner, True)
    client.force_login(owner.user)
    url = f"/api/runs/{reviewed.pk}"
    expected = client.get(url).json()["receipt"]
    response = client.get(url + "/archive")
    with zipfile.ZipFile(io.BytesIO(b"".join(response.streaming_content))) as archive:
        archive.extractall(tmp_path)
    verify_bundle(tmp_path, expected)
    for name in ("shipping.js", "versions.json", "cases.json"):
        path = tmp_path / name
        original = path.read_bytes()
        if name == "shipping.js":
            path.write_bytes(original + b"\n")
        else:
            data = json.loads(original)
            if name == "cases.json":
                data["shipping.js"].reverse()
            else:
                data["shipping.js"] += 1
            path.write_text(json.dumps(data))
        with pytest.raises(SystemExit, match="receipt mismatch"):
            verify_bundle(tmp_path, expected)
        path.write_bytes(original)
