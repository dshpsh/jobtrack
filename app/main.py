from __future__ import annotations

import asyncio
import logging
import uuid
from collections import Counter, defaultdict
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from app.config import PROJECT_ROOT, load_config
from app.models import (
    COLLAPSED_STATUSES,
    COLUMN_ORDER,
    DESCRIPTION_MAX_LEN,
    FIT_LABELS,
    FIT_RANK,
    STATUS_LABELS,
    Status,
    Vacancy,
    clean_fit,
)
from app.normalize import (
    extract_company,
    extract_position,
    normalize_period,
    parse_location,
    parse_salary,
    to_eur_month,
)
from app.pipeline import run_dump
from app.scheduler import catch_up_if_stale, setup_scheduler
from app.sources import SOURCES, build_enabled_adapters
from app.sources.base import make_content_hash, make_vacancy_id, normalize
from app.sources.manual import ManualAdapter, canonical_url
from app.storage import Storage, utcnow_iso

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

STATIC_DIR = PROJECT_ROOT / "static"


class DumpState:
    def __init__(self) -> None:
        self.running = False
        self.run_id: str | None = None
        self.last_run: str | None = None
        self.per_source: dict[str, dict[str, int | list[str]]] = {}


config = load_config()
storage = Storage(config.data_dir)
dump_state = DumpState()

_background_tasks: set[asyncio.Task] = set()


def _log_background_task_result(task: asyncio.Task) -> None:
    _background_tasks.discard(task)
    if task.cancelled():
        return
    exc = task.exception()
    if exc is not None:
        logger.error("Background task %s failed", task.get_name(), exc_info=exc)


def spawn_background_task(coro, name: str) -> asyncio.Task:
    task = asyncio.create_task(coro, name=name)
    _background_tasks.add(task)
    task.add_done_callback(_log_background_task_result)
    return task


async def execute_dump(trigger: str, run_id: str | None = None) -> None:
    if dump_state.running:
        logger.info("Dump already running, skipping trigger=%s", trigger)
        return
    dump_state.running = True
    dump_state.run_id = run_id or uuid.uuid4().hex[:12]
    try:
        adapters = build_enabled_adapters(config)
        summary = await run_dump(
            trigger,
            adapters,
            storage,
            keywords=config.telegram.keywords,
            lookback_days=config.telegram.lookback_days,
        )
        dump_state.per_source = summary
        dump_state.last_run = utcnow_iso()
    finally:
        dump_state.running = False


@asynccontextmanager
async def lifespan(app: FastAPI):
    scheduler = setup_scheduler(config.cron, execute_dump)
    catch_up_task = spawn_background_task(catch_up_if_stale(storage, execute_dump), "catchup")
    yield
    catch_up_task.cancel()
    scheduler.shutdown(wait=False)


app = FastAPI(title="jobtrack", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


@app.get("/")
async def index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


def _salary_eur(vac: Vacancy) -> tuple[int | None, int | None]:
    rates = config.rates_to_eur
    return (
        to_eur_month(vac.salary_min, vac.salary_currency, vac.salary_period, rates),
        to_eur_month(vac.salary_max, vac.salary_currency, vac.salary_period, rates),
    )


def _card(vac: Vacancy, status: str, note: str, duplicate: bool) -> dict:
    salary_eur_min, salary_eur_max = _salary_eur(vac)
    return {
        "vacancy_id": vac.vacancy_id,
        "source": vac.source,
        "url": vac.url,
        "position": vac.position,
        "company": vac.company,
        "location": vac.location,
        "salary_raw": vac.salary_raw,
        "salary_min": vac.salary_min,
        "salary_max": vac.salary_max,
        "salary_currency": vac.salary_currency,
        "salary_period": vac.salary_period,
        "salary_eur_min": salary_eur_min,
        "salary_eur_max": salary_eur_max,
        "posted_at": vac.posted_at,
        "first_seen_at": vac.first_seen_at,
        "fit": vac.fit,
        "status": status,
        "note": note,
        "possible_duplicate": duplicate,
    }


def _is_remote(location: str) -> bool:
    low = location.lower()
    return any(m in low for m in ("remote", "удал"))


def _parse_salary_filter(value: str) -> int | None:
    try:
        parsed = int(value.strip())
    except ValueError:
        return None
    return parsed if parsed >= 0 else None


@app.get("/api/board")
async def get_board(
    location: str = "",
    salary_min: str = "",
    q: str = "",
    source: str = "",
    fit: str = "",
    remote: bool = False,
    show_closed: bool = True,
) -> dict:
    min_salary = _parse_salary_filter(salary_min)
    fit_filter = clean_fit(fit)
    vacancies = await storage.read_vacancies()
    statuses = await storage.read_statuses()
    hash_counts = Counter(v.content_hash for v in vacancies.values() if v.content_hash)

    columns: dict[str, list[dict]] = {s.value: [] for s in COLUMN_ORDER}
    for vac in vacancies.values():
        entry = statuses.get(vac.vacancy_id)
        status = entry.status if entry else Status.NEW.value
        note = entry.note if entry else ""
        if status not in columns:
            status = Status.NEW.value

        if not show_closed and status in (Status.CLOSED.value, Status.NOT_INTERESTED.value):
            continue
        if q and q.lower() not in f"{vac.position} {vac.company}".lower():
            continue
        if location and location.lower() not in vac.location.lower():
            continue
        if remote and not _is_remote(vac.location):
            continue
        if source and vac.source != source:
            continue
        if fit_filter and vac.fit != fit_filter:
            continue
        if min_salary is not None:
            eur_min, eur_max = _salary_eur(vac)
            best = eur_max if eur_max is not None else eur_min
            if best is None or best < min_salary:
                continue

        duplicate = hash_counts.get(vac.content_hash, 0) > 1
        columns[status].append(_card(vac, status, note, duplicate))

    for cards in columns.values():
        cards.sort(
            key=lambda c: (FIT_RANK.get(c["fit"], 0), _parse_ts(c["posted_at"]) or _MIN_TS),
            reverse=True,
        )

    return {
        "columns": [
            {
                "status": s.value,
                "label": STATUS_LABELS[s],
                "collapsed": s in COLLAPSED_STATUSES,
                "cards": columns[s.value],
            }
            for s in COLUMN_ORDER
        ]
    }


@app.get("/api/vacancies/{vacancy_id}")
async def get_vacancy(vacancy_id: str) -> dict:
    vacancies = await storage.read_vacancies()
    vac = vacancies.get(vacancy_id)
    if vac is None:
        raise HTTPException(status_code=404, detail="vacancy not found")
    statuses = await storage.read_statuses()
    entry = statuses.get(vacancy_id)
    card = _card(
        vac,
        entry.status if entry else Status.NEW.value,
        entry.note if entry else "",
        duplicate=False,
    )
    card["description"] = vac.description
    card["external_id"] = vac.external_id
    card["last_seen_at"] = vac.last_seen_at
    return card


class StatusPatch(BaseModel):
    status: str
    note: str | None = None


@app.patch("/api/vacancies/{vacancy_id}/status")
async def patch_status(vacancy_id: str, body: StatusPatch) -> dict:
    if body.status not in {s.value for s in Status}:
        raise HTTPException(status_code=400, detail=f"unknown status: {body.status}")
    vacancies = await storage.read_vacancies()
    if vacancy_id not in vacancies:
        raise HTTPException(status_code=404, detail="vacancy not found")
    entry = await storage.set_status(vacancy_id, body.status, body.note)
    return {"vacancy_id": entry.vacancy_id, "status": entry.status, "note": entry.note}


@app.post("/api/dump")
async def trigger_dump() -> dict:
    if dump_state.running:
        return {"running": True, "run_id": dump_state.run_id}
    run_id = uuid.uuid4().hex[:12]
    spawn_background_task(execute_dump("manual", run_id), f"dump-{run_id}")
    return {"running": True, "run_id": run_id}


@app.get("/api/dump/status")
async def dump_status() -> dict:
    return {
        "running": dump_state.running,
        "last_run": dump_state.last_run,
        "per_source": dump_state.per_source,
    }


class ManualVacancy(BaseModel):
    url: str
    text: str
    fit: str = ""


@app.post("/api/vacancies/manual")
async def add_manual_vacancy(body: ManualVacancy) -> dict:
    if not body.url.strip() or not body.text.strip():
        raise HTTPException(status_code=400, detail="url and text are required")
    raw = ManualAdapter.build_raw(body.url, body.text)
    vacancy = normalize(raw)
    vacancy.fit = clean_fit(body.fit)
    new, updated = await storage.merge_vacancies([vacancy])
    return {"vacancy_id": vacancy.vacancy_id, "created": new > 0, "updated": updated > 0}


class ImportItem(BaseModel):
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
    fit: str = ""


class ImportRequest(BaseModel):
    source: str = "scout"
    items: list[ImportItem] = []


def _vacancy_from_import(item: ImportItem, source: str, now: str) -> Vacancy:
    canon = canonical_url(item.url)
    description = item.description.strip()

    position = item.position.strip()
    company = item.company.strip()
    location = item.location.strip()
    if description:
        position = position or extract_position(description)
        company = company or extract_company(description)
        location = location or parse_location(description)

    salary_min = item.salary_min
    salary_max = item.salary_max
    currency = item.salary_currency.strip().upper()
    period = item.salary_period.strip()
    if salary_min is None and salary_max is None and not currency and not period:
        salary_text = item.salary_raw or description
        if salary_text:
            salary_min, salary_max, currency, period = parse_salary(salary_text)
    period = normalize_period(period) or ""

    return Vacancy(
        vacancy_id=make_vacancy_id(source, canon),
        source=source,
        external_id=canon,
        url=canon,
        position=position[:120],
        company=company[:120],
        location=location,
        salary_raw=item.salary_raw.strip()[:300],
        salary_min=salary_min,
        salary_max=salary_max,
        salary_currency=currency,
        salary_period=period,
        description=description[:DESCRIPTION_MAX_LEN],
        posted_at=item.posted_at.strip() or now,
        content_hash=make_content_hash(company, position),
        fit=clean_fit(item.fit),
    )


@app.post("/api/vacancies/import")
async def import_vacancies(body: ImportRequest) -> dict:
    source = body.source.strip() or "scout"
    now = utcnow_iso()
    incoming: list[Vacancy] = []
    skipped = 0
    for item in body.items:
        if not item.url.strip():
            skipped += 1
            continue
        try:
            incoming.append(_vacancy_from_import(item, source, now))
        except Exception:
            logger.exception("Failed to normalize imported item url=%s", item.url)
            skipped += 1
    created = updated = 0
    if incoming:
        created, updated = await storage.merge_vacancies(incoming)
    return {"created": created, "updated": updated, "skipped": skipped}


_PIPELINE_RANK: dict[str, int] = {
    Status.NEW.value: 0,
    Status.INTERESTED.value: 1,
    Status.APPLIED.value: 2,
    Status.INTERVIEW.value: 3,
    Status.OFFER.value: 4,
}

_FUNNEL_STAGES: list[Status] = [Status.APPLIED, Status.INTERVIEW, Status.OFFER]


def _parse_ts(value: str) -> datetime | None:
    try:
        parsed = datetime.fromisoformat(value)
    except (TypeError, ValueError):
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


_MIN_TS = datetime.min.replace(tzinfo=timezone.utc)


@app.get("/api/metrics")
async def get_metrics() -> dict:
    vacancies = await storage.read_vacancies()
    statuses = await storage.read_statuses()
    history = await storage.read_status_history()
    now = datetime.now(timezone.utc)

    known_statuses = {s.value for s in Status}
    current_status: dict[str, str] = {}
    for vacancy_id in vacancies:
        entry = statuses.get(vacancy_id)
        status = entry.status if entry else Status.NEW.value
        if status not in known_statuses:
            status = Status.NEW.value
        current_status[vacancy_id] = status

    status_counts = {s.value: 0 for s in COLUMN_ORDER}
    for status in current_status.values():
        status_counts[status] += 1

    week_ago = now - timedelta(days=7)
    new_last_7d = 0
    for vac in vacancies.values():
        first_seen = _parse_ts(vac.first_seen_at)
        if first_seen is not None and first_seen >= week_ago:
            new_last_7d += 1

    history_by_vacancy: dict[str, list[dict]] = defaultdict(list)
    for row in history:
        history_by_vacancy[row["vacancy_id"]].append(row)

    max_rank: dict[str, int] = {}
    for vacancy_id in vacancies:
        rank = _PIPELINE_RANK.get(current_status[vacancy_id], 0)
        for row in history_by_vacancy.get(vacancy_id, []):
            rank = max(rank, _PIPELINE_RANK.get(row["to_status"], 0))
        max_rank[vacancy_id] = rank

    funnel = []
    prev_reached = len(vacancies)
    for stage in _FUNNEL_STAGES:
        stage_rank = _PIPELINE_RANK[stage.value]
        reached = sum(1 for rank in max_rank.values() if rank >= stage_rank)
        conversion = round(reached / prev_reached * 100, 1) if prev_reached else 0.0
        funnel.append(
            {
                "status": stage.value,
                "label": STATUS_LABELS[stage],
                "reached": reached,
                "conversion": conversion,
            }
        )
        prev_reached = reached

    days_by_status: dict[str, list[float]] = defaultdict(list)
    for vacancy_id, vac in vacancies.items():
        status = current_status[vacancy_id]
        entered_at = next(
            (
                entered
                for row in reversed(history_by_vacancy.get(vacancy_id, []))
                if row["to_status"] == status and (entered := _parse_ts(row["at"])) is not None
            ),
            None,
        )
        if entered_at is None:
            entered_at = _parse_ts(vac.first_seen_at)
        if entered_at is None:
            continue
        days_by_status[status].append(max((now - entered_at).total_seconds() / 86400, 0.0))

    avg_days_in_status = {
        status: round(sum(values) / len(values), 1) for status, values in days_by_status.items()
    }

    return {
        "status_counts": status_counts,
        "new_last_7d": new_last_7d,
        "funnel": funnel,
        "avg_days_in_status": avg_days_in_status,
    }


@app.get("/api/meta")
async def get_meta() -> dict:
    vacancies = await storage.read_vacancies()
    locations = sorted({v.location for v in vacancies.values() if v.location})
    currencies = sorted({v.salary_currency for v in vacancies.values() if v.salary_currency})
    return {
        "statuses": [
            {"key": s.value, "label": STATUS_LABELS[s], "order": i, "collapsed": s in COLLAPSED_STATUSES}
            for i, s in enumerate(COLUMN_ORDER)
        ],
        "sources": list(SOURCES),
        "locations": locations,
        "currencies": currencies,
        "fits": [
            {"key": key, "label": label, "rank": FIT_RANK[key]}
            for key, label in FIT_LABELS.items()
        ],
    }
