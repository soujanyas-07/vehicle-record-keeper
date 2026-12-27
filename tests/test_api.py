"""Endpoint tests for the FastAPI service and garage-job API."""

from __future__ import annotations

from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient

import api_client
from api import create_app
from db import add_service


@pytest.fixture
def client(tmp_path):
    """Run the API against a fresh SQLite database for each test."""
    application = create_app(tmp_path / "api_test.db")
    with TestClient(application) as test_client:
        yield test_client


def _service(
    client: TestClient,
    *,
    vehicle_number: str = "KA01AB1234",
    service_type: str = "Oil Change",
    service_date: str = "2025-01-10",
    cost: float = 1200,
) -> dict:
    response = client.post(
        "/api/v1/services",
        json={
            "vehicle_number": vehicle_number,
            "service_type": service_type,
            "service_date": service_date,
            "cost": cost,
        },
    )
    assert response.status_code == 201
    return response.json()


def test_http_client_omits_unset_query_parameters(monkeypatch):
    captured: dict = {}

    class Response:
        status_code = 200

        @staticmethod
        def json():
            return []

    def fake_request(method, url, **kwargs):
        captured.update(kwargs)
        return Response()

    monkeypatch.setattr(api_client.httpx, "request", fake_request)

    assert api_client.get_service_jobs() == []
    assert captured["params"] is None


def test_service_crud_and_patch(client):
    record = _service(client, vehicle_number="  ka01ab1234 ")
    service_id = record["service_id"]
    assert record["vehicle_number"] == "KA01AB1234"
    assert client.get(f"/api/v1/services/{service_id}").json() == record
    assert len(client.get("/api/v1/services").json()) == 1

    replaced = client.put(
        f"/api/v1/services/{service_id}",
        json={
            "vehicle_number": "mh02cd5678",
            "service_type": "Brake Service",
            "service_date": "2025-02-11",
            "cost": 2400,
        },
    )
    assert replaced.status_code == 200
    assert replaced.json()["vehicle_number"] == "MH02CD5678"
    assert replaced.json()["service_type"] == "Brake Service"

    patched = client.patch(
        f"/api/v1/services/{service_id}", json={"cost": 2600}
    )
    assert patched.status_code == 200
    assert patched.json()["cost"] == 2600

    deleted = client.delete(f"/api/v1/services/{service_id}")
    assert deleted.status_code == 200
    assert deleted.json() == {"deleted": True, "id": service_id}
    assert client.get(f"/api/v1/services/{service_id}").status_code == 404
    assert client.delete(f"/api/v1/services/{service_id}").status_code == 404


@pytest.mark.parametrize(
    ("payload", "expected_field"),
    [
        (
            {
                "vehicle_number": " ",
                "service_type": "Oil Change",
                "service_date": "2025-01-10",
                "cost": 100,
            },
            "vehicle_number",
        ),
        (
            {
                "vehicle_number": "KA01AB1234",
                "service_type": "Oil Change",
                "service_date": "2025-01-10",
                "cost": 0,
            },
            "cost",
        ),
        (
            {
                "vehicle_number": "KA01AB1234",
                "service_type": "Oil Change",
                "service_date": "2025-01-10",
                "cost": -1,
            },
            "cost",
        ),
        (
            {
                "vehicle_number": "KA01AB1234",
                "service_type": "Oil Change",
                "service_date": "20250110",
                "cost": 100,
            },
            "service_date",
        ),
    ],
)
def test_service_create_validation_returns_clean_422(client, payload, expected_field):
    response = client.post("/api/v1/services", json=payload)

    assert response.status_code == 422
    assert expected_field in response.json()["detail"][0]["field"]
    assert "input" not in response.json()["detail"][0]


def test_missing_resource_and_invalid_filter_range_statuses(client):
    assert client.get("/api/v1/services/999").status_code == 404
    assert (
        client.get(
            "/api/v1/services",
            params={"start_date": "2025-02-01", "end_date": "2025-01-01"},
        ).status_code
        == 400
    )


def test_future_service_dates_are_rejected_for_create_put_and_patch(client):
    future_date = (date.today() + timedelta(days=1)).isoformat()
    valid_payload = {
        "vehicle_number": "KA01AB1234",
        "service_type": "Oil Change",
        "service_date": date.today().isoformat(),
        "cost": 1200,
    }

    created = client.post(
        "/api/v1/services",
        json={**valid_payload, "service_date": future_date},
    )
    assert created.status_code == 422
    assert "future" in created.json()["detail"][0]["message"].lower()

    record = _service(client, **valid_payload)
    service_id = record["service_id"]
    replacement = client.put(
        f"/api/v1/services/{service_id}",
        json={**valid_payload, "service_date": future_date},
    )
    patch = client.patch(
        f"/api/v1/services/{service_id}",
        json={"service_date": future_date},
    )
    assert replacement.status_code == 422
    assert patch.status_code == 422


def test_zero_service_cost_is_rejected_for_create_and_patch(client):
    create = client.post(
        "/api/v1/services",
        json={
            "vehicle_number": "KA01AB1234",
            "service_type": "Oil Change",
            "service_date": date.today().isoformat(),
            "cost": 0,
        },
    )
    record = _service(client, service_date=date.today().isoformat())
    patch = client.patch(
        f"/api/v1/services/{record['service_id']}",
        json={"cost": 0},
    )

    assert create.status_code == 422
    assert patch.status_code == 422


def test_last_service_tracker_clamps_legacy_future_records(client):
    future_date = (date.today() + timedelta(days=3)).isoformat()
    add_service(
        "KA01AB1234",
        "Legacy future service",
        future_date,
        1200,
        client.app.state.db_path,
    )

    tracker = client.get("/api/v1/analytics/vehicles/last-service").json()

    assert tracker[0]["last_service_date"] == future_date
    assert tracker[0]["days_since_last_service"] == 0


def test_analytics_cover_count_ties_cost_and_monthly_spend(client):
    _service(client, service_type="Oil Change", service_date="2025-01-10", cost=100)
    _service(client, service_type="Brake Service", service_date="2025-01-12", cost=250)
    _service(client, service_type="Oil Change", service_date="2025-02-01", cost=300)
    _service(client, service_type="Brake Service", service_date="2025-02-02", cost=100)

    assert client.get("/api/v1/analytics/services/count").json() == {"total": 4}
    assert client.get("/api/v1/analytics/services/total-cost").json() == {
        "total_cost": 750.0
    }
    common = client.get("/api/v1/analytics/services/most-common").json()
    assert {item["service_type"] for item in common} == {
        "Oil Change",
        "Brake Service",
    }
    assert all(item["share_percent"] == pytest.approx(50.0) for item in common)

    costs = client.get("/api/v1/analytics/services/cost-by-type").json()
    assert {row["service_type"]: row["total_cost"] for row in costs} == {
        "Oil Change": 400.0,
        "Brake Service": 350.0,
    }
    monthly = client.get("/api/v1/analytics/services/monthly-spend").json()
    assert {row["month"]: row["total_cost"] for row in monthly} == {
        "2025-01": 350.0,
        "2025-02": 400.0,
    }
    daily = client.get(
        "/api/v1/analytics/services/daily-spend",
        params={"service_date": "2025-01-10"},
    ).json()
    assert daily == {
        "service_date": "2025-01-10",
        "total_cost": 100.0,
        "service_count": 1,
    }
    last_service = client.get("/api/v1/analytics/vehicles/last-service").json()
    assert len(last_service) == 1
    assert last_service[0]["last_service_date"] == "2025-02-02"
    assert client.get("/api/v1/analytics/vehicles/count").json() == {"total": 1}


def test_service_filters_and_job_vehicle_count(client):
    _service(client, vehicle_number="KA01AB1234", service_type="Oil Change")
    _service(
        client,
        vehicle_number="MH02CD5678",
        service_type="Brake Service",
        service_date="2025-02-15",
    )
    response = client.get(
        "/api/v1/services",
        params={
            "vehicle_numbers": ["KA01AB1234"],
            "service_types": ["Oil Change"],
            "search": "oil",
        },
    )
    assert len(response.json()) == 1
    assert response.json()[0]["vehicle_number"] == "KA01AB1234"
    assert client.get("/api/v1/analytics/vehicles/count").json() == {"total": 2}


def test_empty_analytics_and_sample_data_routes(client):
    assert client.get("/api/v1/analytics/services/count").json() == {"total": 0}
    assert client.get("/api/v1/analytics/services/most-common").json() == []
    assert client.get("/api/v1/analytics/services/cost-by-type").json() == []
    assert client.post("/api/v1/demo/seed-services").json() == {"inserted": 12}
    assert client.post("/api/v1/demo/seed-services").json() == {"inserted": 0}
    # Service demo data also includes its two live-job examples.
    assert client.post("/api/v1/demo/seed-jobs").json() == {"inserted": 0}
    assert len(client.get("/api/v1/jobs").json()) == 2
    assert client.delete("/api/v1/demo/data").json()["total"] == 12


def test_garage_job_crud_and_completion_creates_service(client):
    job_payload = {
        "vehicle_number": "ka01ab1234",
        "service_description": "Engine diagnostics",
        "garage_name": "City Motors",
        "start_date": "2025-01-10",
        "estimated_completion_date": "2025-01-15",
        "status": "In progress",
        "estimated_cost": 2000,
    }
    created = client.post("/api/v1/jobs", json=job_payload)
    assert created.status_code == 201
    job_id = created.json()["job_id"]
    assert created.json()["vehicle_number"] == "KA01AB1234"
    assert client.get(f"/api/v1/jobs/{job_id}").status_code == 200

    completed_payload = {
        **job_payload,
        "status": "Completed",
        "actual_completion_date": "2025-01-14",
        "final_cost": 2250,
    }
    completed = client.put(f"/api/v1/jobs/{job_id}", json=completed_payload)
    assert completed.status_code == 200
    assert completed.json()["service_id"] is not None
    service = client.get(
        f"/api/v1/services/{completed.json()['service_id']}"
    ).json()
    assert service["service_type"] == "Engine diagnostics"
    assert service["cost"] == 2250

    assert client.delete(f"/api/v1/jobs/{job_id}").status_code == 200
    assert client.get(f"/api/v1/services/{service['service_id']}").status_code == 200
    assert client.delete(f"/api/v1/jobs/{job_id}").status_code == 404


def test_job_validation_and_due_routes(client):
    due_date = date.today() + timedelta(days=2)
    job_payload = {
        "vehicle_number": "KA01AB1234",
        "service_description": "Brake inspection",
        "garage_name": "North Garage",
        "start_date": date.today().isoformat(),
        "estimated_completion_date": due_date.isoformat(),
        "status": "Scheduled",
        "estimated_cost": 800,
    }
    assert client.post("/api/v1/jobs", json=job_payload).status_code == 201
    assert len(client.get("/api/v1/jobs/due", params={"on": due_date.isoformat()}).json()) == 1
    assert client.get("/api/v1/jobs/overdue").json() == []

    invalid = client.post(
        "/api/v1/jobs",
        json={**job_payload, "estimated_cost": -1},
    )
    assert invalid.status_code == 422

    future_completion = client.post(
        "/api/v1/jobs",
        json={
            **job_payload,
            "status": "Completed",
            "actual_completion_date": (date.today() + timedelta(days=1)).isoformat(),
            "final_cost": 900,
        },
    )
    assert future_completion.status_code == 422

    zero_final_cost = client.post(
        "/api/v1/jobs",
        json={
            **job_payload,
            "status": "Completed",
            "actual_completion_date": date.today().isoformat(),
            "final_cost": 0,
        },
    )
    assert zero_final_cost.status_code == 422


def test_assistant_endpoint_uses_api_database(client):
    _service(client, service_date=date.today().isoformat(), cost=1200)

    response = client.post(
        "/api/v1/assistant/answer",
        json={"question": "How much did we spend today?"},
    )

    assert response.status_code == 200
    assert "₹1,200.00" in response.json()["answer"]
