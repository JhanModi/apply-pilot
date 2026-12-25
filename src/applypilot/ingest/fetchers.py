"""Fetchers turn a source into a Document. Postings are always marked untrusted."""

import ipaddress
import json
import re
import socket
from collections.abc import Callable
from functools import partial
from html import escape, unescape
from pathlib import Path
from urllib.parse import parse_qs, urljoin, urlsplit

import httpx

from applypilot.errors import FetchError
from applypilot.retry import with_retry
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
        # replace: a file saved in another encoding shouldn't stop the run over a curly quote.
        text = path.read_text(encoding="utf-8", errors="replace")
        return Document(source=source, text=text, trust="untrusted")


def _resolve(host: str) -> list[str]:
    return [str(info[4][0]) for info in socket.getaddrinfo(host, None)]


GREENHOUSE_API = "https://boards-api.greenhouse.io/v1/boards"
_BOARD_IN_PAGE = re.compile(
    r"greenhouse\.io/(?:embed/[^\"'`\s<>]*?[?&;]for=|v1/boards/|(?!embed|v1))(\w+)", re.I
)


def _greenhouse_jobs(source: str, page: str) -> list[str]:
    """Where Greenhouse's public API may have the posting on this page.

    On Greenhouse's own site the page also holds the whole application form, which the API
    leaves out. Many companies show the posting on their own site instead, as
    ``?gh_jid=<number>``, and load it with JavaScript. The API needs the company's board
    name too: usually the page says it, and otherwise the site's own name is a good guess.
    A wrong guess finds nothing, because the number has to be on that board.
    """
    parts = urlsplit(source)
    if parts.hostname in ("job-boards.greenhouse.io", "boards.greenhouse.io"):
        direct = re.fullmatch(r"/(\w+)/jobs/([0-9]{1,20})/?", parts.path)
        return [f"{GREENHOUSE_API}/{direct[1]}/jobs/{direct[2]}"] if direct else []
    number = parse_qs(parts.query).get("gh_jid", [""])[0]
    if not re.fullmatch(r"[0-9]{1,20}", number):
        return []
    site_name = (parts.hostname or "").split(".")[-2:][0]
    in_page = list(dict.fromkeys(_BOARD_IN_PAGE.findall(page)))[:2]
    boards = dict.fromkeys([*in_page, site_name])
    return [f"{GREENHOUSE_API}/{board}/jobs/{number}" for board in boards]


class WebFetcher:
    """Downloads ``http(s)://`` postings; anything else is read as a file by ``FileFetcher``.

    Safety basics for fetching URLs a caller gives you: http(s) only, a timeout, a size
    limit, and no requests to your own machine or private network (so the API can't be used
    to reach internal services). Each redirect is checked again. A site that is briefly busy
    is asked again; after that you get a ``FetchError`` in our own words.

    Works for pages that arrive with the posting in their HTML (Greenhouse, Lever, Ashby,
    Workday, most company sites), and for company pages that load a Greenhouse posting with
    JavaScript. Other pages come back empty, or as a login page (LinkedIn): save the text to
    a ``.txt`` file instead.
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
        site = urlsplit(source).hostname
        try:
            text = with_retry(lambda: self._download(source))
        except httpx.HTTPStatusError as exc:
            raise FetchError(f"{site} answered with error {exc.response.status_code}.") from exc
        except httpx.TimeoutException as exc:
            raise FetchError(f"{site} took too long to answer.") from exc
        except (httpx.HTTPError, httpx.InvalidURL) as exc:
            raise FetchError(f"The page at {site} could not be opened.") from exc
        title, posting = self._from_greenhouse(source, text) or ("", text)
        return Document(source=source, title=title, text=posting, trust="untrusted")

    def _from_greenhouse(self, source: str, page: str) -> tuple[str, str] | None:
        """The title and the posting as Greenhouse has them. The request holds the job number
        from ``source`` and a board name, nothing else, and any trouble just means "use the
        page"."""
        for address in _greenhouse_jobs(source, page):
            try:
                job = json.loads(with_retry(partial(self._download, address)))
                title, content = job["title"], job["content"]
            except (httpx.HTTPError, FetchError, PermissionError, ValueError, KeyError, TypeError):
                continue
            if content:
                names = [str(name) for name in (title, job.get("company_name")) if name]
                page = f"<h1>{escape(str(title))}</h1>\n{unescape(str(content))}"
                return " at ".join(names), page
        return None

    def _download(self, source: str) -> str:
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
                return body.decode(response.encoding or "utf-8", errors="replace")
        raise ValueError(f"{source!r} redirected more than {self.MAX_REDIRECTS} times")

    def _check_public(self, url: str) -> None:
        parts = urlsplit(url)
        if parts.scheme not in ("http", "https") or not parts.hostname:
            raise PermissionError(f"Only http(s) URLs are allowed, got {url!r}")
        try:
            addresses = self.resolve(parts.hostname)
        except (OSError, UnicodeError) as exc:
            # No name here: after a redirect it would be one the site picked.
            raise FetchError(
                "The site could not be found. Check the address and your connection."
            ) from exc
        for address in addresses:
            if not ipaddress.ip_address(address.split("%")[0]).is_global:
                raise PermissionError(f"{parts.hostname!r} is a private or local address")
