from pathlib import Path

import httpx
import pytest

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


def test_a_redirect_to_nowhere_is_an_ordinary_http_error(tmp_path: Path) -> None:
    transport = httpx.MockTransport(lambda request: httpx.Response(302))
    with pytest.raises(httpx.HTTPStatusError):
        web_fetcher(tmp_path, transport).fetch("https://jobs.example.com/1")


def test_refuses_oversized_pages_and_other_schemes(tmp_path: Path) -> None:
    transport = httpx.MockTransport(lambda request: httpx.Response(200, text="x" * 500))
    with pytest.raises(ValueError, match="larger than"):
        web_fetcher(tmp_path, transport).fetch("https://jobs.example.com/big")
    with pytest.raises(PermissionError):
        web_fetcher(tmp_path, transport)._check_public("ftp://jobs.example.com/1")
