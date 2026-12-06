"""The Claude query expander's request, its handling of each reply, and its cache.

The HTTP layer is replaced, so nothing leaves the machine: these check what is sent
and what is kept, not how good the model's suggestions are.
"""

import asyncio
import json
import logging
from collections.abc import Callable, Coroutine
from typing import Any

import httpx2
import pytest
from anthropic import AsyncAnthropic, DefaultAsyncHttpxClient
from pydantic import SecretStr, ValidationError

from client_document_search.config import Settings
from client_document_search.query_expander import (
    MAX_PHRASES,
    SYSTEM_PROMPT,
    ClaudeQueryExpander,
)
from client_document_search.services.query_expansion import Concept

QUERY = "inheritance"
PROBATE = {"concept": "proof of inheritance", "phrases": ["grant of probate", "will"]}

type Handler = (
    Callable[[httpx2.Request], httpx2.Response]
    | Callable[[httpx2.Request], Coroutine[None, None, httpx2.Response]]
)


def reply(answer: object, stop_reason: str = "end_turn") -> httpx2.Response:
    return httpx2.Response(
        200,
        json={
            "id": "msg_test",
            "type": "message",
            "role": "assistant",
            "model": "claude-haiku-5-5",
            "content": [{"type": "text", "text": json.dumps(answer)}],
            "stop_reason": stop_reason,
            "stop_sequence": None,
            "usage": {"input_tokens": 100, "output_tokens": 20},
        },
    )


class Recorder:
    """Answers every request with `response` and keeps the request bodies."""

    def __init__(self, response: httpx2.Response) -> None:
        self.response = response
        self.bodies: list[dict[str, Any]] = []

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        self.bodies.append(json.loads(request.content))
        return self.response


def expander(handler: Handler, *, timeout: float = 2) -> ClaudeQueryExpander:
    client = AsyncAnthropic(
        api_key="test-key",
        max_retries=0,
        http_client=DefaultAsyncHttpxClient(transport=httpx2.MockTransport(handler)),
    )
    return ClaudeQueryExpander(client, "claude-haiku-5-5", timeout=timeout)


async def test_expand_sends_the_query_as_the_user_message_at_low_effort() -> None:
    recorder = Recorder(reply(PROBATE))

    await expander(recorder).expand(QUERY)

    [body] = recorder.bodies
    assert body["model"] == "claude-haiku-5-5"
    assert body["system"] == SYSTEM_PROMPT
    assert body["messages"] == [{"role": "user", "content": QUERY}]
    assert body["output_config"]["effort"] == "low"


async def test_expand_returns_a_concept_labelled_with_the_model() -> None:
    concept = await expander(Recorder(reply(PROBATE))).expand(QUERY)

    assert concept == Concept(
        name="proof of inheritance",
        triggers=(),
        expansions=("grant of probate", "will"),
        source="claude-haiku-5-5",
    )


async def test_expand_keeps_short_distinct_phrases_only() -> None:
    phrases = [
        "grant  of probate",
        "Grant of Probate",
        "  ",
        "a phrase far too long to be a document type",
        *(f"type {i}" for i in range(20)),
    ]

    concept = await expander(Recorder(reply({"concept": "x", "phrases": phrases}))).expand(QUERY)

    assert concept is not None
    assert concept.expansions[0] == "grant of probate"
    assert len(concept.expansions) == MAX_PHRASES


async def test_expand_without_phrases_returns_none_and_remembers_it() -> None:
    recorder = Recorder(reply({"concept": "", "phrases": []}))
    claude = expander(recorder)

    first = await claude.expand("pizza")
    second = await claude.expand("pizza")

    assert (first, second) == (None, None)
    assert len(recorder.bodies) == 1


@pytest.mark.parametrize(
    ("first", "second"),
    [
        ("Inheritance documents", "document inheritance"),
        ("Наследство", "наследство"),
    ],
)
async def test_expand_asks_once_for_the_same_words_in_any_case_or_order(
    first: str, second: str
) -> None:
    recorder = Recorder(reply(PROBATE))
    claude = expander(recorder)

    await claude.expand(first)
    concept = await claude.expand(second)

    assert concept is not None
    assert len(recorder.bodies) == 1


async def test_expand_asks_again_for_different_words_in_any_script() -> None:
    recorder = Recorder(reply(PROBATE))
    claude = expander(recorder)
    queries = ["наследство", "паспорт", "遺言", "passport Москва", "passport Киев"]

    for query in queries:
        await claude.expand(query)

    assert len(recorder.bodies) == len(queries)


async def test_expand_without_letters_or_digits_returns_none_without_asking() -> None:
    recorder = Recorder(reply(PROBATE))

    concept = await expander(recorder).expand("?!")

    assert concept is None
    assert recorder.bodies == []


@pytest.mark.parametrize(
    "response",
    [
        pytest.param(reply("I can't help with that.", "refusal"), id="refusal"),
        pytest.param(reply(PROBATE, "max_tokens"), id="cut-off"),
        pytest.param(reply({"concept": "x"}), id="missing-phrases"),
        pytest.param(httpx2.Response(500, json={"type": "error"}), id="server-error"),
        pytest.param(httpx2.Response(401, json={"type": "error"}), id="bad-key"),
    ],
)
async def test_expand_failure_returns_none_and_tries_again_next_time(
    response: httpx2.Response,
) -> None:
    recorder = Recorder(response)
    claude = expander(recorder)

    first = await claude.expand(QUERY)
    second = await claude.expand(QUERY)

    assert (first, second) == (None, None)
    assert len(recorder.bodies) == 2


async def test_expand_past_its_deadline_returns_none() -> None:
    async def slow(request: httpx2.Request) -> httpx2.Response:
        await asyncio.sleep(1)
        return reply(PROBATE)

    concept = await expander(slow, timeout=0.05).expand(QUERY)

    assert concept is None


async def test_expand_failure_logs_without_the_query(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.WARNING)
    query = "Müller inheritance"

    await expander(Recorder(httpx2.Response(500, json={"type": "error"}))).expand(query)

    [record] = caplog.records
    assert "Müller" not in record.getMessage()


def test_from_settings_off_returns_none() -> None:
    settings = Settings(anthropic_api_key=SecretStr("test-key"), query_expansion=False)

    assert ClaudeQueryExpander.from_settings(settings) is None


def test_from_settings_on_returns_an_expander() -> None:
    settings = Settings(anthropic_api_key=SecretStr("test-key"), query_expansion=True)

    assert ClaudeQueryExpander.from_settings(settings) is not None


def test_settings_with_expansion_on_and_no_key_are_rejected() -> None:
    with pytest.raises(ValidationError, match="QUERY_EXPANSION"):
        Settings(anthropic_api_key=None, query_expansion=True)
