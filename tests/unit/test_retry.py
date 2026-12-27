import httpx
import pytest

from applypilot.retry import with_retry


class Server:
    """Gives its answers in order: a status, a (status, headers) pair, or an error to raise."""

    def __init__(self, *answers: int | tuple[int, dict[str, str]] | Exception) -> None:
        self.answers = list(answers)
        self.asked = 0
        self.http = httpx.Client(transport=httpx.MockTransport(self.respond))

    def respond(self, request: httpx.Request) -> httpx.Response:
        self.asked += 1
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        status, headers = answer if isinstance(answer, tuple) else (answer, {})
        return httpx.Response(status, headers=headers)

    def ask(self) -> int:
        return with_retry(lambda: self.http.get("http://x.test/").raise_for_status()).status_code


@pytest.mark.parametrize(
    "hiccup",
    [503, 429, 500, httpx.ConnectError("off"), httpx.RemoteProtocolError("dropped")],
    ids=["busy", "rate limit", "server error", "refused", "dropped"],
)
def test_a_hiccup_is_retried(hiccup: int | Exception, waits: list[float]) -> None:
    assert Server(hiccup, 200).ask() == 200
    assert waits == [0.5]


def test_gives_up_after_three_tries(waits: list[float]) -> None:
    server = Server(503, 503, 503)
    with pytest.raises(httpx.HTTPStatusError):
        server.ask()
    assert server.asked == 3
    assert waits == [0.5, 1.0]


@pytest.mark.parametrize("final", [404, 400, 401, httpx.ReadTimeout("slow")])
def test_what_would_fail_again_is_not_retried(final: int | Exception, waits: list[float]) -> None:
    server = Server(final)
    with pytest.raises(httpx.HTTPError):
        server.ask()
    assert (server.asked, waits) == (1, [])


def test_waits_as_long_as_the_server_asks_within_reason(waits: list[float]) -> None:
    assert Server((429, {"retry-after": "4"}), 200).ask() == 200
    assert waits == [4.0]

    too_long = Server((429, {"retry-after": "3600"}), 200)
    with pytest.raises(httpx.HTTPStatusError):
        too_long.ask()
    assert too_long.asked == 1

    a_date = Server((503, {"retry-after": "Fri, 25 Dec 2026 10:00:00 GMT"}), 200)
    assert a_date.ask() == 200
    assert waits == [4.0, 0.5]
