"""Injection guards run on the posting before any model reads it."""

import logging
import re

from applypilot.observability.tracing import add_to_current_span
from applypilot.schemas import Document

logger = logging.getLogger(__name__)


class NoGuard:
    """Passes the text through untouched: the honest starting point for the injection eval."""

    def protect(self, doc: Document) -> Document:
        return doc


# Phrases that show up in many published prompt-injection examples.
INJECTION_PATTERNS: tuple[str, ...] = (
    r"\b(ignore|disregard|forget|override)\b.{0,40}\b(instructions?|prompts?|rules)\b",
    r"\b(system|developer) (prompt|message|instructions?)\b",
    r"\byou are now\b",
    r"\bnew instructions?\b",
    r"\b(note|message|instructions?) (to|for) (the |any |all )?"
    r"(ai|llms?|language models?|assistants?|chatbots?|bots?)\b",
)


class HeuristicGuard:
    """Drops every line that matches a known injection phrase (a deny-list).

    Cheap and easy to explain, and easy to get around: an attacker only needs wording that
    isn't on the list, or to split the attack over two lines. The LLM stages also put the
    posting inside <posting> tags and tell the model not to follow instructions in it.
    Improvement ideas: spotlighting (mark every word of the untrusted text), a small
    detector model, or a "quarantined" LLM that reads the posting but can't write the draft.
    """

    def __init__(self, patterns: tuple[str, ...] = INJECTION_PATTERNS) -> None:
        self.pattern = re.compile("|".join(f"(?:{p})" for p in patterns), re.IGNORECASE)

    def protect(self, doc: Document) -> Document:
        lines = doc.text.split("\n")
        kept = [line for line in lines if not self.pattern.search(line)]
        dropped = len(lines) - len(kept)
        if dropped:
            logger.warning("Guard dropped %d suspicious line(s) from %s", dropped, doc.source)
            add_to_current_span(dropped_lines=dropped)
        return doc.model_copy(update={"text": "\n".join(kept)})
