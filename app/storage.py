from __future__ import annotations

import asyncio
import csv
import logging
import os
import tempfile
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path

from app.models import (
    DUMP_LOG_COLUMNS,
    HISTORY_COLUMNS,
    STATUS_COLUMNS,
    VACANCY_COLUMNS,
    Status,
    StatusEntry,
    Vacancy,
    clean_fit,
)


logger = logging.getLogger(__name__)


def utcnow_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _atomic_write_csv(path: Path, columns: list[str], rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_path = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=columns, quoting=csv.QUOTE_ALL)
            writer.writeheader()
            writer.writerows(rows)
        os.replace(tmp_path, path)
    except BaseException:
        if os.path.exists(tmp_path):
            os.unlink(tmp_path)
        raise


def _read_csv(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with path.open("r", encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def _append_csv(path: Path, columns: list[str], row: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    write_header = not path.exists()
    with path.open("a", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=columns, quoting=csv.QUOTE_ALL)
        if write_header:
            writer.writeheader()
        writer.writerow(row)


def _parse_optional_int(value: str | None) -> int | None:
    value = (value or "").strip()
    if not value:
        return None
    try:
        return int(value)
    except ValueError:
        return None


def _vacancy_from_row(row: dict) -> Vacancy:
    data: dict = {k: (row.get(k) or "") for k in VACANCY_COLUMNS}
    for key in ("salary_min", "salary_max"):
        data[key] = _parse_optional_int(row.get(key))
    data["salary_currency"] = data["salary_currency"].upper()
    data["fit"] = clean_fit(data["fit"])
    return Vacancy(**data)


def _vacancy_to_row(vac: Vacancy) -> dict:
    row = asdict(vac)
    for key in ("salary_min", "salary_max"):
        row[key] = "" if row[key] is None else str(row[key])
    return row


class Storage:
    def __init__(self, data_dir: Path):
        self.data_dir = Path(data_dir)
        self.vacancies_path = self.data_dir / "vacancies.csv"
        self.statuses_path = self.data_dir / "statuses.csv"
        self.history_path = self.data_dir / "status_history.csv"
        self.dump_log_path = self.data_dir / "dump_log.csv"
        self._lock = asyncio.Lock()

    async def read_vacancies(self) -> dict[str, Vacancy]:
        async with self._lock:
            return self._read_vacancies_unlocked()

    def _read_vacancies_unlocked(self) -> dict[str, Vacancy]:
        vacancies: dict[str, Vacancy] = {}
        for row_no, row in enumerate(_read_csv(self.vacancies_path), start=2):
            try:
                vac = _vacancy_from_row(row)
                if not vac.vacancy_id:
                    raise ValueError("empty vacancy_id")
            except Exception:
                logger.warning("Skipping broken row %d in %s", row_no, self.vacancies_path)
                continue
            vacancies[vac.vacancy_id] = vac
        return vacancies

    async def write_vacancies(self, vacancies: dict[str, Vacancy]) -> None:
        async with self._lock:
            _atomic_write_csv(
                self.vacancies_path,
                VACANCY_COLUMNS,
                [_vacancy_to_row(v) for v in vacancies.values()],
            )

    async def merge_vacancies(self, incoming: list[Vacancy]) -> tuple[int, int]:
        async with self._lock:
            existing = self._read_vacancies_unlocked()
            now = utcnow_iso()
            new_count = 0
            updated_count = 0
            for vac in incoming:
                current = existing.get(vac.vacancy_id)
                if current is None:
                    vac.first_seen_at = vac.first_seen_at or now
                    vac.last_seen_at = now
                    existing[vac.vacancy_id] = vac
                    new_count += 1
                else:
                    for field_name in Vacancy.CONTENT_FIELDS:
                        setattr(current, field_name, getattr(vac, field_name))
                    current.fit = vac.fit or current.fit
                    current.last_seen_at = now
                    updated_count += 1
            _atomic_write_csv(
                self.vacancies_path,
                VACANCY_COLUMNS,
                [_vacancy_to_row(v) for v in existing.values()],
            )
            return new_count, updated_count

    async def read_statuses(self) -> dict[str, StatusEntry]:
        async with self._lock:
            return self._read_statuses_unlocked()

    def _read_statuses_unlocked(self) -> dict[str, StatusEntry]:
        statuses: dict[str, StatusEntry] = {}
        for row_no, row in enumerate(_read_csv(self.statuses_path), start=2):
            try:
                entry = StatusEntry(**{k: (row.get(k) or "") for k in STATUS_COLUMNS})
                if not entry.vacancy_id:
                    raise ValueError("empty vacancy_id")
            except Exception:
                logger.warning("Skipping broken row %d in %s", row_no, self.statuses_path)
                continue
            statuses[entry.vacancy_id] = entry
        return statuses

    async def set_status(self, vacancy_id: str, status: str, note: str | None = None) -> StatusEntry:
        async with self._lock:
            statuses = self._read_statuses_unlocked()
            previous = statuses.get(vacancy_id)
            from_status = previous.status if previous else Status.NEW.value
            entry = StatusEntry(
                vacancy_id=vacancy_id,
                status=status,
                note=note if note is not None else (previous.note if previous else ""),
                updated_at=utcnow_iso(),
            )
            statuses[vacancy_id] = entry
            _atomic_write_csv(
                self.statuses_path,
                STATUS_COLUMNS,
                [asdict(e) for e in statuses.values()],
            )
            if from_status != status:
                _append_csv(
                    self.history_path,
                    HISTORY_COLUMNS,
                    {
                        "vacancy_id": vacancy_id,
                        "from_status": from_status,
                        "to_status": status,
                        "at": entry.updated_at,
                    },
                )
            return entry

    async def read_status_history(self) -> list[dict]:
        async with self._lock:
            rows = _read_csv(self.history_path)
        history: list[dict] = []
        for row_no, row in enumerate(rows, start=2):
            entry = {k: (row.get(k) or "") for k in HISTORY_COLUMNS}
            if not entry["vacancy_id"] or not entry["to_status"]:
                logger.warning("Skipping broken row %d in %s", row_no, self.history_path)
                continue
            history.append(entry)
        return history

    async def append_dump_log(
        self, trigger: str, source: str, fetched: int, new: int, updated: int, errors: int
    ) -> None:
        async with self._lock:
            _append_csv(
                self.dump_log_path,
                DUMP_LOG_COLUMNS,
                {
                    "run_at": utcnow_iso(),
                    "trigger": trigger,
                    "source": source,
                    "fetched": fetched,
                    "new": new,
                    "updated": updated,
                    "errors": errors,
                },
            )

    async def last_successful_dump_run_at(self) -> datetime | None:
        async with self._lock:
            rows = _read_csv(self.dump_log_path)
        for row in reversed(rows):
            errors = _parse_optional_int(row.get("errors"))
            fetched = _parse_optional_int(row.get("fetched")) or 0
            if errors != 0 and fetched == 0:
                continue
            try:
                return datetime.fromisoformat(row["run_at"])
            except (KeyError, ValueError):
                continue
        return None
