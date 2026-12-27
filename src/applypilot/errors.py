"""Failures a user can do something about.

Every adapter (model client, embedder, fetcher, tracker) turns its own library's errors into
one of these, so the CLI, the API and the MCP server never see an httpx or sqlite3 error.
The message is written for a person: what went wrong, then what to do about it.
"""


class ApplyPilotError(Exception):
    """Base class: ``str(error)`` is safe and useful to show."""


class FetchError(ApplyPilotError):
    """The posting's site failed. In our own words: the site controls the original ones."""


class ProfileError(ApplyPilotError):
    """One of your own profile files can't be read."""


class TrackerError(ApplyPilotError):
    """The tracker database can't be read or written."""


class LLMError(ApplyPilotError):
    """Base class for everything that can go wrong with a model."""


class LLMUnavailableError(LLMError):
    """The model server is off, busy, or doesn't have the model. Retrying didn't help."""


class ContextLengthError(LLMError):
    """The prompt, or the reply to it, doesn't fit. A shorter prompt can work."""


class LLMOutputError(LLMError):
    """The model answered, but not in the shape we asked for, even after a retry."""


class TokenLimitError(LLMError):
    """This run has used all the tokens it is allowed."""
