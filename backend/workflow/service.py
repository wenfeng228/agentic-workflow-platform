import hashlib
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.db.models import Q
from django.db.models.functions import Now

from . import agents, gateway
from .errors import Denied
from .graph import advance
from .models import Effect, Event, Member, Run, Source, Task
from .projects import GOAL
from .sandbox import receipt

ACTIVE = (Task.Step.GENERATE, Task.Step.TEST)
RETRYABLE = {"tests_failed", "invalid_response", "sandbox_unavailable", "provider_error"}


def digest(content):
    return hashlib.sha256(content.encode()).hexdigest()


def record(run, code, task=None):
    Event.objects.create(run=run, code=code, task=task, attempt=task.attempts if task else 0)


def permission(member_id, workspace, *, review=False):
    member = (
        Member.objects.select_for_update()
        .filter(pk=member_id, tenant_id=workspace.tenant_id, user__is_active=True)
        .first()
    )
    if not member or not (member.can_review if review else member.can_edit):
        raise Denied("permission_denied")
    return member


@transaction.atomic
def launch(member, workspace, goal=GOAL, live=False, *, proposals=None, base_commit=""):
    files = list(workspace.files.select_for_update().order_by("pk"))
    permission(member.pk, workspace)
    if not files or not goal.strip() or "\x00" in goal:
        raise Denied("missing_input")
    if live and not settings.MODEL:
        raise Denied("model_disabled")
    if proposals is not None:
        if live or set(proposals) != {file.path for file in files}:
            raise Denied("proposal_mismatch")
        for file in files:
            candidate = proposals[file.path]
            if candidate == file.content or "\x00" in candidate:
                raise Denied("invalid_candidate")
    elif not live and (workspace.recipe != "checkout" or goal != GOAL):
        raise Denied("unknown_recipe")
    run = Run.objects.create(
        workspace=workspace,
        author=member,
        goal=goal,
        base_commit=base_commit,
        model=settings.MODEL if live else "",
    )
    Task.objects.bulk_create(
        [
            Task(
                run=run,
                source=file,
                base_version=file.version,
                before=file.content,
                proposal=proposals[file.path] if proposals else "",
                path=file.path,
                cases=file.cases,
            )
            for file in files
        ]
    )
    advance(run, [file.pk for file in files])
    record(run, "dispatched")
    return run


def locked(run_id, task_id):
    run = Run.objects.select_for_update().get(pk=run_id)
    task = Task.objects.select_for_update().get(pk=task_id, run=run)
    task.run = run
    task.source = (
        Source.objects.select_for_update()
        .annotate(db_time=Now())
        .get(pk=task.source_id, workspace=run.workspace)
    )
    return task


def validate_lease(task, token):
    source = task.source
    if (
        task.run.state != Run.State.RUNNING
        or task.step not in ACTIVE
        or task.token != token
        or source.fence != token
        or not source.expires
        or source.expires <= source.db_time
    ):
        raise Denied("stale_lease")


def recheck(task):
    permission(task.run.author_id, task.run.workspace)
    check_inputs(task)


def check_inputs(task):
    if (
        task.source.version != task.base_version
        or task.source.content != task.before
        or task.source.path != task.path
        or task.source.cases != task.cases
    ):
        raise Denied("version_conflict")


def fail(task, code, *, passed=0):
    if task.source.fence == task.token:
        task.source.expires = None
        task.source.save(update_fields=["expires"])
    # An immutable submission will fail the same examples on every retry.
    retryable = code in RETRYABLE and not (task.proposal and code == "tests_failed")
    advance(task.run, {"retryable": retryable, "attempt": task.attempts})
    retry = task.run.state == Run.State.RUNNING
    task.step = Task.Step.QUEUED if retry else Task.Step.FAILED
    task.reason = code
    task.passed = passed
    task.save(update_fields=["step", "reason", "passed"])
    record(task.run, code, task)
    if not retry:
        # Release siblings after dropping this run's locks. A replacement worker
        # may already hold a newer fence when the callback runs.
        leases = Q()
        for source_id, token in task.run.tasks.filter(step__in=ACTIVE).values_list(
            "source_id", "token"
        ):
            leases |= Q(pk=source_id, fence=token)
        if leases:
            transaction.on_commit(
                lambda: Source.objects.filter(leases).update(expires=None), robust=True
            )
        task.run.tasks.filter(step__in=[Task.Step.QUEUED, *ACTIVE]).update(
            step=Task.Step.FAILED, reason="run_aborted"
        )
        record(task.run, "failed")


def claim():
    candidates = Task.objects.filter(
        run__state=Run.State.RUNNING,
        step__in=[Task.Step.QUEUED, *ACTIVE],
    ).filter(Q(source__expires__isnull=True) | Q(source__expires__lte=Now()))
    for run_id, task_id in candidates.order_by("attempts", "pk").values_list("run_id", "pk")[:16]:
        with transaction.atomic():
            task = locked(run_id, task_id)
            source = task.source
            now = source.db_time
            if task.run.state != Run.State.RUNNING or task.step not in (Task.Step.QUEUED, *ACTIVE):
                continue
            if source.expires and source.expires > now:
                continue
            try:
                recheck(task)
                if task.attempts >= settings.MAX_ATTEMPTS:
                    raise Denied("attempts_exhausted")
            except Denied as error:
                fail(task, error.code)
                continue
            source.fence += 1
            source.expires = now + timedelta(seconds=settings.LEASE_SECONDS)
            source.save(update_fields=["fence", "expires"])
            task.token = source.fence
            task.attempts += 1
            reclaimed = task.step in ACTIVE
            task.step = Task.Step.GENERATE
            task.save(update_fields=["step", "token", "attempts"])
            record(task.run, "reclaimed" if reclaimed else "claimed", task)
            return task
    return None


@transaction.atomic
def start_test(claimed):
    task = locked(claimed.run_id, claimed.pk)
    validate_lease(task, claimed.token)
    recheck(task)
    if task.step != Task.Step.GENERATE:
        raise Denied("already_started")
    task.step = Task.Step.TEST
    task.save(update_fields=["step"])
    record(task.run, "testing", task)
    return task


@transaction.atomic
def stage(claimed, candidate, passed):
    task = locked(claimed.run_id, claimed.pk)
    validate_lease(task, claimed.token)
    recheck(task)
    if task.step != Task.Step.TEST or passed != len(task.cases):
        raise Denied("invalid_result")
    released = Source.objects.filter(
        pk=task.source_id, version=task.base_version, fence=claimed.token, expires__gt=Now()
    ).update(expires=None)
    if released != 1:
        raise Denied("stale_lease")
    task.step, task.candidate, task.passed, task.reason = Task.Step.READY, candidate, passed, ""
    task.save(update_fields=["step", "candidate", "passed", "reason"])
    Effect.objects.create(
        run=task.run, key=f"stage:{task.pk}", digest=digest(candidate), actor=task.run.author
    )
    record(task.run, "verified", task)
    tasks = task.run.tasks.order_by("source_id")
    if not tasks.exclude(step=Task.Step.READY).exists():
        advance(task.run, {"completed": list(tasks.values_list("source_id", flat=True))})
        record(task.run, "review")


def work_once():
    task = claim()
    if task is None:
        return False
    try:
        tool, arguments = agents.propose(task)
        current = start_test(task)
        passed = gateway.execute(current, tool, arguments)
        stage(current, arguments["source"], passed)
    except Denied as error:
        if error.code in {"stale_lease", "already_started"}:
            return True
        with transaction.atomic():
            current = locked(task.run_id, task.pk)
            try:
                validate_lease(current, task.token)
            except Denied:
                return True
            fail(current, error.code, passed=error.passed)
    return True


@transaction.atomic
def decide(run_id, member, approve):
    run = Run.objects.select_for_update().get(pk=run_id, workspace__tenant=member.tenant)
    if run.state != Run.State.REVIEW:
        raise Denied("already_decided")
    tasks = list(run.tasks.select_for_update().order_by("source_id"))
    decision = Run.State.PUBLISHED if approve else Run.State.REJECTED
    if approve:
        sources = {
            file.pk: file
            for file in run.workspace.files.select_for_update()
            .annotate(db_time=Now())
            .order_by("pk")
        }
    reviewer = permission(member.pk, run.workspace, review=True)
    if approve:
        if not tasks or set(sources) != {task.source_id for task in tasks}:
            raise Denied("version_conflict")
        permission(run.author_id, run.workspace)
        staged = dict(run.effects.values_list("key", "digest"))
        for task in tasks:
            task.source = sources[task.source_id]
            check_inputs(task)
            if (
                task.step != Task.Step.READY
                or task.passed != len(task.cases)
                or staged.get(f"stage:{task.pk}") != digest(task.candidate)
            ):
                raise Denied("invalid_result")
            if task.source.expires and task.source.expires > task.source.db_time:
                raise Denied("file_busy")
            task.source.fence += 1
            task.source.version += 1
            task.source.content = task.candidate
            task.source.expires = None
        Source.objects.bulk_update(sources.values(), ["fence", "version", "content", "expires"])
    advance(run, decision)
    if run.state != decision:
        raise Denied("invalid_transition")
    manifest = ((task.path, task.base_version, task.candidate, task.cases) for task in tasks)
    Effect.objects.create(run=run, key=decision, digest=receipt(manifest), actor=reviewer)
    record(run, decision)
    return run
