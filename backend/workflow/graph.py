from base64 import b64decode, b64encode
from collections import defaultdict
from typing import TypedDict

from django.conf import settings
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt

from .models import Run


class Flow(TypedDict, total=False):
    files: list[int]
    route: str
    budget: int
    decision: str


def join(state: Flow):
    result = interrupt({"wait": "workers", "files": state["files"]})
    if result.get("completed") == state["files"]:
        return {"route": "review"}
    if result.get("retryable") and result["attempt"] < state["budget"]:
        return {"route": "join"}
    return {"route": END}


def review(state: Flow):
    return {"decision": interrupt({"wait": "approval", "files": state["files"]})}


graph = StateGraph(Flow)
graph.add_node("join", join)
graph.add_node("review", review)
graph.add_edge(START, "join")
graph.add_conditional_edges("join", lambda state: state["route"], ["join", "review", END])
graph.add_edge("review", END)


def advance(run: Run, value):
    saver = InMemorySaver()
    config = {"configurable": {"thread_id": str(run.pk), "checkpoint_ns": ""}}
    if run.checkpoint:
        kind, data = run.checkpoint["snapshot"]
        checkpoint, metadata, pending = saver.serde.loads_typed((kind, b64decode(data)))
        restored = saver.put(config, checkpoint, metadata, checkpoint["channel_versions"])
        writes = defaultdict(list)
        for task_id, channel, item in pending:
            writes[task_id].append((channel, item))
        for task_id, items in writes.items():
            saver.put_writes(restored, items, task_id)
        payload = Command(resume=value)
    else:
        payload = {"files": value, "budget": settings.MAX_ATTEMPTS}
    result = graph.compile(checkpointer=saver).invoke(payload, config, durability="sync")
    if result.get("__interrupt__"):
        latest = saver.get_tuple(config)
        kind, data = saver.serde.dumps_typed(
            [latest.checkpoint, latest.metadata, latest.pending_writes]
        )
        wait = result["__interrupt__"][0].value["wait"]
        run.checkpoint = {"wait": wait, "snapshot": [kind, b64encode(data).decode()]}
        run.state = {"workers": Run.State.RUNNING, "approval": Run.State.REVIEW}[wait]
    else:
        run.checkpoint = {}
        run.state = result.get("decision", Run.State.FAILED)
    run.save(update_fields=["checkpoint", "state"])
