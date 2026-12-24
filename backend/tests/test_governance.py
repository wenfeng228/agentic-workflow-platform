from datetime import timedelta
from unittest.mock import AsyncMock, Mock

import pytest
from django.utils import timezone

from workflow import agents, gateway, service
from workflow.errors import Denied
from workflow.models import Run, Source, Task


def expire(task):
    Source.objects.filter(pk=task.source_id).update(expires=timezone.now() - timedelta(seconds=1))


def test_old_holder_cannot_write_after_takeover(run):
    first = service.start_test(service.claim())
    other = service.claim()
    assert first.source_id != other.source_id
    expire(first)
    new = service.claim()
    assert new.pk == first.pk and new.token > first.token
    with pytest.raises(Denied, match="stale_lease"):
        service.stage(first, "obsolete", 4)
    first.refresh_from_db()
    assert not first.candidate and not run.effects.exists()
    assert first.token == new.token and first.step == Task.Step.GENERATE


def test_database_rejects_lease_expiry_at_write_boundary(run, monkeypatch):
    task = service.start_test(service.claim())
    original = service.recheck

    def expire_after_check(current):
        original(current)
        expire(current)

    monkeypatch.setattr(service, "recheck", expire_after_check)
    with pytest.raises(Denied, match="stale_lease"):
        service.stage(task, "expired", 4)
    assert not run.effects.exists()
    assert not Task.objects.get(pk=task.pk).candidate


def test_expired_task_redispatched_without_repeating_completed_file(run, monkeypatch):
    monkeypatch.setattr(gateway, "check", AsyncMock(return_value=4))
    lost = service.claim()
    assert service.work_once()
    assert service.claim() is None
    expire(lost)
    assert service.work_once()
    run.refresh_from_db()
    assert run.state == Run.State.REVIEW and run.events.filter(code="reclaimed").count() == 1
    assert list(run.tasks.order_by("pk").values_list("attempts", flat=True)) == [2, 1]
    assert run.effects.count() == 2


def test_interrupt_resume_rechecks_permission_and_version(run, owner):
    assert run.checkpoint["wait"] == "workers"
    assert service.work_once() and service.work_once()
    run = Run.objects.get(pk=run.pk)
    assert run.checkpoint["wait"] == "approval"
    assert all(file.version == 1 for file in run.workspace.files.all())
    owner.can_edit = False
    owner.save()
    with pytest.raises(Denied, match="permission_denied"):
        service.decide(run.pk, owner, True)
    owner.can_edit = True
    owner.save()
    last = run.workspace.files.order_by("pk").last()
    last.version += 1
    last.save()
    with pytest.raises(Denied, match="version_conflict"):
        service.decide(run.pk, owner, True)
    assert run.workspace.files.order_by("pk").first().version == 1
    assert service.decide(run.pk, owner, False).state == Run.State.REJECTED
    assert not run.effects.filter(key="published").exists()


def test_duplicate_publication_and_task_replay_blocked(run, owner, monkeypatch):
    tool = AsyncMock(return_value=4)
    monkeypatch.setattr(gateway, "check", tool)
    assert service.work_once() and service.work_once()
    assert not service.work_once()
    assert service.decide(run.pk, owner, True).state == Run.State.PUBLISHED
    with pytest.raises(Denied, match="already_decided"):
        service.decide(run.pk, owner, True)
    assert tool.call_count == 2
    assert run.effects.filter(key="published").count() == 1
    for task in run.tasks.select_related("source"):
        assert task.source.version == 2 and task.source.content == task.candidate != task.before


def test_two_runs_on_same_workspace_do_not_overwrite_each_other(run, owner, monkeypatch):
    monkeypatch.setattr(gateway, "check", AsyncMock(return_value=4))
    second = service.launch(owner, run.workspace)
    assert service.work_once() and service.work_once()
    busy = service.claim()
    assert busy.run_id == second.pk
    with pytest.raises(Denied, match="file_busy"):
        service.decide(run.pk, owner, True)
    expire(busy)
    assert service.work_once() and service.work_once()
    assert service.decide(second.pk, owner, True).state == Run.State.PUBLISHED
    with pytest.raises(Denied, match="version_conflict"):
        service.decide(run.pk, owner, True)
    assert not run.effects.filter(key="published").exists()


def test_retry_returns_to_worker_barrier_then_resumes(run, monkeypatch):
    monkeypatch.setattr(gateway, "check", AsyncMock(side_effect=[0, 4, 4]))
    assert service.work_once()
    run.refresh_from_db()
    assert run.checkpoint["wait"] == "workers"
    assert service.work_once() and service.work_once()
    run.refresh_from_db()
    assert run.state == Run.State.REVIEW
    assert run.effects.count() == 2


@pytest.mark.parametrize(
    "tool,patch,reason",
    [
        ("shell", {}, "tool_denied"),
        ("verify", {"command": "exec"}, "invalid_arguments"),
        ("verify", {"path": "../other.js"}, "scope_denied"),
    ],
)
def test_unauthorized_tool_or_scope_never_reaches_sandbox(run, monkeypatch, tool, patch, reason):
    sandbox = AsyncMock()
    monkeypatch.setattr(gateway, "check", sandbox)
    task = service.claim()
    _, args = agents.propose(task)
    with pytest.raises(Denied, match=reason):
        gateway.execute(task, tool, args | patch)
    sandbox.assert_not_called()


@pytest.mark.parametrize("invalid", [{}, {"extra": 1}, {"source": 1}, {"source": "a" * 8193}, None])
def test_malformed_schema_denied_before_quota_and_execution(run, monkeypatch, invalid):
    consume = Mock()
    monkeypatch.setattr(gateway, "consume", consume)
    task = service.claim()
    tool, args = agents.propose(task)
    with pytest.raises(Denied, match="invalid_arguments"):
        gateway.execute(task, tool, args | invalid if invalid else invalid)
    consume.assert_not_called()


def test_budget_exhaustion_cannot_publish(run, monkeypatch):
    monkeypatch.setattr(gateway, "check", AsyncMock(return_value=0))
    while service.work_once():
        pass
    run.refresh_from_db()
    assert run.state == Run.State.FAILED
    assert max(run.tasks.values_list("attempts", flat=True)) == 3
    assert not run.effects.exists()


def test_revocation_between_generation_and_testing(run, owner, monkeypatch):
    task = service.claim()
    owner.can_edit = False
    owner.save()
    with pytest.raises(Denied, match="permission_denied"):
        service.start_test(task)
    assert not run.events.filter(code="testing").exists()


def test_tool_results_are_not_raw_audit_logs(run, monkeypatch):
    monkeypatch.setattr(
        gateway, "check", AsyncMock(side_effect=RuntimeError("private tool output"))
    )
    service.work_once()
    assert run.events.filter(code="sandbox_unavailable").exists()
    assert "private tool output" not in str(list(run.events.values()))


@pytest.mark.parametrize("reclaimed", [False, True])
def test_abort_releases_only_its_own_sibling_leases(
    run, reclaimed, django_capture_on_commit_callbacks
):
    first, sibling = service.claim(), service.claim()
    with django_capture_on_commit_callbacks(execute=True):
        service.fail(first, "permission_denied")
        if reclaimed:
            sibling.source.fence += 1
            sibling.source.save(update_fields=["fence"])
    sibling.source.refresh_from_db()
    assert (sibling.source.expires is not None) == reclaimed
    with pytest.raises(Denied, match="stale_lease"):
        service.start_test(sibling)
