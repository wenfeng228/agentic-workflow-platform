"""Apply the same independent examples to the offline recipe and an opt-in live run."""

import pytest

from workflow import service
from workflow.models import Run
from workflow.projects import CHECKOUT, create_workspace
from workflow.sandbox import verify

# Build these separately from the examples supplied to the generator.
CHECKS = {
    "shipping.js": (range(4900, 5101), lambda cents: 500 if cents < 5000 else 0),
    "discount.js": (range(1001), lambda cents: (cents + 5) // 10),
}


def holdout(file):
    values, expected = CHECKS[file.path]
    visible = {value for value, _ in file.cases}
    return [[value, expected(value)] for value in values if value not in visible]


def test_matching_only_the_shared_examples_is_insufficient():
    shipping = CHECKOUT.files[0]
    lookup = "function calculate(n) { return (n === 5000 || n === 5001) ? 0 : 500; }"
    assert verify(lookup, shipping.cases) == len(shipping.cases)
    unseen = holdout(shipping)
    assert verify(lookup, unseen) < len(unseen)


@pytest.fixture
def generation(request, settings, monkeypatch):
    """Only this test can restore the SDK when a model ID is explicitly supplied."""
    model = request.config.getoption("--bedrock-model")
    if model:
        from boto3.session import Session

        settings.MODEL = model
        monkeypatch.setattr("workflow.agents.boto3.client", Session().client)
    return bool(model)


def test_checkout_rules_on_unseen_amounts(owner, generation, settings):
    run = service.launch(owner, create_workspace(owner.tenant), live=generation)
    for _ in range(len(CHECKOUT.files) * settings.MAX_ATTEMPTS):
        if not service.work_once():
            break
    run.refresh_from_db()
    tasks = list(run.tasks.order_by("path"))
    assert run.state == Run.State.REVIEW, [(t.path, t.reason, t.attempts) for t in tasks]
    assert {t.path for t in tasks} == CHECKS.keys()
    for task in tasks:
        cases = holdout(task)
        passed = verify(task.candidate, cases)
        print(f"{task.path}: {passed}/{len(cases)} unseen amounts, attempts={task.attempts}")
        assert passed == len(cases), (task.path, "first failing case", cases[passed])
    assert not run.effects.filter(key="published").exists()
