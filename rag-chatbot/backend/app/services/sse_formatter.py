"""SSE (Server-Sent Events) formatter for streaming LangGraph tokens to clients.

Formats individual tokens and metadata into the SSE wire protocol:
  data: <payload>\n\n

Provides a generator wrapper that converts a LangGraph token stream into
a sequence of SSE-formatted strings suitable for a StreamingResponse.
"""

import json
from collections.abc import AsyncIterator, Iterator
from typing import Any

from app.models.schemas import SourceReference


# ---------------------------------------------------------------------------
# Low-level formatters
# ---------------------------------------------------------------------------


def format_token_event(token: str) -> str:
    """Format a single token string as an SSE event.

    Parameters
    ----------
    token:
        The token text to send. May contain unicode, special characters,
        or be an empty string.

    Returns
    -------
    A string in the form ``data: <token>\\n\\n``.
    """
    return f"data: {token}\n\n"


def format_sources_event(sources: list[SourceReference]) -> str:
    """Format source references as a JSON SSE event.

    Parameters
    ----------
    sources:
        List of SourceReference objects to serialise.

    Returns
    -------
    SSE event with JSON payload, e.g.
    ``data: {"sources": [{"filename": "a.pdf", "page_number": 1}]}\\n\\n``
    """
    payload = {"sources": [s.model_dump() for s in sources]}
    return f"data: {json.dumps(payload)}\n\n"


def format_done_event() -> str:
    """Return the sentinel SSE event that signals the end of the stream.

    Returns
    -------
    ``data: [DONE]\\n\\n``
    """
    return "data: [DONE]\n\n"


# ---------------------------------------------------------------------------
# Stream wrappers
# ---------------------------------------------------------------------------


def sse_stream(
    token_iterator: Iterator[str],
    sources: list[SourceReference] | None = None,
) -> Iterator[str]:
    """Wrap a synchronous token iterator into SSE-formatted events.

    Yields one ``data: <token>\\n\\n`` per token, then optionally a sources
    event, and finally a ``[DONE]`` sentinel.

    Parameters
    ----------
    token_iterator:
        An iterator of token strings (e.g. from LangGraph streaming).
    sources:
        Optional list of source references to emit before the done event.
    """
    for token in token_iterator:
        yield format_token_event(token)

    if sources:
        yield format_sources_event(sources)

    yield format_done_event()


async def async_sse_stream(
    token_iterator: AsyncIterator[str],
    sources: list[SourceReference] | None = None,
) -> AsyncIterator[str]:
    """Wrap an async token iterator into SSE-formatted events.

    Async counterpart of :func:`sse_stream`.
    """
    async for token in token_iterator:
        yield format_token_event(token)

    if sources:
        yield format_sources_event(sources)

    yield format_done_event()
