from concurrent.futures import ThreadPoolExecutor

import pytest

from applypilot.errors import TokenLimitError
from applypilot.llm.base import ChatMessage
from applypilot.llm.budget import token_limit
from applypilot.llm.fake import FakeLLM

HI = [ChatMessage(role="user", content="hi")]


def calls_until_stopped(limit: int, tokens: int | None, prompt: str = "") -> int:
    llm = FakeLLM(["x" * 400], tokens=tokens)
    with token_limit(limit), pytest.raises(TokenLimitError, match="limit is"):
        for _ in range(100):
            llm.chat([ChatMessage(role="user", content=prompt)])
    return len(llm.calls)


def test_stops_before_the_first_call_over_the_limit() -> None:
    assert calls_until_stopped(limit=1000, tokens=300) == 4  # 900 is still under
    assert calls_until_stopped(limit=1000, tokens=500) == 2


def test_a_server_that_reports_no_usage_is_still_limited() -> None:
    # 400 characters in and 400 out is about 200 tokens a call.
    assert calls_until_stopped(limit=1000, tokens=None, prompt="y" * 400) == 5


def test_every_run_has_its_own_limit() -> None:
    llm = FakeLLM(tokens=100)

    def one_run() -> int:
        with token_limit(250):
            for _ in range(3):
                llm.chat(HI)
        return 3

    assert one_run() + one_run() == 6  # one after the other...
    with ThreadPoolExecutor(4) as pool:  # ...and at the same time, as in the API
        assert sum(pool.map(lambda _: one_run(), range(20))) == 60
    llm.chat(HI)  # outside a run there is no limit
