import pytest


@pytest.fixture(autouse=True)
def isolated(settings, monkeypatch):
    settings.MODEL = ""
    monkeypatch.setattr(
        "workflow.agents.boto3.client",
        lambda *args, **kwargs: pytest.fail("Live provider disabled"),
    )


@pytest.fixture
def owner(db, django_user_model):
    from workflow.models import Member, Tenant

    user = django_user_model.objects.create_user("reviewer")
    return Member.objects.create(
        user=user, tenant=Tenant.objects.create(name="studio"), can_review=True
    )


@pytest.fixture
def run(owner):
    from workflow.projects import create_workspace
    from workflow.service import launch

    return launch(owner, create_workspace(owner.tenant))


def pytest_addoption(parser):
    parser.addoption(
        "--bedrock-model", help="Run the checkout evaluation against this paid Bedrock model"
    )
