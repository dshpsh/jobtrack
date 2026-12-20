from __future__ import annotations

import logging
import re
from datetime import datetime, timedelta, timezone

from app.normalize import extract_position, is_vacancy_post, strip_markup
from app.sources.base import RawPosting, SourceAdapter, normalize
from app.storage import Storage

logger = logging.getLogger(__name__)


HEAD_LINES = 8


def _keyword_re(keyword: str) -> re.Pattern[str]:
    # Latin keywords match whole words ("PM" is not "development"), plural allowed.
    # Cyrillic ones match word starts, so "продакт" also finds "продактов".
    ending = r"s?(?!\w)" if keyword.isascii() else ""
    return re.compile(rf"(?<!\w){re.escape(keyword)}{ending}", re.IGNORECASE)


def passes_keyword_filter(raw: RawPosting, keywords: list[str]) -> bool:
    """Look only at the position and the top of the post: footers advertise other roles."""
    if not keywords:
        return True
    lines = [line for line in strip_markup(raw.text).splitlines() if line.strip()]
    head = "\n".join([extract_position(raw.text), *lines[:HEAD_LINES]])
    return any(_keyword_re(kw).search(head) for kw in keywords)


async def run_dump(
    trigger: str,
    adapters: list[SourceAdapter],
    storage: Storage,
    keywords: list[str],
    lookback_days: int = 2,
) -> dict[str, dict[str, int | list[str]]]:
    since = datetime.now(timezone.utc) - timedelta(days=lookback_days)
    summary: dict[str, dict[str, int | list[str]]] = {}
    for adapter in adapters:
        fetched = new = updated = filtered = 0
        error_messages: list[str] = []
        try:
            result = await adapter.fetch(since=since)
            fetched = len(result.postings)
            error_messages = list(result.error_messages)
            vacancies = [
                normalize(r)
                for r in result.postings
                if is_vacancy_post(r.text) and passes_keyword_filter(r, keywords)
            ]
            filtered = fetched - len(vacancies)
            new, updated = await storage.merge_vacancies(vacancies)
        except Exception as exc:
            logger.exception("Source %s failed during dump", adapter.name)
            error_messages.append(f"{adapter.name}: {type(exc).__name__}: {exc}"[:200])
        errors = len(error_messages)
        logger.info("Source %s: filtered out %d of %d fetched posts", adapter.name, filtered, fetched)
        await storage.append_dump_log(trigger, adapter.name, fetched, new, updated, errors)
        summary[adapter.name] = {
            "fetched": fetched,
            "new": new,
            "updated": updated,
            "filtered": filtered,
            "errors": errors,
            "error_messages": error_messages,
        }
    return summary
