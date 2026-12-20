from __future__ import annotations

import hashlib
import re
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime

from app.models import DESCRIPTION_MAX_LEN, Vacancy
from app.normalize import (
    extract_company,
    extract_position,
    extract_salary_raw,
    parse_location,
    parse_salary,
)


@dataclass
class RawPosting:
    source: str
    external_id: str
    url: str
    text: str
    posted_at: datetime | None = None


@dataclass
class FetchResult:
    postings: list[RawPosting] = field(default_factory=list)
    error_messages: list[str] = field(default_factory=list)

    @property
    def errors(self) -> int:
        return len(self.error_messages)


class SourceAdapter(ABC):
    name: str = ""

    @abstractmethod
    async def fetch(self, since: datetime) -> FetchResult: ...


def make_vacancy_id(source: str, external_id: str) -> str:
    return hashlib.sha1(f"{source}:{external_id}".encode("utf-8")).hexdigest()[:16]


def make_content_hash(company: str, position: str) -> str:
    normalized = re.sub(r"\s+", " ", f"{company} {position}".lower()).strip()
    return hashlib.sha1(normalized.encode("utf-8")).hexdigest()[:16]


def normalize(raw: RawPosting) -> Vacancy:
    position = extract_position(raw.text)
    company = extract_company(raw.text)
    salary_min, salary_max, currency, period = parse_salary(raw.text)
    return Vacancy(
        vacancy_id=make_vacancy_id(raw.source, raw.external_id),
        source=raw.source,
        external_id=raw.external_id,
        url=raw.url,
        position=position,
        company=company,
        location=parse_location(raw.text),
        salary_raw=extract_salary_raw(raw.text)[:300],
        salary_min=salary_min,
        salary_max=salary_max,
        salary_currency=currency,
        salary_period=period,
        description=raw.text[:DESCRIPTION_MAX_LEN],
        posted_at=raw.posted_at.isoformat(timespec="seconds") if raw.posted_at else "",
        content_hash=make_content_hash(company, position),
    )
