import io
import json
import zipfile
from datetime import datetime
from pathlib import Path
from uuid import UUID

from django.conf import settings
from django.db import transaction
from django.http import FileResponse, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404
from ninja import NinjaAPI, Schema
from ninja.security import django_auth
from pydantic import Field

from .errors import Denied
from .models import Member, Run, Workspace
from .patches import patch, review_lines
from .projects import GOAL, Project, create_workspace
from .service import decide, launch

api = NinjaAPI(title="Relay", version="1.0", auth=django_auth, docs_url=None)


class Summary(Schema):
    id: UUID
    name: str
    goal: str
    state: str
    live: bool
    base_commit: str
    created: datetime
    workspace: int


class Session(Schema):
    name: str
    tenant: str
    model: bool
    edit: bool
    review: bool
    runs: list[Summary]


class Change(Schema):
    path: str
    step: str
    attempt: int
    fence: int
    version: int
    passed: int
    total: int
    cases: list[list[int]]
    reason: str
    diff: list[str]


class Activity(Schema):
    code: str
    path: str
    created: datetime
    attempt: int


class Detail(Summary):
    changes: list[Change]
    events: list[Activity]
    receipt: str | None


class Decision(Schema):
    approve: bool = Field(strict=True)


class Request(Schema):
    goal: str = Field(min_length=1, max_length=500)
    project: Project


class Submission(Request):
    base_commit: str = Field(pattern=r"^(?:[0-9a-f]{40}|[0-9a-f]{64})$")
    proposals: dict[str, str] = Field(min_length=1, max_length=8)


class FollowUp(Schema):
    goal: str = Field(min_length=1, max_length=500)


@api.exception_handler(Denied)
def denied(request, error):
    return JsonResponse(
        {"detail": error.code}, status=403 if error.code == "permission_denied" else 409
    )


def member(request):
    return get_object_or_404(Member.objects.select_related("tenant"), user=request.user)


def runs(owner):
    return Run.objects.select_related("workspace").filter(workspace__tenant=owner.tenant)


def summary(run):
    return Summary(
        id=run.pk,
        name=run.workspace.name,
        goal=run.goal,
        state=run.state,
        live=bool(run.model),
        base_commit=run.base_commit,
        created=run.created,
        workspace=run.workspace_id,
    )


@api.get("/session", response=Session)
def session(request):
    owner = member(request)
    return Session(
        name=request.user.username,
        tenant=owner.tenant.name,
        model=bool(settings.MODEL),
        edit=owner.can_edit,
        review=owner.can_review,
        runs=[summary(run) for run in runs(owner).order_by("-created")[:30]],
    )


@api.post("/runs/sample", response=Summary)
@transaction.atomic
def sample(request):
    owner = member(request)
    return summary(launch(owner, create_workspace(owner.tenant), GOAL))


@api.post("/runs/review", response=Summary)
@transaction.atomic
def review(request, payload: Submission):
    owner = member(request)
    if any(not 1 <= len(source) <= 8192 for source in payload.proposals.values()):
        raise Denied("invalid_candidate")
    workspace = create_workspace(owner.tenant, payload.project)
    return summary(
        launch(
            owner,
            workspace,
            payload.goal,
            proposals=payload.proposals,
            base_commit=payload.base_commit,
        )
    )


@api.post("/runs", response=Summary)
@transaction.atomic
def submit(request, payload: Request):
    owner = member(request)
    workspace = create_workspace(owner.tenant, payload.project)
    return summary(launch(owner, workspace, payload.goal, live=True))


@api.post("/workspaces/{workspace_id}/runs", response=Summary)
def follow_up(request, workspace_id: int, payload: FollowUp):
    owner = member(request)
    workspace = get_object_or_404(Workspace, pk=workspace_id, tenant=owner.tenant)
    return summary(launch(owner, workspace, payload.goal, live=True))


@api.get("/runs/{run_id}", response=Detail)
def detail(request, run_id: UUID):
    run = get_object_or_404(runs(member(request)), pk=run_id)
    changes = []
    for task in run.tasks.order_by("pk"):
        changes.append(
            Change(
                path=task.path,
                step=task.step,
                attempt=task.attempts,
                fence=task.token,
                version=task.base_version,
                passed=task.passed,
                total=len(task.cases),
                cases=task.cases,
                reason=task.reason,
                diff=review_lines(task.path, task.before, task.candidate or task.proposal),
            )
        )
    events = [
        Activity(
            code=event.code,
            path=event.task.path if event.task else "",
            created=event.created,
            attempt=event.attempt,
        )
        for event in run.events.select_related("task").order_by("id")
    ]
    receipt = run.effects.filter(key=Run.State.PUBLISHED).values_list("digest", flat=True).first()
    return Detail(**summary(run).model_dump(), changes=changes, events=events, receipt=receipt)


@api.post("/runs/{run_id}/decision", response=Summary)
def decision(request, run_id: UUID, payload: Decision):
    owner = member(request)
    get_object_or_404(runs(owner), pk=run_id)
    return summary(decide(run_id, owner, payload.approve))


@api.get("/runs/{run_id}/patch", response=None)
def download_patch(request, run_id: UUID):
    run = get_object_or_404(runs(member(request)), pk=run_id, state=Run.State.PUBLISHED)
    tasks = run.tasks.order_by("path")
    content = "".join(
        line for task in tasks for line in patch(task.path, task.before, task.candidate)
    )
    response = HttpResponse(content, content_type="text/x-patch; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="relay-{run.pk}.patch"'
    return response


@api.get("/runs/{run_id}/archive", response=None)
def archive(request, run_id: UUID):
    run = get_object_or_404(runs(member(request)), pk=run_id, state=Run.State.PUBLISHED)
    output = io.BytesIO()
    manifest = {}
    versions = {}
    with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as bundle:
        for task in run.tasks.order_by("pk"):
            path = task.path
            bundle.writestr(path, task.candidate)
            manifest[path] = task.cases
            versions[path] = task.base_version
        bundle.writestr("versions.json", json.dumps(versions, indent=2) + "\n")
        bundle.writestr("cases.json", json.dumps(manifest, indent=2) + "\n")
        bundle.writestr("verify.py", Path(__file__).with_name("sandbox.py").read_bytes())
    output.seek(0)
    return FileResponse(output, as_attachment=True, filename=f"relay-{run.pk}.zip")
