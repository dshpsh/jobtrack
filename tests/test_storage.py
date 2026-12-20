import asyncio
import csv

import pytest

from app.models import VACANCY_COLUMNS, Status, Vacancy
from app.storage import Storage


def make_vacancy(vacancy_id: str = "abc123", **overrides) -> Vacancy:
    defaults = dict(
        vacancy_id=vacancy_id,
        source="manual",
        external_id=f"https://example.com/jobs/{vacancy_id}",
        url=f"https://example.com/jobs/{vacancy_id}",
        position="Product Manager",
        company="Example Co",
        location="Remote",
        salary_raw="от 200 000 руб",
        salary_min=200000,
        salary_max=None,
        salary_currency="RUB",
        salary_period="month",
        description="Многострочное\nописание, с запятыми и \"кавычками\"",
        posted_at="2026-12-01T10:00:00+00:00",
        content_hash="deadbeef00000000",
    )
    defaults.update(overrides)
    return Vacancy(**defaults)


@pytest.fixture
def storage(tmp_path):
    return Storage(tmp_path)


def test_write_and_read_roundtrip(storage):
    vac = make_vacancy()
    asyncio.run(storage.write_vacancies({vac.vacancy_id: vac}))
    loaded = asyncio.run(storage.read_vacancies())
    assert loaded == {vac.vacancy_id: vac}


def test_write_leaves_no_temp_files(storage, tmp_path):
    vac = make_vacancy()
    asyncio.run(storage.write_vacancies({vac.vacancy_id: vac}))
    leftovers = [p for p in tmp_path.iterdir() if p.suffix == ".tmp"]
    assert leftovers == []
    assert storage.vacancies_path.exists()


def test_multiline_description_survives_csv(storage):
    vac = make_vacancy(description="строка 1\nстрока 2\n\"цитата\", и ещё")
    asyncio.run(storage.write_vacancies({vac.vacancy_id: vac}))
    loaded = asyncio.run(storage.read_vacancies())
    assert loaded[vac.vacancy_id].description == vac.description


def test_status_upsert(storage):
    asyncio.run(storage.set_status("v1", Status.INTERESTED.value, "выглядит ок"))
    asyncio.run(storage.set_status("v1", Status.APPLIED.value))
    statuses = asyncio.run(storage.read_statuses())
    assert len(statuses) == 1
    entry = statuses["v1"]
    assert entry.status == Status.APPLIED.value
    assert entry.note == "выглядит ок"


def test_status_change_appends_history(storage):
    asyncio.run(storage.set_status("v1", Status.INTERESTED.value))
    asyncio.run(storage.set_status("v1", Status.APPLIED.value))
    asyncio.run(storage.set_status("v1", Status.APPLIED.value, "заметка без смены статуса"))
    history = storage.history_path.read_text(encoding="utf-8").strip().splitlines()
    assert len(history) == 3
    assert '"new","interested"' in history[1]
    assert '"interested","applied"' in history[2]


def test_broken_csv_rows_do_not_break_reading(storage):
    good = make_vacancy("good1")
    asyncio.run(storage.write_vacancies({good.vacancy_id: good}))
    with storage.vacancies_path.open("a", encoding="utf-8", newline="") as f:
        f.write('"short1","manual","ext","https://example.com/x","PM","Co"\n')
        f.write('""\n')
        f.write(
            '"junk1","manual","ext2","https://example.com/y","PM","Co","Loc","raw",'
            '"abc","xyz","USD","month","desc","","","",""\n'
        )

    loaded = asyncio.run(storage.read_vacancies())

    assert loaded[good.vacancy_id] == good
    assert loaded["short1"].location == ""
    assert loaded["junk1"].salary_min is None
    assert loaded["junk1"].salary_max is None
    assert "" not in loaded


def test_lowercase_currency_in_csv_is_normalized(storage):
    vac = make_vacancy()
    asyncio.run(storage.write_vacancies({vac.vacancy_id: vac}))
    content = storage.vacancies_path.read_text(encoding="utf-8").replace('"RUB"', '"rub"')
    storage.vacancies_path.write_text(content, encoding="utf-8")
    loaded = asyncio.run(storage.read_vacancies())
    assert loaded[vac.vacancy_id].salary_currency == "RUB"


def test_fit_roundtrip(storage):
    vac = make_vacancy(fit="strong")
    asyncio.run(storage.write_vacancies({vac.vacancy_id: vac}))
    loaded = asyncio.run(storage.read_vacancies())
    assert loaded[vac.vacancy_id].fit == "strong"


def test_csv_without_fit_column_reads_empty_fit(storage):
    old_columns = [c for c in VACANCY_COLUMNS if c != "fit"]
    with storage.vacancies_path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=old_columns, quoting=csv.QUOTE_ALL)
        writer.writeheader()
        row = {c: "" for c in old_columns}
        row.update(vacancy_id="old1", source="manual", external_id="https://example.com/jobs/old1")
        writer.writerow(row)
    loaded = asyncio.run(storage.read_vacancies())
    assert loaded["old1"].fit == ""


def test_invalid_fit_in_csv_becomes_empty(storage):
    vac = make_vacancy(fit="maybe")
    asyncio.run(storage.write_vacancies({vac.vacancy_id: vac}))
    content = storage.vacancies_path.read_text(encoding="utf-8").replace('"maybe"', '"great"')
    storage.vacancies_path.write_text(content, encoding="utf-8")
    loaded = asyncio.run(storage.read_vacancies())
    assert loaded[vac.vacancy_id].fit == ""


def test_read_status_history_skips_broken_rows(storage):
    asyncio.run(storage.set_status("v1", Status.INTERESTED.value))
    asyncio.run(storage.set_status("v1", Status.APPLIED.value))
    with storage.history_path.open("a", encoding="utf-8", newline="") as f:
        f.write('""\n')
    history = asyncio.run(storage.read_status_history())
    assert [(h["from_status"], h["to_status"]) for h in history] == [
        ("new", "interested"),
        ("interested", "applied"),
    ]
    assert all(h["vacancy_id"] == "v1" and h["at"] for h in history)


def test_read_status_history_empty_file(storage):
    assert asyncio.run(storage.read_status_history()) == []


def test_broken_status_rows_are_skipped(storage):
    asyncio.run(storage.set_status("v1", Status.APPLIED.value))
    with storage.statuses_path.open("a", encoding="utf-8", newline="") as f:
        f.write('""\n')
    statuses = asyncio.run(storage.read_statuses())
    assert set(statuses) == {"v1"}


def test_last_successful_dump_skips_failed_runs(storage):
    asyncio.run(storage.append_dump_log("schedule", "telegram", fetched=10, new=3, updated=1, errors=0))
    ok_at = asyncio.run(storage.last_successful_dump_run_at())
    assert ok_at is not None

    asyncio.run(storage.append_dump_log("schedule", "telegram", fetched=0, new=0, updated=0, errors=1))
    assert asyncio.run(storage.last_successful_dump_run_at()) == ok_at

    asyncio.run(storage.append_dump_log("schedule", "telegram", fetched=5, new=0, updated=5, errors=1))
    assert asyncio.run(storage.last_successful_dump_run_at()) >= ok_at


def test_vacancy_dump_never_touches_statuses(storage):
    vac = make_vacancy()
    asyncio.run(storage.merge_vacancies([vac]))
    asyncio.run(storage.set_status(vac.vacancy_id, Status.INTERVIEW.value, "в четверг"))
    statuses_before = storage.statuses_path.read_bytes()

    updated_vac = make_vacancy(description="обновлённое описание", salary_min=250000)
    asyncio.run(storage.merge_vacancies([updated_vac]))
    asyncio.run(storage.write_vacancies(asyncio.run(storage.read_vacancies())))

    assert storage.statuses_path.read_bytes() == statuses_before
    statuses = asyncio.run(storage.read_statuses())
    assert statuses[vac.vacancy_id].status == Status.INTERVIEW.value
    assert statuses[vac.vacancy_id].note == "в четверг"
