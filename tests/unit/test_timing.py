import asyncio

import pytest

from client_document_search.timing import stage, timed_stages


def test_stage_outside_timed_stages_only_runs_its_block() -> None:
    ran: list[str] = []

    with stage("words"):
        ran.append("words")

    assert ran == ["words"]


def test_stage_inside_timed_stages_adds_up_its_milliseconds() -> None:
    with timed_stages() as timings:
        with stage("words"):
            pass
        with stage("words"):
            pass
        with stage("meaning"):
            pass

    assert sorted(timings) == ["meaning", "words"]
    assert all(ms >= 0 for ms in timings.values())


def test_stage_that_raises_is_still_timed() -> None:
    with timed_stages() as timings, pytest.raises(RuntimeError), stage("words"):
        raise RuntimeError

    assert list(timings) == ["words"]


async def test_concurrent_requests_keep_separate_timings() -> None:
    async def request(name: str) -> dict[str, float]:
        with timed_stages() as timings:
            with stage(name):
                await asyncio.sleep(0)  # Lets the other request run in between.
            return timings

    first, second = await asyncio.gather(request("first"), request("second"))

    assert list(first) == ["first"]
    assert list(second) == ["second"]
