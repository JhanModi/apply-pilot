"""Fetchers turn a source into a Document. Postings are always marked untrusted."""

import ipaddress
import socket
from collections.abc import Callable
from pathlib import Path
from urllib.parse import urljoin, urlsplit

import httpx

from applypilot.schemas import Document


class FileFetcher:
    """Reads a saved posting from disk.

    Only files inside ``root`` are allowed, so an API caller can't ask for ``../.env``.
    """

    def __init__(self, root: Path) -> None:
        self.root = root.resolve()

    def fetch(self, source: str) -> Document:
        path = Path(source).resolve()
        if not path.is_relative_to(self.root):
            raise PermissionError(f"{source!r} is outside the allowed folder {self.root}")
        if not path.is_file():
            raise FileNotFoundError(f"No posting at {source!r}")
        return Document(source=source, text=path.read_text(encoding="utf-8"), trust="untrusted")


def _resolve(host: str) -> list[str]:
    return [str(info[4][0]) for info in socket.getaddrinfo(host, None)]


class WebFetcher:
    """Downloads ``http(s)://`` postings; anything else is read as a file by ``FileFetcher``.

    Safety basics for fetching URLs a caller gives you: http(s) only, a timeout, a size
    limit, and no requests to your own machine or private network (so the API can't be used
    to reach internal services). Each redirect is checked again.

    Works for pages that arrive as HTML (Greenhouse, Lever, most company sites). Pages that
    need JavaScript or a login (LinkedIn, Workday) come back empty or as a login page: save
    the text to a ``.txt`` file instead. Improvement idea: save a snapshot of every fetched
    page, so eval runs stay reproducible after the posting goes offline.
    """

    MAX_REDIRECTS = 5

    def __init__(
        self,
        root: Path,
        timeout_s: float = 20.0,
        max_bytes: int = 2_000_000,
        transport: httpx.BaseTransport | None = None,
        resolve: Callable[[str], list[str]] = _resolve,
    ) -> None:
        self.files = FileFetcher(root)
        self.max_bytes = max_bytes
        self.resolve = resolve  # tests pass a fake, so they need no DNS
        self._http = httpx.Client(
            timeout=timeout_s,
            transport=transport,
            headers={"User-Agent": "ApplyPilot/0.1 (personal job-search tool)"},
        )

    def fetch(self, source: str) -> Document:
        if not source.lower().startswith(("http://", "https://")):
            return self.files.fetch(source)
        url = source
        for _ in range(self.MAX_REDIRECTS + 1):
            self._check_public(url)
            with self._http.stream("GET", url) as response:
                if response.has_redirect_location:
                    url = urljoin(url, response.headers["location"])
                    continue
                response.raise_for_status()
                body = bytearray()
                for part in response.iter_bytes():
                    body += part
                    if len(body) > self.max_bytes:
                        raise ValueError(f"{source!r} is larger than {self.max_bytes} bytes")
                text = body.decode(response.encoding or "utf-8", errors="replace")
            return Document(source=source, text=text, trust="untrusted")
        raise ValueError(f"{source!r} redirected more than {self.MAX_REDIRECTS} times")

    def _check_public(self, url: str) -> None:
        parts = urlsplit(url)
        if parts.scheme not in ("http", "https") or not parts.hostname:
            raise PermissionError(f"Only http(s) URLs are allowed, got {url!r}")
        try:
            addresses = self.resolve(parts.hostname)
        except OSError as exc:
            raise ValueError(f"Can't resolve {parts.hostname!r}: {exc}") from exc
        for address in addresses:
            if not ipaddress.ip_address(address.split("%")[0]).is_global:
                raise PermissionError(f"{parts.hostname!r} is a private or local address")
