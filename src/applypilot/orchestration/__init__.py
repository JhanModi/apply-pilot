"""Orchestrators decide the order the stages run in.

- ``pipeline``: a fixed order; the code, not the LLM, decides what runs next
- ``single_agent`` (Week 1): your own LLM tool-calling loop picks the next step
- ``multi_agent`` (Week 3): analyzer, matcher, writer and critic agents

All of them return ``RunResult``, so the same evals compare them.
"""

from collections.abc import Callable

from applypilot.components import Components
from applypilot.interfaces import Orchestrator
from applypilot.orchestration.pipeline import PipelineOrchestrator

ORCHESTRATORS: dict[str, Callable[[Components], Orchestrator]] = {
    "pipeline": PipelineOrchestrator,
}


def build_orchestrator(components: Components) -> Orchestrator:
    name = components.settings.components.orchestrator
    try:
        factory = ORCHESTRATORS[name]
    except KeyError:
        options = ", ".join(sorted(ORCHESTRATORS))
        raise ValueError(f"Unknown orchestrator {name!r}. Options: {options}") from None
    return factory(components)
