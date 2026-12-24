"""Orchestrators decide the order the stages run in.

- ``pipeline``: a fixed order; the code, not the LLM, decides what runs next
- ``single_agent``: the LLM picks the next step in a hand-written tool-calling loop
- ``single_agent_coverage``: the same agent, sent back once for posting lines it skipped
- ``multi_agent`` (Week 3): analyzer, matcher, writer and critic agents

All of them return ``RunResult``, so the same evals compare them.
"""

from collections.abc import Callable

from applypilot.components import Components
from applypilot.interfaces import Orchestrator
from applypilot.orchestration.pipeline import PipelineOrchestrator
from applypilot.orchestration.single_agent import SingleAgentOrchestrator

ORCHESTRATORS: dict[str, Callable[[Components], Orchestrator]] = {
    "pipeline": PipelineOrchestrator,
    "single_agent": SingleAgentOrchestrator,
    "single_agent_coverage": lambda c: SingleAgentOrchestrator(c, coverage_check=True),
}


def build_orchestrator(components: Components) -> Orchestrator:
    name = components.settings.components.orchestrator
    try:
        factory = ORCHESTRATORS[name]
    except KeyError:
        options = ", ".join(sorted(ORCHESTRATORS))
        raise ValueError(f"Unknown orchestrator {name!r}. Options: {options}") from None
    return factory(components)
