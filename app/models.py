from __future__ import annotations

from dataclasses import dataclass, field, fields
from enum import StrEnum


class Status(StrEnum):
    NEW = "new"
    INTERESTED = "interested"
    APPLIED = "applied"
    INTERVIEW = "interview"
    OFFER = "offer"
    CLOSED = "closed"
    NOT_INTERESTED = "not_interested"


STATUS_LABELS: dict[Status, str] = {
    Status.NEW: "Входящие",
    Status.INTERESTED: "Подходит",
    Status.APPLIED: "Отклик отправлен",
    Status.INTERVIEW: "Собеседование",
    Status.OFFER: "Оффер",
    Status.CLOSED: "Закрыта",
    Status.NOT_INTERESTED: "Не подходит",
}

COLUMN_ORDER: list[Status] = [
    Status.NEW,
    Status.INTERESTED,
    Status.APPLIED,
    Status.INTERVIEW,
    Status.OFFER,
    Status.CLOSED,
    Status.NOT_INTERESTED,
]

COLLAPSED_STATUSES: frozenset[Status] = frozenset({Status.CLOSED, Status.NOT_INTERESTED})

FIT_LABELS: dict[str, str] = {
    "strong": "Сильное соответствие",
    "maybe": "Возможное соответствие",
}

FIT_RANK: dict[str, int] = {"strong": 2, "maybe": 1, "": 0}

FIT_VALUES: frozenset[str] = frozenset(FIT_RANK)

DESCRIPTION_MAX_LEN = 2000


def clean_fit(value: str) -> str:
    value = value.strip().lower()
    return value if value in FIT_LABELS else ""


@dataclass
class Vacancy:
    vacancy_id: str
    source: str
    external_id: str
    url: str = ""
    position: str = ""
    company: str = ""
    location: str = ""
    salary_raw: str = ""
    salary_min: int | None = None
    salary_max: int | None = None
    salary_currency: str = ""
    salary_period: str = ""
    description: str = ""
    posted_at: str = ""
    first_seen_at: str = ""
    last_seen_at: str = ""
    content_hash: str = ""
    fit: str = ""

    CONTENT_FIELDS = (
        "url",
        "position",
        "company",
        "location",
        "salary_raw",
        "salary_min",
        "salary_max",
        "salary_currency",
        "salary_period",
        "description",
        "posted_at",
        "content_hash",
    )


VACANCY_COLUMNS = [f.name for f in fields(Vacancy)]


@dataclass
class StatusEntry:
    vacancy_id: str
    status: str = Status.NEW
    note: str = ""
    updated_at: str = ""


STATUS_COLUMNS = [f.name for f in fields(StatusEntry)]

HISTORY_COLUMNS = ["vacancy_id", "from_status", "to_status", "at"]

DUMP_LOG_COLUMNS = ["run_at", "trigger", "source", "fetched", "new", "updated", "errors"]
