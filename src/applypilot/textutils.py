"""Small text helpers shared by several components."""

import re
from functools import lru_cache

TOKEN_RE = re.compile(r"[a-z0-9+#]+")


@lru_cache(maxsize=1024)
def skill_pattern(skill: str) -> re.Pattern[str]:
    """Whole-word, case-insensitive match that also works for skills like C++, C# and CI/CD.

    A plain word boundary fails on "C++" and would let "java" match inside "javascript".
    """
    escaped = re.escape(" ".join(skill.split())).replace(r"\ ", " ").replace(" ", r"\s+")
    return re.compile(rf"(?<![\w+#]){escaped}(?![\w+#])", re.IGNORECASE)


def names_skill(text: str, skill: str) -> bool:
    """True if ``text`` has the skill's name as whole words: singular or plural, and written
    together or apart ("frontend" is "front-end" and "front end")."""
    text, name = text.replace("-", " "), skill.replace("-", " ").strip()
    other = name[:-1] if name.lower().endswith("s") else f"{name}s"
    return any(_name_pattern(form).search(text) for form in (name, other) if form)


@lru_cache(maxsize=1024)
def _name_pattern(name: str) -> re.Pattern[str]:
    letters = "".join(name.split())
    if len(letters) < 6:  # too short to allow gaps: "Go" isn't "G o"
        return skill_pattern(name)
    spelled = r"\s*".join(map(re.escape, letters))
    return re.compile(rf"(?<![\w+#]){spelled}(?![\w+#])", re.IGNORECASE)


def tokenize(text: str) -> list[str]:
    return TOKEN_RE.findall(text.lower())


def line_at(text: str, pos: int) -> str:
    """The full line of ``text`` that contains character ``pos``."""
    start = text.rfind("\n", 0, pos) + 1
    end = text.find("\n", pos)
    return text[start : end if end != -1 else len(text)].strip()


def locate(text: str, *needles: str) -> str | None:
    """The line of ``text`` holding the first needle found (whitespace and case ignored).

    The grounding check for quotes a model gives you: None means it isn't in the text.
    """
    for needle in needles:
        words = needle.split()
        if not words:
            continue
        match = re.search(r"\s+".join(map(re.escape, words)), text, re.IGNORECASE)
        if match:
            return line_at(text, match.start())
    return None
