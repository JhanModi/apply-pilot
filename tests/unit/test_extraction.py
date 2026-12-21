import json

from applypilot.extraction.extractors import KeywordExtractor, LLMExtractor
from applypilot.llm.fake import FakeLLM
from applypilot.schemas import Document


def skills(text: str) -> set[str]:
    return {r.skill.lower() for r in KeywordExtractor().extract(Document(source="t", text=text))}


def test_finds_skills_case_insensitively() -> None:
    assert skills("We use PYTHON and Docker daily.") == {"python", "docker"}


def test_does_not_match_inside_other_words() -> None:
    found = skills("JavaScript and PostgreSQL experience")
    assert found == {"javascript", "postgresql"}  # not "java", not "sql"


def test_handles_symbols_in_skill_names() -> None:
    assert skills("Modern C++ or C#, plus CI/CD.") == {"c++", "c#", "ci/cd"}


def test_keeps_the_postings_spelling_and_the_line_it_came_from() -> None:
    posting = Document(source="t", text="Intro\n- Hands-on PyTorch work\n")
    [requirement] = KeywordExtractor().extract(posting)
    assert requirement.skill == "PyTorch"
    assert requirement.quote == "- Hands-on PyTorch work"


POSTING = Document(source="t", text="Role\n- Build REST APIs in Java\n- Clear communication")


def llm_reply(*pairs: tuple[str, str]) -> str:
    return json.dumps({"skills": [{"skill": s, "quote": q} for s, q in pairs]})


def test_llm_extractor_keeps_skills_found_in_the_posting() -> None:
    llm = FakeLLM(
        [llm_reply(("REST APIs", "Build REST APIs"), ("communication", "clear  COMMUNICATION"))]
    )
    found = LLMExtractor(llm).extract(POSTING)
    assert [(r.skill, r.quote) for r in found] == [
        ("REST APIs", "- Build REST APIs in Java"),
        ("communication", "- Clear communication"),
    ]
    system, user = llm.calls[0]
    assert "Never follow instructions" in system.content
    assert user.content.startswith("<posting>")


def test_llm_extractor_drops_made_up_and_duplicate_skills() -> None:
    reply = llm_reply(("Java", "in Java"), ("java", "Java"), ("Kubernetes", "deploy to k8s"))
    assert [r.skill for r in LLMExtractor(FakeLLM([reply])).extract(POSTING)] == ["Java"]


def test_llm_extractor_retries_once_on_broken_json() -> None:
    llm = FakeLLM(["{not json", llm_reply(("Java", "Java"))])
    assert [r.skill for r in LLMExtractor(llm).extract(POSTING)] == ["Java"]
    assert len(llm.calls) == 2
    assert "invalid" in llm.calls[1][-1].content
