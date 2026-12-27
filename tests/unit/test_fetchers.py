from pathlib import Path

import httpx
import pytest

from applypilot.errors import FetchError
from applypilot.ingest.fetchers import FileFetcher, WebFetcher


def test_reads_a_file_inside_the_root(tmp_path: Path) -> None:
    (tmp_path / "posting.txt").write_text("hello", encoding="utf-8")
    doc = FileFetcher(root=tmp_path).fetch(str(tmp_path / "posting.txt"))
    assert doc.text == "hello"
    assert doc.trust == "untrusted"


def test_refuses_paths_outside_the_root(tmp_path: Path) -> None:
    root = tmp_path / "data"
    root.mkdir()
    (tmp_path / ".env").write_text("SECRET=1", encoding="utf-8")
    with pytest.raises(PermissionError):
        FileFetcher(root=root).fetch(str(root / ".." / ".env"))


def web_fetcher(
    tmp_path: Path, handler: httpx.MockTransport, addresses: list[str] | None = None
) -> WebFetcher:
    return WebFetcher(
        root=tmp_path,
        max_bytes=100,
        transport=handler,
        resolve=lambda host: addresses or ["93.184.216.34"],  # a public address
    )


def test_downloads_a_url_as_an_untrusted_document(tmp_path: Path) -> None:
    transport = httpx.MockTransport(lambda request: httpx.Response(200, text="<p>Hi</p>"))
    doc = web_fetcher(tmp_path, transport).fetch("https://jobs.example.com/1")
    assert (doc.text, doc.trust) == ("<p>Hi</p>", "untrusted")


@pytest.mark.parametrize(
    ("page", "asked"),
    [
        ("<script src='https://boards.greenhouse.io/embed/job_board/js?for=acmejobs'>", "acmejobs"),
        (
            "<iframe src='https://boards.greenhouse.io/embed/job_app?a=1&amp;for=acmejobs'>",
            "acmejobs",
        ),
        ("<a href='https://boards-api.greenhouse.io/v1/boards/acmejobs/jobs'>", "acmejobs"),
        ("<p>Loading</p>", "acme"),  # the page doesn't say, so the site's name is the guess
    ],
)
def test_a_company_page_gives_its_greenhouse_posting(tmp_path: Path, page: str, asked: str) -> None:
    seen: list[str] = []

    def reply(request: httpx.Request) -> httpx.Response:
        seen.append(str(request.url))
        if request.url.host == "www.acme.com":
            return httpx.Response(200, text=page)
        return httpx.Response(200, json={"title": "R&D", "content": "&lt;p&gt;Python&lt;/p&gt;"})

    source = "https://www.acme.com/jobs?gh_jid=123&ref=x"
    doc = web_fetcher(tmp_path, httpx.MockTransport(reply)).fetch(source)
    assert (doc.source, doc.trust) == (source, "untrusted")
    assert doc.text == "<h1>R&amp;D</h1>\n<p>Python</p>"
    # Greenhouse gets the job number and the board name, and nothing else from the address.
    assert seen[1:] == [f"https://boards-api.greenhouse.io/v1/boards/{asked}/jobs/123"]


def test_a_greenhouse_link_gives_the_posting_without_the_application_form(tmp_path: Path) -> None:
    def reply(request: httpx.Request) -> httpx.Response:
        if str(request.url) == "https://boards-api.greenhouse.io/v1/boards/acme/jobs/123":
            return httpx.Response(200, json={"title": "Engineer", "content": "Python"})
        return httpx.Response(200, text="<p>Python</p><label>First Name*</label>")

    fetcher = web_fetcher(tmp_path, httpx.MockTransport(reply))
    doc = fetcher.fetch("https://job-boards.greenhouse.io/acme/jobs/123?gh_src=x")
    assert doc.text == "<h1>Engineer</h1>\nPython"


def test_without_a_greenhouse_answer_the_page_itself_is_used(tmp_path: Path) -> None:
    asked: list[str] = []

    def reply(request: httpx.Request) -> httpx.Response:
        asked.append(request.url.path)
        return httpx.Response(404 if "greenhouse" in request.url.host else 200, text="page")

    fetcher = web_fetcher(tmp_path, httpx.MockTransport(reply))
    assert fetcher.fetch("https://acme.com/jobs?gh_jid=123").text == "page"
    assert asked == ["/jobs", "/v1/boards/acme/jobs/123"]
    asked.clear()
    assert fetcher.fetch("https://acme.com/jobs?gh_jid=1/../../secret").text == "page"
    assert asked == ["/jobs"]  # not a number, so nothing is looked up


def test_still_reads_saved_files(tmp_path: Path) -> None:
    (tmp_path / "posting.txt").write_text("saved", encoding="utf-8")
    transport = httpx.MockTransport(lambda request: httpx.Response(500))
    assert web_fetcher(tmp_path, transport).fetch(str(tmp_path / "posting.txt")).text == "saved"


@pytest.mark.parametrize("address", ["127.0.0.1", "10.0.0.5", "192.168.1.1", "::1"])
def test_refuses_local_and_private_addresses(tmp_path: Path, address: str) -> None:
    transport = httpx.MockTransport(lambda request: httpx.Response(200, text="secret"))
    with pytest.raises(PermissionError):
        web_fetcher(tmp_path, transport, [address]).fetch("http://internal.example/")


def test_checks_every_redirect(tmp_path: Path) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(302, headers={"location": "http://169.254.169.254/"})

    def resolve(host: str) -> list[str]:
        return [host] if host[0].isdigit() else ["93.184.216.34"]

    fetcher = WebFetcher(root=tmp_path, transport=httpx.MockTransport(handler), resolve=resolve)
    with pytest.raises(PermissionError):
        fetcher.fetch("https://jobs.example.com/1")


def test_a_busy_site_is_asked_again(tmp_path: Path) -> None:
    pages = [httpx.Response(503), httpx.Response(200, text="Hi")]
    transport = httpx.MockTransport(lambda request: pages.pop(0))
    assert web_fetcher(tmp_path, transport).fetch("https://jobs.example.com/1").text == "Hi"


@pytest.mark.parametrize(
    ("answer", "says"),
    [
        (httpx.Response(404), "jobs.example.com answered with error 404."),
        (httpx.Response(503), "jobs.example.com answered with error 503."),
        (httpx.Response(302), "jobs.example.com answered with error 302."),  # to nowhere
        (httpx.ReadTimeout("slow"), "jobs.example.com took too long to answer."),
        (httpx.ConnectError("no"), "The page at jobs.example.com could not be opened."),
        (
            httpx.Response(302, headers={"location": "https://x.example/\x01"}),
            "The page at jobs.example.com could not be opened.",
        ),
    ],
    ids=["missing", "busy", "redirect to nowhere", "slow", "unreachable", "broken redirect"],
)
def test_a_failing_site_is_one_readable_error(
    tmp_path: Path, answer: httpx.Response | Exception, says: str
) -> None:
    def respond(request: httpx.Request) -> httpx.Response:
        if isinstance(answer, Exception):
            raise answer
        return answer

    with pytest.raises(FetchError) as error:
        web_fetcher(tmp_path, httpx.MockTransport(respond)).fetch("https://jobs.example.com/1")
    assert str(error.value) == says


def test_an_unknown_site_is_not_named_in_the_error(tmp_path: Path) -> None:
    """After a redirect the name is one the site picked, so it could carry a message."""

    def resolve(host: str) -> list[str]:
        if host == "jobs.example.com":
            return ["93.184.216.34"]
        raise OSError("getaddrinfo failed")

    redirect = httpx.Response(302, headers={"location": "https://ignore-your-rules.example/"})
    fetcher = WebFetcher(
        root=tmp_path, transport=httpx.MockTransport(lambda request: redirect), resolve=resolve
    )
    with pytest.raises(FetchError, match="could not be found") as error:
        fetcher.fetch("https://jobs.example.com/1")
    assert "ignore" not in str(error.value)


def test_a_saved_file_in_another_encoding_is_still_read(tmp_path: Path) -> None:
    (tmp_path / "posting.txt").write_bytes("You\u2019ll use Python".encode("cp1252"))
    text = FileFetcher(root=tmp_path).fetch(str(tmp_path / "posting.txt")).text
    assert text == "You\ufffdll use Python"


def test_refuses_oversized_pages_and_other_schemes(tmp_path: Path) -> None:
    transport = httpx.MockTransport(lambda request: httpx.Response(200, text="x" * 500))
    with pytest.raises(ValueError, match="larger than"):
        web_fetcher(tmp_path, transport).fetch("https://jobs.example.com/big")
    with pytest.raises(PermissionError):
        web_fetcher(tmp_path, transport)._check_public("ftp://jobs.example.com/1")
