import asyncio

import pytest
from fastapi.testclient import TestClient

import app.main as main_module
from app.models import Status
from app.storage import Storage


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(main_module, "storage", Storage(tmp_path))
    return TestClient(main_module.app)


def import_items(client, items):
    response = client.post("/api/vacancies/import", json={"source": "scout", "items": items})
    assert response.status_code == 200
    assert response.json()["created"] == len(items)


def vacancy_ids_by_position(client):
    response = client.get("/api/board")
    assert response.status_code == 200
    return {
        card["position"]: card["vacancy_id"]
        for column in response.json()["columns"]
        for card in column["cards"]
    }


def set_status(client, vacancy_id, status):
    response = client.patch(f"/api/vacancies/{vacancy_id}/status", json={"status": status})
    assert response.status_code == 200


def get_metrics(client):
    response = client.get("/api/metrics")
    assert response.status_code == 200
    return response.json()


def test_metrics_empty_storage_returns_zeros(client):
    metrics = get_metrics(client)
    assert metrics["new_last_7d"] == 0
    assert set(metrics["status_counts"]) == {s.value for s in Status}
    assert all(count == 0 for count in metrics["status_counts"].values())
    assert [stage["status"] for stage in metrics["funnel"]] == ["applied", "interview", "offer"]
    assert all(stage["reached"] == 0 for stage in metrics["funnel"])
    assert all(stage["conversion"] == 0.0 for stage in metrics["funnel"])
    assert metrics["avg_days_in_status"] == {}


def test_metrics_has_expected_keys(client):
    import_items(client, [{"url": "https://t.me/jobs_channel/601", "position": "A"}])
    metrics = get_metrics(client)
    assert set(metrics) == {"status_counts", "new_last_7d", "funnel", "avg_days_in_status"}


def test_metrics_funnel_and_status_counts(client):
    import_items(
        client,
        [
            {"url": "https://t.me/jobs_channel/611", "position": "A"},
            {"url": "https://t.me/jobs_channel/612", "position": "B"},
            {"url": "https://t.me/jobs_channel/613", "position": "C"},
        ],
    )
    ids = vacancy_ids_by_position(client)
    set_status(client, ids["A"], Status.APPLIED.value)
    set_status(client, ids["A"], Status.INTERVIEW.value)
    set_status(client, ids["B"], Status.APPLIED.value)
    set_status(client, ids["B"], Status.CLOSED.value)

    metrics = get_metrics(client)
    assert metrics["status_counts"][Status.NEW.value] == 1
    assert metrics["status_counts"][Status.INTERVIEW.value] == 1
    assert metrics["status_counts"][Status.CLOSED.value] == 1
    assert metrics["status_counts"][Status.APPLIED.value] == 0

    funnel = {stage["status"]: stage for stage in metrics["funnel"]}
    assert funnel["applied"]["reached"] == 2
    assert funnel["applied"]["conversion"] == 66.7
    assert funnel["interview"]["reached"] == 1
    assert funnel["interview"]["conversion"] == 50.0
    assert funnel["offer"]["reached"] == 0
    assert funnel["offer"]["conversion"] == 0.0


def test_new_last_7d_counts_by_first_seen_at(client):
    import_items(
        client,
        [
            {"url": "https://t.me/jobs_channel/621", "position": "Fresh"},
            {"url": "https://t.me/jobs_channel/622", "position": "Stale"},
        ],
    )
    storage = main_module.storage
    vacancies = asyncio.run(storage.read_vacancies())
    stale = next(v for v in vacancies.values() if v.position == "Stale")
    stale.first_seen_at = "2020-01-01T00:00:00+00:00"
    asyncio.run(storage.write_vacancies(vacancies))

    assert get_metrics(client)["new_last_7d"] == 1


def test_avg_days_in_status_uses_last_transition(client):
    import_items(client, [{"url": "https://t.me/jobs_channel/631", "position": "D"}])
    ids = vacancy_ids_by_position(client)
    set_status(client, ids["D"], Status.APPLIED.value)

    avg_days = get_metrics(client)["avg_days_in_status"]
    assert avg_days[Status.APPLIED.value] == 0.0
    assert Status.NEW.value not in avg_days


def test_avg_days_without_history_falls_back_to_first_seen(client):
    import_items(client, [{"url": "https://t.me/jobs_channel/641", "position": "E"}])
    storage = main_module.storage
    vacancies = asyncio.run(storage.read_vacancies())
    vac = next(iter(vacancies.values()))
    vac.first_seen_at = "2020-01-01T00:00:00+00:00"
    asyncio.run(storage.write_vacancies(vacancies))

    avg_days = get_metrics(client)["avg_days_in_status"]
    assert avg_days[Status.NEW.value] > 2000
