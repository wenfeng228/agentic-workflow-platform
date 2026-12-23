import io
import zipfile
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

import pytest
import redis
from django.db import connection, connections
from django.test import Client
from pydantic import ValidationError

from workflow import agents, gateway, quota, service
from workflow.errors import Denied
from workflow.models import Member, Run, Tenant
from workflow.projects import CHECKOUT, Project, create_workspace
from workflow.sandbox import verify, verify_bundle


def test_tenant_scope_and_archive(run, client, owner, django_user_model, monkeypatch):
    url = f"/api/runs/{run.pk}"
    assert client.get(url).status_code == 401
    stranger = django_user_model.objects.create_user("outsider")
    Member.objects.create(
        user=stranger, tenant=Tenant.objects.create(name="other"), can_review=True
    )
    client.force_login(stranger)
    assert client.get(url).status_code == 404
    assert (
        client.post(
            url + "/decision", {"approve": True}, content_type="application/json"
        ).status_code
        == 404
    )
    client.force_login(owner.user)
    assert client.get(url + "/archive").status_code == 404
    monkeypatch.setattr(gateway, "check", AsyncMock(return_value=4))
    service.work_once()
    service.work_once()
    owner.can_review = False
    owner.save()
    assert (
        client.post(
            url + "/decision", {"approve": True}, content_type="application/json"
        ).status_code
        == 403
    )
    owner.can_review = True
    owner.save()
    service.decide(run.pk, owner, True)
    run.workspace.files.update(content="later revision")
    response = client.get(url + "/archive")
    with zipfile.ZipFile(io.BytesIO(b"".join(response.streaming_content))) as bundle:
        assert set(bundle.namelist()) == {
            "cases.json",
            "versions.json",
            "verify.py",
            "shipping.js",
            "discount.js",
        }
        assert b">= 5000" in bundle.read("shipping.js")


def test_no_local_identity_or_csrf_bypass_in_server_mode(owner):
    client = Client(enforce_csrf_checks=True)
    assert client.get("/").status_code == 302
    client.force_login(owner.user)
    assert client.post("/api/runs/sample", {}, content_type="application/json").status_code == 403


def test_local_quota_is_shared_only_within_tenant(owner, settings):
    settings.REDIS_URL = None
    settings.TOOL_LIMIT = 1
    quota.consume(owner.tenant_id)
    with pytest.raises(Denied, match="quota_exceeded"):
        quota.consume(owner.tenant_id)
    quota.consume(Tenant.objects.create(name="separate").pk)


def test_redis_quota_is_atomic(settings):
    if not settings.REDIS_URL:
        pytest.skip("Requires an isolated Redis instance")
    settings.TOOL_LIMIT = 5
    namespace = uuid4().hex

    def consume(_):
        try:
            quota.consume(namespace)
            return True
        except Denied as error:
            assert error.code == "quota_exceeded"
            return False

    with ThreadPoolExecutor(max_workers=8) as pool:
        assert sum(pool.map(consume, range(24))) == 5


def test_redis_quota_rolls_over_using_server_clock(settings):
    if not settings.REDIS_URL:
        pytest.skip("Requires an isolated Redis instance")
    settings.TOOL_LIMIT = 1
    namespace = uuid4().hex
    conn = quota.client(settings.REDIS_URL)
    key = f"relay:tool:v2:{namespace}"
    previous = conn.time()[0] // 60 - 1
    conn.hset(key, mapping={"window": previous, "calls": 100})
    try:
        # A stale bucket resets at the Redis server clock boundary.
        quota.consume(namespace)
        with pytest.raises(Denied, match="quota_exceeded"):
            quota.consume(namespace)
        assert conn.ttl(key) > 0
    finally:
        conn.delete(key)


def test_quota_outage_fails_closed(settings, monkeypatch):
    settings.REDIS_URL = "redis://localhost"
    monkeypatch.setattr(quota, "client", Mock(side_effect=redis.ConnectionError()))
    with pytest.raises(Denied, match="quota_unavailable"):
        quota.consume(1)


@pytest.mark.django_db(transaction=True)
def test_parallel_claims_do_not_share_files(run):
    if connection.vendor != "postgresql":
        pytest.skip("Requires PostgreSQL row locks")

    def claim(_):
        try:
            return service.claim()
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=6) as pool:
        claimed = [task for task in pool.map(claim, range(6)) if task]
    assert len(claimed) == len({task.source_id for task in claimed}) == 2


def test_sandbox_timeout_host_isolation_and_real_checks():
    assert verify("function calculate() { while (true) {} }", [[1, 1]]) == 0
    assert verify("function calculate() { return process.pid; }", [[1, 1]]) == 0
    for file in CHECKOUT.files:
        assert verify(file.content, file.cases) < len(file.cases)


@pytest.mark.django_db(transaction=True)
def test_parallel_approvals_have_one_receipt(run, owner, monkeypatch):
    if connection.vendor != "postgresql":
        pytest.skip("Requires PostgreSQL row locks")
    monkeypatch.setattr(gateway, "check", AsyncMock(return_value=4))
    service.work_once()
    service.work_once()

    def approve(_):
        try:
            return service.decide(run.pk, owner, True).state
        except Denied as error:
            return error.code
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(approve, range(2))) == ["already_decided", "published"]
    assert run.effects.filter(key="published").count() == 1
    assert set(run.workspace.files.values_list("version", flat=True)) == {2}


def test_manifest_rejects_untrusted_paths():
    data = CHECKOUT.model_dump()
    data["files"][0]["path"] = "../source.js"
    with pytest.raises(ValidationError):
        Project.model_validate(data)


def test_provider_opt_in_and_structured_call(owner, settings, monkeypatch):
    workspace = create_workspace(owner.tenant)
    with pytest.raises(Denied, match="model_disabled"):
        service.launch(owner, workspace, live=True)
    settings.MODEL = "test-model"
    run = service.launch(owner, workspace, live=True)
    task = service.claim()
    agent = Mock()
    monkeypatch.setattr(agents.boto3, "client", Mock(return_value=agent))
    agent.converse.return_value = {"stopReason": "end_turn", "output": {"message": {"content": []}}}
    with pytest.raises(Denied, match="invalid_response"):
        agents.propose(task)
    assert agent.converse.call_args.kwargs["modelId"] == run.model
    assert agent.converse.call_args.kwargs["toolConfig"]["tools"][0]["toolSpec"]["name"] == "verify"
    assert Run.objects.count() == 1


def test_exported_verifier_checks_sources_without_host_access(tmp_path):
    (tmp_path / "cases.json").write_text('{"example.js": [[1, 2]]}')
    source = tmp_path / "example.js"
    source.write_text("function calculate(input) { return input + 1; }")
    verify_bundle(tmp_path)
    source.write_text("function calculate() { return process.pid; }")
    with pytest.raises(SystemExit, match="test failed"):
        verify_bundle(tmp_path)


def test_manifest_rejects_32bit_overflow():
    data = CHECKOUT.model_dump()
    data["files"][0]["cases"] = [[2**31, 0]]
    with pytest.raises(ValidationError):
        Project.model_validate(data)
