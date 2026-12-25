import json

from pydantic import BaseModel

from applypilot.errors import ContextLengthError
from applypilot.llm.base import ChatMessage, ToolCall
from applypilot.llm.budget import token_limit
from applypilot.llm.fake import FakeLLM
from applypilot.observability.tracing import Tracer
from applypilot.orchestration.agent_loop import NUDGE, Tool, run_agent_loop

START = [ChatMessage(role="user", content="go")]


class AddArgs(BaseModel):
    n: int


def call(name: str, arguments: str, id: str = "c1") -> ToolCall:
    return ToolCall(id=id, name=name, arguments=arguments)


class Counter:
    """A tiny task: call ``add`` until the total reaches 3."""

    def __init__(self) -> None:
        self.total = 0

    def add(self, args: AddArgs) -> str:
        self.total += args.n
        return f"total {self.total}"

    def run(self, llm: FakeLLM, max_steps: int = 5) -> tuple[str, Tracer]:
        tracer = Tracer()
        tool = Tool(name="add", description="Add n.", args=AddArgs, run=self.add)
        reason = run_agent_loop(llm, START, [tool], lambda: self.total >= 3, tracer, max_steps)
        return reason, tracer


def test_runs_tools_until_done_and_answers_every_call() -> None:
    llm = FakeLLM(
        [
            [call("add", '{"n": 1}', "a"), call("add", '{"n": 1}', "b")],
            [call("add", '{"n": 1}', "c")],
        ]
    )
    reason, tracer = Counter().run(llm)

    assert reason == "finished"
    assert [s.name for s in tracer.spans] == ["think", "add", "add", "think", "add"]
    history = llm.calls[1]
    assert [c.id for c in history[1].tool_calls] == ["a", "b"]
    assert [(m.tool_call_id, m.content) for m in history[2:]] == [
        ("a", "total 1"),
        ("b", "total 2"),
    ]


def test_mistakes_go_back_to_the_model_instead_of_crashing() -> None:
    llm = FakeLLM(
        [
            [call("add", '{"n": "many"}', "a"), call("rm", "{}", "b"), call("add", "{oops", "c")],
            [call("add", '{"n": 3}', "d")],
        ]
    )
    reason, tracer = Counter().run(llm)

    assert reason == "finished"
    history = llm.calls[1]
    bad_args, unknown, bad_json = (m.content for m in history[2:])
    assert bad_args.startswith("ERROR: Invalid arguments: n:")
    assert unknown == "ERROR: There is no tool 'rm'. Use: add."
    assert bad_json.startswith("ERROR: Invalid arguments")
    # A server rejects a history holding broken JSON, so the broken call is replayed empty.
    assert all(json.loads(c.arguments) is not None for c in history[1].tool_calls)
    assert sum("tool_error" in s.attributes for s in tracer.spans) == 3


def test_stops_at_the_step_limit() -> None:
    llm = FakeLLM([[call("add", '{"n": 0}')]])
    reason, _ = Counter().run(llm, max_steps=4)
    assert reason == "max_steps"
    assert len(llm.calls) == 4


def test_nudges_once_when_the_model_only_talks() -> None:
    llm = FakeLLM(["Sure, I will add them!"])
    reason, _ = Counter().run(llm)
    assert reason == "no_tool_call"
    assert len(llm.calls) == 2
    assert llm.calls[1][-1].content == NUDGE


def test_stops_at_the_token_limit_and_keeps_its_work() -> None:
    counter = Counter()
    llm = FakeLLM([[call("add", '{"n": 1}')]], tokens=100)
    with token_limit(150):
        reason, _ = counter.run(llm)
    assert (reason, counter.total) == ("token_limit", 2)


def test_stops_when_the_conversation_no_longer_fits() -> None:
    counter = Counter()
    llm = FakeLLM([[call("add", '{"n": 1}')], ContextLengthError("full")])
    reason, tracer = counter.run(llm)
    assert (reason, counter.total) == ("context_full", 1)
    assert tracer.spans[-1].status == "error"
