import uuid

from django.conf import settings
from django.db import models


class Tenant(models.Model):
    name = models.CharField(max_length=80, unique=True)


class Member(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    tenant = models.ForeignKey(Tenant, on_delete=models.CASCADE)
    can_edit = models.BooleanField(default=True)
    can_review = models.BooleanField(default=False)


class Workspace(models.Model):
    tenant = models.ForeignKey(Tenant, on_delete=models.CASCADE)
    name = models.CharField(max_length=80)
    recipe = models.CharField(max_length=32, blank=True)


class Source(models.Model):
    workspace = models.ForeignKey(Workspace, related_name="files", on_delete=models.CASCADE)
    path = models.CharField(max_length=100)
    content = models.TextField()
    cases = models.JSONField()
    version = models.PositiveBigIntegerField(default=1)
    fence = models.PositiveBigIntegerField(default=0)
    expires = models.DateTimeField(null=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["workspace", "path"], name="workspace_path")]


class Run(models.Model):
    class State(models.TextChoices):
        RUNNING = "running"
        REVIEW = "review"
        PUBLISHED = "published"
        REJECTED = "rejected"
        FAILED = "failed"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    workspace = models.ForeignKey(Workspace, on_delete=models.PROTECT)
    author = models.ForeignKey(Member, on_delete=models.PROTECT)
    goal = models.CharField(max_length=500)
    base_commit = models.CharField(max_length=64, blank=True)
    model = models.CharField(max_length=300, blank=True)
    state = models.CharField(max_length=20, choices=State, default=State.RUNNING)
    checkpoint = models.JSONField(default=dict)
    created = models.DateTimeField(auto_now_add=True)


class Task(models.Model):
    class Step(models.TextChoices):
        QUEUED = "queued"
        GENERATE = "generate"
        TEST = "test"
        READY = "ready"
        FAILED = "failed"

    run = models.ForeignKey(Run, related_name="tasks", on_delete=models.CASCADE)
    source = models.ForeignKey(Source, on_delete=models.PROTECT)
    path = models.CharField(max_length=100)
    cases = models.JSONField()
    base_version = models.PositiveBigIntegerField()
    before = models.TextField()
    proposal = models.TextField(blank=True)
    candidate = models.TextField(blank=True)
    step = models.CharField(max_length=20, choices=Step, default=Step.QUEUED, db_index=True)
    token = models.PositiveBigIntegerField(default=0)
    attempts = models.PositiveIntegerField(default=0)
    passed = models.PositiveIntegerField(default=0)
    reason = models.CharField(max_length=64, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["run", "source"], name="one_task_per_file")]


class Effect(models.Model):
    run = models.ForeignKey(Run, related_name="effects", on_delete=models.CASCADE)
    key = models.CharField(max_length=128)
    digest = models.CharField(max_length=64)
    actor = models.ForeignKey(Member, on_delete=models.PROTECT)
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["run", "key"], name="one_effect")]


class Event(models.Model):
    run = models.ForeignKey(Run, related_name="events", on_delete=models.CASCADE)
    code = models.CharField(max_length=64)
    task = models.ForeignKey(Task, null=True, on_delete=models.CASCADE)
    attempt = models.PositiveIntegerField(default=0)
    created = models.DateTimeField(auto_now_add=True)


class Minute(models.Model):
    tenant = models.OneToOneField(Tenant, on_delete=models.CASCADE)
    window = models.BigIntegerField()
    calls = models.PositiveIntegerField(default=0)
