import asyncio
from datetime import datetime, timezone

import pytest

from app.models import Status
from app.pipeline import passes_keyword_filter, run_dump
from app.sources.base import FetchResult, RawPosting, SourceAdapter
from app.storage import Storage

KEYWORDS = ["product manager", "продакт"]

POSTS = [
    RawPosting(
        source="fake",
        external_id="chan:1",
        url="https://t.me/chan/1",
        text="Senior Product Manager\nКомпания: Пример\nЛокация: Москва\nот 250 000 ₽",
        posted_at=datetime(2026, 12, 18, 10, 0, tzinfo=timezone.utc),
    ),
    RawPosting(
        source="fake",
        external_id="chan:2",
        url="https://t.me/chan/2",
        text="Ищем продакта в финтех\nКомпания: Другой Пример\nRemote\n$100k/year",
        posted_at=datetime(2026, 12, 18, 12, 0, tzinfo=timezone.utc),
    ),
    RawPosting(
        source="fake",
        external_id="chan:3",
        url="https://t.me/chan/3",
        text="Вакансия бухгалтера, офис, оклад 90 000 руб",
        posted_at=datetime(2026, 12, 18, 13, 0, tzinfo=timezone.utc),
    ),
]


class FakeAdapter(SourceAdapter):
    name = "fake"

    def __init__(self, posts, error_messages=None):
        self.posts = posts
        self.error_messages = error_messages or []

    async def fetch(self, since):
        return FetchResult(list(self.posts), list(self.error_messages))


class BrokenAdapter(SourceAdapter):
    name = "broken"

    async def fetch(self, since):
        raise RuntimeError("source exploded")


@pytest.fixture
def storage(tmp_path):
    return Storage(tmp_path)


def test_keyword_filter():
    assert passes_keyword_filter(POSTS[0], KEYWORDS)
    assert passes_keyword_filter(POSTS[1], KEYWORDS)
    assert not passes_keyword_filter(POSTS[2], KEYWORDS)
    assert passes_keyword_filter(POSTS[2], [])


def test_dump_merges_filtered_posts(storage):
    summary = asyncio.run(run_dump("manual", [FakeAdapter(POSTS)], storage, KEYWORDS))
    assert summary["fake"] == {
        "fetched": 3,
        "new": 2,
        "updated": 0,
        "filtered": 1,
        "errors": 0,
        "error_messages": [],
    }
    vacancies = asyncio.run(storage.read_vacancies())
    assert len(vacancies) == 2


def test_repeated_dump_is_idempotent(storage):
    adapter = FakeAdapter(POSTS)
    asyncio.run(run_dump("manual", [adapter], storage, KEYWORDS))
    summary = asyncio.run(run_dump("manual", [adapter], storage, KEYWORDS))
    assert summary["fake"]["new"] == 0
    assert summary["fake"]["updated"] == 2
    assert len(asyncio.run(storage.read_vacancies())) == 2


def test_update_keeps_first_seen_and_status(storage):
    adapter = FakeAdapter(POSTS[:1])
    asyncio.run(run_dump("manual", [adapter], storage, KEYWORDS))
    vacancies = asyncio.run(storage.read_vacancies())
    vacancy_id = next(iter(vacancies))
    first_seen = vacancies[vacancy_id].first_seen_at
    assert first_seen

    asyncio.run(storage.set_status(vacancy_id, Status.APPLIED.value, "откликнулся"))

    updated_post = RawPosting(
        source="fake",
        external_id="chan:1",
        url="https://t.me/chan/1",
        text="Senior Product Manager\nКомпания: Пример\nЛокация: Москва, гибрид\nот 300 000 ₽",
        posted_at=datetime(2026, 12, 19, 9, 0, tzinfo=timezone.utc),
    )
    asyncio.run(run_dump("manual", [FakeAdapter([updated_post])], storage, KEYWORDS))

    vacancies = asyncio.run(storage.read_vacancies())
    vac = vacancies[vacancy_id]
    assert vac.first_seen_at == first_seen
    assert vac.salary_min == 300000
    assert vac.location == "Москва, гибрид"

    statuses = asyncio.run(storage.read_statuses())
    assert statuses[vacancy_id].status == Status.APPLIED.value
    assert statuses[vacancy_id].note == "откликнулся"


def test_partial_fetch_errors_reach_summary_and_dump_log(storage):
    messages = ["chan1: FloodWait", "chan2: RPCError: boom"]
    adapter = FakeAdapter(POSTS, error_messages=messages)
    summary = asyncio.run(run_dump("manual", [adapter], storage, KEYWORDS))
    assert summary["fake"]["errors"] == 2
    assert summary["fake"]["error_messages"] == messages
    assert summary["fake"]["new"] == 2

    log = storage.dump_log_path.read_text(encoding="utf-8").strip().splitlines()
    assert log[-1].endswith('"2"')


def test_broken_adapter_does_not_break_others(storage):
    summary = asyncio.run(run_dump("manual", [BrokenAdapter(), FakeAdapter(POSTS)], storage, KEYWORDS))
    assert summary["broken"]["errors"] == 1
    assert summary["broken"]["error_messages"] == ["broken: RuntimeError: source exploded"]
    assert summary["fake"]["new"] == 2
    assert summary["fake"]["error_messages"] == []

    log_lines = storage.dump_log_path.read_text(encoding="utf-8").strip().splitlines()
    assert len(log_lines) == 3
