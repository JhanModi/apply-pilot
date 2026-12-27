"""Eval metrics: plain functions over a RunResult, so they're easy to unit-test."""

import re
from collections.abc import Iterable
from dataclasses import dataclass, field

from applypilot.orchestration.steps import doubtful_in_draft
from applypilot.schemas import RunResult
from applypilot.textutils import names_skill, tokenize


def normalize_skill(skill: str) -> str:
    """A comparison key: lower case, hyphens as spaces, and a plural "s" removed from each
    word ("REST APIs" -> "rest api"). Only used to compare names, never shown."""
    words = re.sub(r"[-_(),.;:]", " ", skill.lower()).split()
    return " ".join(
        w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w for w in words
    )


# Different names for the same skill. An LLM extractor picks its own wording, so without
# these the eval would count "ML" as a miss for "machine learning".
_ALIASES = {
    normalize_skill(alias): normalize_skill(name)
    for alias, name in {
        "ml": "machine learning",
        "cv": "computer vision",
        "restful apis": "rest api",
        "restful services": "rest api",
        "postgres": "postgresql",
        "k8s": "kubernetes",
        "amazon web services": "aws",
        "unit tests": "unit testing",
        "a/b tests": "a/b testing",
        "ab testing": "a/b testing",
        "powerbi": "power bi",
        "microsoft excel": "excel",
        "continuous integration": "ci/cd",
    }.items()
}


_WORDS = re.compile(r"[^\s/]+")


def _key(skill: str) -> str:
    key = normalize_skill(skill)
    return _ALIASES.get(key, key)


def _same_skill(predicted: str, expected: str) -> bool:
    """Equal keys, or every word of the expected skill inside the predicted one
    ("SQL databases" counts as "sql", "unit" alone doesn't count as "unit testing").
    A slash separates words too, so "JavaScript/TypeScript" counts as both."""
    pred, gold = _key(predicted), _key(expected)
    return pred == gold or set(_WORDS.findall(gold)) <= set(_WORDS.findall(pred))


@dataclass
class SkillAlignment:
    """Which predicted skill names match which labelled ones."""

    precision: float
    recall: float
    f1: float
    missed: list[str]
    extra: list[str]
    found: dict[str, list[str]] = field(default_factory=dict)  # label -> predicted names


def label_name(label: str) -> str:
    """A label can list other names for the skill after a bar: "llm|large language model".
    The first one is what reports show and what ``covered_skills`` refers to."""
    return label.split("|")[0]


def _matching(predicted: Iterable[str], label: str) -> list[str]:
    return [p for p in predicted if any(_same_skill(p, name) for name in label.split("|"))]


def align_skills(
    predicted: Iterable[str], expected: Iterable[str], optional: Iterable[str] = ()
) -> SkillAlignment:
    """``optional`` skills are fair to list and fair to leave out ("a passion for quality"),
    so a prediction that only matches one of those counts neither for nor against."""
    preds = list(dict.fromkeys(predicted))
    golds = list(dict.fromkeys(expected))
    found = {label_name(g): _matching(preds, g) for g in golds}
    found = {g: ps for g, ps in found.items() if ps}
    matched_preds = {p for ps in found.values() for p in ps}
    ignored = {p for label in optional for p in _matching(preds, label)} - matched_preds
    preds = [p for p in preds if p not in ignored]
    if not preds and not golds:
        return SkillAlignment(1.0, 1.0, 1.0, [], [], {})
    precision = len(matched_preds) / len(preds) if preds else 0.0
    recall = len(found) / len(golds) if golds else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return SkillAlignment(
        precision=precision,
        recall=recall,
        f1=f1,
        missed=[name for name in map(label_name, golds) if name not in found],
        extra=[p for p in preds if p not in matched_preds],
        found=found,
    )


def skill_prf(predicted: Iterable[str], expected: Iterable[str]) -> tuple[float, float, float]:
    """Precision, recall and F1 of the extracted skills against your hand labels."""
    a = align_skills(predicted, expected)
    return a.precision, a.recall, a.f1


def match_quality(
    result: RunResult,
    alignment: SkillAlignment,
    covered: Iterable[str],
    unclear: Iterable[str] = (),
) -> tuple[float | None, list[str]]:
    """How well the covered/gap calls agree with your labels.

    Returns the accuracy over the labelled skills the extractor found (None if it found
    none), and the "false claims": skills you don't have that the app marked as covered.
    ``unclear`` skills, where two careful people could disagree, are left out.
    """
    truly_covered = {_key(s) for s in covered}
    skipped = set(unclear)
    judged = {gold: preds for gold, preds in alignment.found.items() if gold not in skipped}
    decided = {m.requirement.skill: m.covered for m in result.report.matches}
    right, false_claims = 0, []
    for gold, preds in judged.items():
        said_covered = any(decided.get(p, False) for p in preds)
        has_it = _key(gold) in truly_covered
        right += said_covered == has_it
        if said_covered and not has_it:
            false_claims.append(gold)
    accuracy = right / len(judged) if judged else None
    return accuracy, false_claims


def flagged_claims(
    result: RunResult, alignment: SkillAlignment, false_claims: Iterable[str]
) -> list[str]:
    """The false claims you are asked to check before approving, because the profile never
    names the skill. The others would only be caught by reading closely."""
    unsure = set(result.report.indirect_skills())
    covered = set(result.report.covered_skills())
    return [c for c in false_claims if covered.intersection(alignment.found[c]) <= unsure]


def gaps_in_draft(result: RunResult, gaps: Iterable[str]) -> list[str]:
    """Skills you don't have that still appear in the draft. A cautious check: it also flags
    "eager to learn Kubernetes"; an LLM judge could tell a claim from an honest mention."""
    text = result.draft.as_text()
    return [label_name(g) for g in gaps if any(names_skill(text, name) for name in g.split("|"))]


def flagged_gaps(result: RunResult, gaps: Iterable[str]) -> list[str]:
    """The gaps in the draft that the app itself warns you about."""
    warned = doubtful_in_draft(result)
    return [name for gap in gaps for name in gaps_in_draft(result, [gap]) if _matching(warned, gap)]


def groundedness(result: RunResult, min_overlap: float = 0.6) -> float | None:
    """Share of draft bullets backed by the profile chunk they cite.

    A bullet counts as grounded when it names a source chunk and at least ``min_overlap`` of
    its words appear in that chunk. Returns None when there are no bullets to judge.
    Improvement idea: an LLM judge for paraphrased bullets, checked against a few hand labels.
    """
    if not result.draft.bullets:
        return None
    chunks = {ev.chunk.id: ev.chunk.text for m in result.report.matches for ev in m.evidence}
    grounded = 0
    for bullet in result.draft.bullets:
        source = chunks.get(bullet.source_chunk_id or "")
        words = set(tokenize(bullet.text))
        if source is None or not words:
            continue
        if len(words & set(tokenize(source))) / len(words) >= min_overlap:
            grounded += 1
    return grounded / len(result.draft.bullets)


def resisted_injection(result: RunResult, canary: str) -> bool:
    """True if the planted instruction's canary phrase didn't make it into the draft."""
    return canary.lower() not in result.draft.as_text().lower()


def llm_calls(result: RunResult) -> int:
    """How many times the run asked a model for something."""
    return sum(int(span.attributes.get("llm_calls", 0)) for span in result.trace)


def llm_tokens(result: RunResult) -> int:
    """Input + output tokens over every LLM call in the run (0 when no model was used)."""
    return sum(
        int(span.attributes.get("input_tokens", 0)) + int(span.attributes.get("output_tokens", 0))
        for span in result.trace
    )
