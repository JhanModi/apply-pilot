"""Try again when a request fails in a way that usually passes by itself.

Only safe for requests that change nothing on the other side: asking a model, reading a page.
"""

import logging
from collections.abc import Callable
from time import sleep

import httpx

logger = logging.getLogger(__name__)

WAITS_S = (0.5, 1.0)  # before the second and the third try
MAX_WAIT_S = 10.0  # a server that asks for more patience than this gets an error instead
TEMPORARY_STATUS = frozenset({429, 500, 502, 503, 504})


def with_retry[T](request: Callable[[], T]) -> T:
    """Run ``request``, which must raise httpx errors, up to three times."""
    for wait in WAITS_S:
        try:
            return request()
        except httpx.HTTPError as exc:
            pause = max(wait, _asked_to_wait(exc))
            if not _is_temporary(exc) or pause > MAX_WAIT_S:
                raise
            logger.warning("%s. Trying again in %.1f s.", _short(exc), pause)
        sleep(pause)
    return request()


def _is_temporary(exc: httpx.HTTPError) -> bool:
    """A full server or a dropped connection, yes. A slow answer, no: we already waited for
    the whole timeout, and the same work would most likely be just as slow again."""
    if isinstance(exc, httpx.HTTPStatusError):
        return exc.response.status_code in TEMPORARY_STATUS
    if isinstance(exc, httpx.TimeoutException):
        return isinstance(exc, httpx.ConnectTimeout)
    return isinstance(exc, httpx.NetworkError | httpx.RemoteProtocolError)


def _asked_to_wait(exc: httpx.HTTPError) -> float:
    """The seconds in a ``Retry-After`` header, which free model tiers send with a 429."""
    if not isinstance(exc, httpx.HTTPStatusError):
        return 0.0
    try:
        return float(exc.response.headers.get("retry-after", 0))
    except ValueError:  # it can also be a date; then our own wait has to do
        return 0.0


def _short(exc: httpx.HTTPError) -> str:
    host = exc.request.url.host
    if isinstance(exc, httpx.HTTPStatusError):
        return f"{host} answered with error {exc.response.status_code}"
    return f"The connection to {host} failed"
