"""A tool-calling agent loop, written by hand:

    ask the model -> run the tools it asked for -> show it the results -> ask again

until the job is done or a limit is hit. That is all an "agent" is. Everything that keeps it
safe is ordinary code around the model:

- the model only *asks* for a tool; arguments are validated before anything runs
- a mistake (bad arguments, unknown tool, a refused call) becomes a message the model reads
  and can correct, not a crash
- ``max_steps`` bounds the turns and the run's token limit bounds the cost, so a confused
  model can't loop forever; either way you keep what it has done so far
- every model turn and tool call is a trace span, so you can replay what it did
"""

import json
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel, ValidationError

from applypilot.errors import ContextLengthError, TokenLimitError
from applypilot.llm.base import ChatMessage, LLMClient, ToolCall, ToolSpec
from applypilot.observability.tracing import Tracer
from applypilot.schemas import StopReason

NUDGE = "Continue by calling a tool. Text outside tool calls is ignored."


class ToolError(Exception):
    """The tool refused the call. The model sees the message, so say how to fix it."""


@dataclass(frozen=True)
class Tool:
    """A function the model may ask for. ``args`` both describes and validates its input."""

    name: str
    description: str
    args: type[BaseModel]
    run: Callable[[Any], str]  # receives an ``args`` instance, returns text for the model

    def spec(self) -> ToolSpec:
        return ToolSpec(
            name=self.name,
            description=self.description,
            parameters=self.args.model_json_schema(),
        )


def run_agent_loop(
    llm: LLMClient,
    messages: Sequence[ChatMessage],
    tools: Sequence[Tool],
    is_done: Callable[[], bool],
    tracer: Tracer,
    max_steps: int,
) -> StopReason:
    """Run until ``is_done()``, ``max_steps`` model turns, two replies without a tool call, the
    token limit, or a conversation that no longer fits in the model's window."""
    try:
        return _take_turns(llm, messages, tools, is_done, tracer, max_steps)
    except TokenLimitError:
        return "token_limit"
    except ContextLengthError:
        return "context_full"


def _take_turns(
    llm: LLMClient,
    messages: Sequence[ChatMessage],
    tools: Sequence[Tool],
    is_done: Callable[[], bool],
    tracer: Tracer,
    max_steps: int,
) -> StopReason:
    history = list(messages)
    by_name = {tool.name: tool for tool in tools}
    specs = [tool.spec() for tool in tools]
    nudged = False
    for _ in range(max_steps):
        with tracer.span("think") as span:
            reply = llm.chat(history, tools=specs)
            span["asked_for"] = [call.name for call in reply.tool_calls]
        calls = [_with_valid_json(call) for call in reply.tool_calls]
        history.append(ChatMessage(role="assistant", content=reply.content, tool_calls=calls))
        if not reply.tool_calls:
            if nudged:
                return "no_tool_call"
            nudged = True
            history.append(ChatMessage(role="user", content=NUDGE))
            continue
        nudged = False
        for call in reply.tool_calls:
            result = _run_tool(by_name, call, tracer)
            if is_done():
                return "finished"
            history.append(ChatMessage(role="tool", content=result, tool_call_id=call.id))
    return "max_steps"


def _run_tool(by_name: dict[str, Tool], call: ToolCall, tracer: Tracer) -> str:
    tool = by_name.get(call.name)
    with tracer.span(tool.name if tool else "unknown_tool", asked=call.arguments) as span:
        try:
            if tool is None:
                raise ToolError(f"There is no tool {call.name!r}. Use: {', '.join(by_name)}.")
            try:
                args = tool.args.model_validate_json(call.arguments)
            except ValidationError as exc:
                error = exc.errors()[0]
                where = ".".join(str(part) for part in error["loc"]) or "arguments"
                raise ToolError(f"Invalid arguments: {where}: {error['msg']}.") from exc
            result = tool.run(args)
            span["answered"] = result
            return result
        except ToolError as exc:
            span["tool_error"] = str(exc)
            return f"ERROR: {exc}"


def _with_valid_json(call: ToolCall) -> ToolCall:
    """Servers reject a history whose tool calls aren't valid JSON, so a broken call is
    replayed with empty arguments. The error message tells the model what was wrong."""
    try:
        json.loads(call.arguments)
    except json.JSONDecodeError:
        return call.model_copy(update={"arguments": "{}"})
    return call
