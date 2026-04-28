"""Unit tests for the SSE streaming formatter."""

import asyncio
import json

import pytest

from app.models.schemas import SourceReference
from app.services.sse_formatter import (
    async_sse_stream,
    format_done_event,
    format_sources_event,
    format_token_event,
    sse_stream,
)


# ---------------------------------------------------------------------------
# format_token_event
# ---------------------------------------------------------------------------


class TestFormatTokenEvent:
    def test_basic_token(self):
        assert format_token_event("hello") == "data: hello\n\n"

    def test_empty_string(self):
        assert format_token_event("") == "data: \n\n"

    def test_unicode_characters(self):
        result = format_token_event("こんにちは")
        assert result == "data: こんにちは\n\n"

    def test_emoji(self):
        result = format_token_event("👋🌍")
        assert result == "data: 👋🌍\n\n"

    def test_special_characters(self):
        result = format_token_event("<script>alert('xss')</script>")
        assert result == "data: <script>alert('xss')</script>\n\n"

    def test_newline_in_token(self):
        result = format_token_event("line1\nline2")
        assert result == "data: line1\nline2\n\n"

    def test_whitespace_token(self):
        assert format_token_event(" ") == "data:  \n\n"

    def test_tab_character(self):
        assert format_token_event("\t") == "data: \t\n\n"

    def test_token_with_colon(self):
        result = format_token_event("key: value")
        assert result == "data: key: value\n\n"


# ---------------------------------------------------------------------------
# format_sources_event
# ---------------------------------------------------------------------------


class TestFormatSourcesEvent:
    def test_single_source(self):
        sources = [SourceReference(filename="doc.pdf", page_number=1)]
        result = format_sources_event(sources)
        assert result.startswith("data: ")
        assert result.endswith("\n\n")

        payload = json.loads(result[len("data: "):-2])
        assert payload == {"sources": [{"filename": "doc.pdf", "page_number": 1}]}

    def test_multiple_sources(self):
        sources = [
            SourceReference(filename="a.pdf", page_number=1),
            SourceReference(filename="b.pdf", page_number=3),
        ]
        result = format_sources_event(sources)
        payload = json.loads(result[len("data: "):-2])
        assert len(payload["sources"]) == 2
        assert payload["sources"][0]["filename"] == "a.pdf"
        assert payload["sources"][1]["page_number"] == 3

    def test_empty_sources_list(self):
        result = format_sources_event([])
        payload = json.loads(result[len("data: "):-2])
        assert payload == {"sources": []}

    def test_unicode_filename(self):
        sources = [SourceReference(filename="文書.pdf", page_number=1)]
        result = format_sources_event(sources)
        payload = json.loads(result[len("data: "):-2])
        assert payload["sources"][0]["filename"] == "文書.pdf"


# ---------------------------------------------------------------------------
# format_done_event
# ---------------------------------------------------------------------------


class TestFormatDoneEvent:
    def test_done_event(self):
        assert format_done_event() == "data: [DONE]\n\n"

    def test_starts_with_data_prefix(self):
        assert format_done_event().startswith("data: ")

    def test_ends_with_double_newline(self):
        assert format_done_event().endswith("\n\n")


# ---------------------------------------------------------------------------
# sse_stream (synchronous generator)
# ---------------------------------------------------------------------------


class TestSseStream:
    def test_tokens_only(self):
        tokens = ["Hello", " ", "world"]
        events = list(sse_stream(iter(tokens)))
        assert events == [
            "data: Hello\n\n",
            "data:  \n\n",
            "data: world\n\n",
            "data: [DONE]\n\n",
        ]

    def test_tokens_with_sources(self):
        tokens = ["answer"]
        sources = [SourceReference(filename="doc.pdf", page_number=2)]
        events = list(sse_stream(iter(tokens), sources=sources))

        assert events[0] == "data: answer\n\n"
        # Second event is the sources JSON
        payload = json.loads(events[1][len("data: "):-2])
        assert payload["sources"][0]["filename"] == "doc.pdf"
        # Last event is DONE
        assert events[-1] == "data: [DONE]\n\n"
        assert len(events) == 3

    def test_empty_token_stream(self):
        events = list(sse_stream(iter([])))
        assert events == ["data: [DONE]\n\n"]

    def test_empty_token_stream_with_sources(self):
        sources = [SourceReference(filename="doc.pdf", page_number=1)]
        events = list(sse_stream(iter([]), sources=sources))
        assert len(events) == 2
        assert events[-1] == "data: [DONE]\n\n"

    def test_no_sources_event_when_sources_none(self):
        events = list(sse_stream(iter(["tok"]), sources=None))
        assert len(events) == 2  # token + DONE

    def test_no_sources_event_when_sources_empty(self):
        events = list(sse_stream(iter(["tok"]), sources=[]))
        assert len(events) == 2  # token + DONE (empty list is falsy)

    def test_unicode_tokens_in_stream(self):
        tokens = ["日本語", "テスト"]
        events = list(sse_stream(iter(tokens)))
        assert events[0] == "data: 日本語\n\n"
        assert events[1] == "data: テスト\n\n"

    def test_all_events_have_sse_format(self):
        tokens = ["a", "b", "c"]
        sources = [SourceReference(filename="x.pdf", page_number=1)]
        for event in sse_stream(iter(tokens), sources=sources):
            assert event.startswith("data: ")
            assert event.endswith("\n\n")


# ---------------------------------------------------------------------------
# async_sse_stream
# ---------------------------------------------------------------------------


class TestAsyncSseStream:
    @pytest.mark.asyncio
    async def test_async_tokens_only(self):
        async def _tokens():
            for t in ["Hello", " ", "world"]:
                yield t

        events = [e async for e in async_sse_stream(_tokens())]
        assert events == [
            "data: Hello\n\n",
            "data:  \n\n",
            "data: world\n\n",
            "data: [DONE]\n\n",
        ]

    @pytest.mark.asyncio
    async def test_async_with_sources(self):
        async def _tokens():
            yield "answer"

        sources = [SourceReference(filename="doc.pdf", page_number=5)]
        events = [e async for e in async_sse_stream(_tokens(), sources=sources)]

        assert len(events) == 3
        payload = json.loads(events[1][len("data: "):-2])
        assert payload["sources"][0]["page_number"] == 5
        assert events[-1] == "data: [DONE]\n\n"

    @pytest.mark.asyncio
    async def test_async_empty_stream(self):
        async def _tokens():
            return
            yield  # noqa: unreachable — makes this an async generator

        events = [e async for e in async_sse_stream(_tokens())]
        assert events == ["data: [DONE]\n\n"]
