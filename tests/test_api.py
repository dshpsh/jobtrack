import asyncio

import pytest
from fastapi.testclient import TestClient

import app.main as main_module
from app.models import Status
from app.sources.base import SourceAdapter
from app.storage import Storage


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(main_module, "storage", Storage(tmp_path))
    return TestClient(main_module.app)


class ExplodingAdapter(SourceAdapter):
    name = "telegram"

    async def fetch(self, since):
        raise RuntimeError("source exploded")


def seed_manual(client, url="https://example.com/jobs/1"):
    payload = {"url": url, "text": "Senior PM\nКомпания: Пример\nЛокация: Москва\nот 250 000 ₽"}
    response = client.post("/api/vacancies/manual", json=payload)
    assert response.status_code == 200
    return response.json()["vacancy_id"]


def board_cards(client, **params):
    response = client.get("/api/board", params=params)
    assert response.status_code == 200
    return [card for column in response.json()["columns"] for card in column["cards"]]


def test_get_missing_vacancy_returns_404(client):
    assert client.get("/api/vacancies/deadbeef").status_code == 404


def test_patch_invalid_status_returns_400(client):
    vacancy_id = seed_manual(client)
    response = client.patch(f"/api/vacancies/{vacancy_id}/status", json={"status": "bogus"})
    assert response.status_code == 400


def test_patch_status_of_missing_vacancy_returns_404(client):
    response = client.patch("/api/vacancies/deadbeef/status", json={"status": Status.APPLIED.value})
    assert response.status_code == 404


def test_board_filters_tolerate_empty_values(client):
    seed_manual(client)
    cards = board_cards(client, q="", location="", source="", salary_min="")
    assert len(cards) == 1


def test_board_filters_combined(client):
    seed_manual(client)
    cards = board_cards(
        client,
        q="pm",
        location="Москва",
        remote="false",
        salary_min=100,
        source="manual",
        show_closed="false",
    )
    assert len(cards) == 1
    assert board_cards(client, q="нет такого") == []


def test_board_junk_salary_min_is_ignored_not_500(client):
    seed_manual(client)
    assert len(board_cards(client, salary_min="junk")) == 1


def test_board_survives_broken_csv_row(client, tmp_path):
    seed_manual(client)
    vacancies_path = tmp_path / "vacancies.csv"
    with vacancies_path.open("a", encoding="utf-8", newline="") as f:
        f.write('"brokenrow","manual"\n')
        f.write('""\n')
    cards = board_cards(client)
    assert {card["vacancy_id"] for card in cards} >= {"brokenrow"}
    assert client.get("/api/board").status_code == 200


IMPORT_ITEMS = [
    {
        "url": "https://t.me/jobs_channel/101",
        "position": "Senior Product Manager",
        "company": "Acme",
        "location": "Remote / Europe",
        "salary_raw": "€6000-8000 в месяц",
        "description": "Ищем продакта",
        "posted_at": "2026-12-18T00:00:00",
    },
    {
        "url": "https://t.me/jobs_channel/102",
        "description": "Product Owner\nКомпания: Globex\nЛокация: Белград\nот 250 000 ₽",
    },
]


def test_import_creates_batch(client):
    response = client.post("/api/vacancies/import", json={"source": "scout", "items": IMPORT_ITEMS})
    assert response.status_code == 200
    assert response.json() == {"created": 2, "updated": 0, "skipped": 0}

    cards = board_cards(client)
    assert len(cards) == 2
    assert all(card["source"] == "scout" for card in cards)

    by_position = {card["position"]: card for card in cards}
    acme = by_position["Senior Product Manager"]
    assert acme["salary_min"] == 6000
    assert acme["salary_max"] == 8000
    assert acme["salary_currency"] == "EUR"
    globex = by_position["Product Owner"]
    assert globex["company"] == "Globex"
    assert globex["location"] == "Белград"
    assert globex["salary_min"] == 250000


def test_reimport_updates_and_keeps_status(client):
    first = client.post("/api/vacancies/import", json={"items": IMPORT_ITEMS}).json()
    assert first == {"created": 2, "updated": 0, "skipped": 0}

    vacancy_id = board_cards(client)[0]["vacancy_id"]
    patch = client.patch(
        f"/api/vacancies/{vacancy_id}/status",
        json={"status": Status.INTERESTED.value, "note": "заметка"},
    )
    assert patch.status_code == 200

    second = client.post("/api/vacancies/import", json={"items": IMPORT_ITEMS}).json()
    assert second == {"created": 0, "updated": 2, "skipped": 0}
    assert len(board_cards(client)) == 2

    card = client.get(f"/api/vacancies/{vacancy_id}").json()
    assert card["status"] == Status.INTERESTED.value
    assert card["note"] == "заметка"


def test_import_item_without_url_is_skipped(client):
    items = [{"position": "No URL"}, IMPORT_ITEMS[0]]
    response = client.post("/api/vacancies/import", json={"source": "scout", "items": items})
    assert response.json() == {"created": 1, "updated": 0, "skipped": 1}


SALARY_ITEMS = [
    {
        "url": "https://t.me/jobs_channel/201",
        "position": "USD Year",
        "salary_min": 120000,
        "salary_max": 150000,
        "salary_currency": "USD",
        "salary_period": "year",
    },
    {
        "url": "https://t.me/jobs_channel/202",
        "position": "RUB Month",
        "salary_min": 250000,
        "salary_max": 300000,
        "salary_currency": "RUB",
        "salary_period": "month",
    },
    {
        "url": "https://t.me/jobs_channel/203",
        "position": "Unknown Currency",
        "salary_raw": "900 000 динаров",
        "salary_min": 900000,
        "salary_max": 900000,
        "salary_currency": "RSD",
        "salary_period": "month",
    },
]


def seed_salary_items(client):
    response = client.post("/api/vacancies/import", json={"source": "scout", "items": SALARY_ITEMS})
    assert response.status_code == 200
    assert response.json()["created"] == len(SALARY_ITEMS)


def test_board_returns_salary_eur_fields(client):
    seed_salary_items(client)
    by_position = {card["position"]: card for card in board_cards(client)}

    usd = by_position["USD Year"]
    assert usd["salary_eur_min"] == 9200
    assert usd["salary_eur_max"] == 11500

    rub = by_position["RUB Month"]
    assert rub["salary_eur_min"] == 2450
    assert rub["salary_eur_max"] == 2940

    unknown = by_position["Unknown Currency"]
    assert unknown["salary_eur_min"] is None
    assert unknown["salary_eur_max"] is None


def test_vacancy_detail_returns_salary_eur_fields(client):
    seed_salary_items(client)
    usd = next(c for c in board_cards(client) if c["position"] == "USD Year")
    card = client.get(f"/api/vacancies/{usd['vacancy_id']}").json()
    assert card["salary_eur_min"] == 9200
    assert card["salary_eur_max"] == 11500


def test_salary_filter_compares_in_eur_and_drops_unconvertible(client):
    seed_salary_items(client)
    positions = {card["position"] for card in board_cards(client, salary_min=5000)}
    assert positions == {"USD Year"}

    positions = {card["position"] for card in board_cards(client, salary_min=2000)}
    assert positions == {"USD Year", "RUB Month"}

    positions = {card["position"] for card in board_cards(client)}
    assert positions == {"USD Year", "RUB Month", "Unknown Currency"}


def test_salary_filter_boundary_equal_is_shown(client):
    seed_salary_items(client)
    positions = {card["position"] for card in board_cards(client, salary_min=11500)}
    assert "USD Year" in positions
    positions = {card["position"] for card in board_cards(client, salary_min=11501)}
    assert "USD Year" not in positions


def test_negative_salary_filter_is_ignored(client):
    seed_salary_items(client)
    positions = {card["position"] for card in board_cards(client, salary_min=-100)}
    assert positions == {"USD Year", "RUB Month", "Unknown Currency"}


def test_min_only_and_max_only_salaries_convert(client):
    items = [
        {
            "url": "https://t.me/jobs_channel/301",
            "position": "Min Only",
            "salary_min": 2000,
            "salary_currency": "EUR",
            "salary_period": "month",
        },
        {
            "url": "https://t.me/jobs_channel/302",
            "position": "Max Only",
            "salary_max": 3000,
            "salary_currency": "EUR",
            "salary_period": "month",
        },
    ]
    response = client.post("/api/vacancies/import", json={"source": "scout", "items": items})
    assert response.json()["created"] == 2

    by_position = {card["position"]: card for card in board_cards(client)}
    min_only = by_position["Min Only"]
    assert min_only["salary_eur_min"] == 2000
    assert min_only["salary_eur_max"] is None
    max_only = by_position["Max Only"]
    assert max_only["salary_eur_min"] is None
    assert max_only["salary_eur_max"] == 3000

    positions = {card["position"] for card in board_cards(client, salary_min=2000)}
    assert positions == {"Min Only", "Max Only"}


def test_import_lowercase_currency_converts_and_filters(client):
    items = [
        {
            "url": "https://t.me/jobs_channel/303",
            "position": "Lowercase USD",
            "salary_min": 5000,
            "salary_max": 6000,
            "salary_currency": "usd",
            "salary_period": "month",
        }
    ]
    response = client.post("/api/vacancies/import", json={"source": "scout", "items": items})
    assert response.json()["created"] == 1

    cards = board_cards(client, salary_min=5000)
    assert len(cards) == 1
    card = cards[0]
    assert card["salary_currency"] == "USD"
    assert card["salary_eur_min"] == 4600
    assert card["salary_eur_max"] == 5520


def test_import_annual_period_is_normalized(client):
    items = [
        {
            "url": "https://t.me/jobs_channel/304",
            "position": "Annual USD",
            "salary_min": 120000,
            "salary_currency": "USD",
            "salary_period": "annual",
        }
    ]
    response = client.post("/api/vacancies/import", json={"source": "scout", "items": items})
    assert response.json()["created"] == 1

    card = board_cards(client)[0]
    assert card["salary_period"] == "year"
    assert card["salary_eur_min"] == 9200


def test_meta_lists_scout_source(client):
    sources = client.get("/api/meta").json()["sources"]
    assert "scout" in sources


def test_import_with_fit_visible_and_filterable(client):
    items = [
        {"url": "https://t.me/jobs_channel/401", "position": "Strong Fit", "fit": "strong"},
        {"url": "https://t.me/jobs_channel/402", "position": "Maybe Fit", "fit": "maybe"},
        {"url": "https://t.me/jobs_channel/403", "position": "No Fit"},
    ]
    response = client.post("/api/vacancies/import", json={"source": "scout", "items": items})
    assert response.json()["created"] == 3

    by_position = {card["position"]: card for card in board_cards(client)}
    assert by_position["Strong Fit"]["fit"] == "strong"
    assert by_position["Maybe Fit"]["fit"] == "maybe"
    assert by_position["No Fit"]["fit"] == ""

    assert {c["position"] for c in board_cards(client, fit="strong")} == {"Strong Fit"}
    assert {c["position"] for c in board_cards(client, fit="maybe")} == {"Maybe Fit"}


def test_junk_fit_filter_is_ignored(client):
    seed_manual(client)
    assert len(board_cards(client, fit="junk")) == 1
    assert len(board_cards(client, fit="")) == 1


def test_import_invalid_fit_becomes_empty(client):
    items = [{"url": "https://t.me/jobs_channel/404", "position": "Bad Fit", "fit": "great"}]
    response = client.post("/api/vacancies/import", json={"source": "scout", "items": items})
    assert response.json()["created"] == 1
    assert board_cards(client)[0]["fit"] == ""


def test_reimport_without_fit_keeps_existing_fit(client):
    item = {"url": "https://t.me/jobs_channel/405", "position": "Keeper", "fit": "strong"}
    response = client.post("/api/vacancies/import", json={"source": "scout", "items": [item]})
    assert response.json()["created"] == 1
    vacancy_id = board_cards(client)[0]["vacancy_id"]
    assert board_cards(client)[0]["fit"] == "strong"

    no_fit = {"url": item["url"], "position": "Keeper"}
    response = client.post("/api/vacancies/import", json={"source": "scout", "items": [no_fit]})
    assert response.json()["updated"] == 1
    assert client.get(f"/api/vacancies/{vacancy_id}").json()["fit"] == "strong"

    refit = {"url": item["url"], "position": "Keeper", "fit": "maybe"}
    response = client.post("/api/vacancies/import", json={"source": "scout", "items": [refit]})
    assert response.json()["updated"] == 1
    assert client.get(f"/api/vacancies/{vacancy_id}").json()["fit"] == "maybe"


def test_manual_vacancy_accepts_fit(client):
    payload = {
        "url": "https://example.com/jobs/9",
        "text": "Senior PM\nКомпания: Пример",
        "fit": "maybe",
    }
    response = client.post("/api/vacancies/manual", json=payload)
    assert response.status_code == 200
    vacancy_id = response.json()["vacancy_id"]
    assert client.get(f"/api/vacancies/{vacancy_id}").json()["fit"] == "maybe"


def test_column_sorted_by_fit_rank_then_posted_at(client):
    items = [
        {"url": "https://t.me/jobs_channel/501", "position": "Old Strong", "fit": "strong", "posted_at": "2026-12-01T00:00:00"},
        {"url": "https://t.me/jobs_channel/502", "position": "Fresh Plain", "posted_at": "2026-12-19T00:00:00"},
        {"url": "https://t.me/jobs_channel/503", "position": "Mid Maybe", "fit": "maybe", "posted_at": "2026-12-10T00:00:00"},
        {"url": "https://t.me/jobs_channel/504", "position": "Fresh Strong", "fit": "strong", "posted_at": "2026-12-19T00:00:00"},
        {"url": "https://t.me/jobs_channel/505", "position": "Old Plain", "posted_at": "2026-12-01T00:00:00"},
    ]
    response = client.post("/api/vacancies/import", json={"source": "scout", "items": items})
    assert response.json()["created"] == 5

    board = client.get("/api/board").json()
    new_column = next(c for c in board["columns"] if c["status"] == Status.NEW.value)
    assert [c["position"] for c in new_column["cards"]] == [
        "Fresh Strong",
        "Old Strong",
        "Mid Maybe",
        "Fresh Plain",
        "Old Plain",
    ]


def test_dump_status_exposes_error_messages(client, monkeypatch):
    monkeypatch.setattr(main_module, "dump_state", main_module.DumpState())
    monkeypatch.setattr(main_module, "build_enabled_adapters", lambda config: [ExplodingAdapter()])

    asyncio.run(main_module.execute_dump("manual"))

    status = client.get("/api/dump/status").json()
    assert status["running"] is False
    source_summary = status["per_source"]["telegram"]
    assert source_summary["errors"] == 1
    assert source_summary["error_messages"] == ["telegram: RuntimeError: source exploded"]


def test_meta_returns_fits(client):
    fits = client.get("/api/meta").json()["fits"]
    assert {f["key"] for f in fits} == {"strong", "maybe"}
    assert all(f["label"] for f in fits)
    ranks = {f["key"]: f["rank"] for f in fits}
    assert ranks["strong"] > ranks["maybe"]
