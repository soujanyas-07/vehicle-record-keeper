"""Synchronous HTTP client used by Streamlit to access the FastAPI backend."""

from __future__ import annotations

import os
from collections.abc import Sequence
from typing import Any

import httpx

API_BASE_URL = os.environ.get(
    "VEHICLE_API_URL", "http://127.0.0.1:8000/api/v1"
).rstrip("/")
API_TIMEOUT_SECONDS = 15.0
JOB_STATUSES = (
    "Scheduled",
    "In progress",
    "Waiting for parts",
    "Completed",
    "Cancelled",
)


class APIClientError(RuntimeError):
    """An unsuccessful HTTP response from the vehicle API."""

    def __init__(self, status_code: int, detail: str) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


def _error_message(response: httpx.Response) -> str:
    """Extract a concise API error without exposing request payloads."""
    try:
        payload = response.json()
    except ValueError:
        return f"Vehicle API returned HTTP {response.status_code}."
    detail = payload.get("detail") if isinstance(payload, dict) else None
    if isinstance(detail, str):
        return detail
    if isinstance(detail, list):
        messages = [
            item.get("message", "Invalid value.")
            for item in detail
            if isinstance(item, dict)
        ]
        if messages:
            return " ".join(messages)
    return f"Vehicle API returned HTTP {response.status_code}."


def _request(
    method: str,
    endpoint: str,
    *,
    params: dict[str, Any] | None = None,
    payload: dict[str, Any] | None = None,
) -> Any:
    """Send one request and surface connection, validation, and server errors."""
    url = f"{API_BASE_URL}{endpoint}"
    query_params = (
        {key: value for key, value in params.items() if value is not None}
        if params
        else {}
    )
    if not query_params:
        query_params = None
    try:
        response = httpx.request(
            method,
            url,
            params=query_params,
            json=payload,
            timeout=API_TIMEOUT_SECONDS,
        )
    except httpx.RequestError as exc:
        raise APIClientError(
            503,
            f"Cannot reach the Vehicle API at {API_BASE_URL}. "
            "Start it with `uvicorn api:app --reload`.",
        ) from exc

    if response.status_code >= 400:
        message = _error_message(response)
        if response.status_code in {400, 422}:
            raise ValueError(message)
        raise APIClientError(response.status_code, message)
    if response.status_code == 204:
        return None
    return response.json()


def get_all_services() -> list[dict[str, Any]]:
    return _request("GET", "/services")


def get_filtered_services(
    vehicle_number: str | None = None,
    service_type: str | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    search_query: str | None = None,
    vehicle_numbers: Sequence[str] | None = None,
    service_types: Sequence[str] | None = None,
) -> list[dict[str, Any]]:
    params: dict[str, Any] = {
        "vehicle_number": vehicle_number,
        "service_type": service_type,
        "start_date": start_date,
        "end_date": end_date,
        "search": search_query or None,
    }
    if vehicle_numbers:
        params["vehicle_numbers"] = list(vehicle_numbers)
    if service_types:
        params["service_types"] = list(service_types)
    return _request("GET", "/services", params=params)


def get_service_by_id(service_id: int) -> dict[str, Any]:
    return _request("GET", f"/services/{service_id}")


def add_service(
    vehicle_number: str,
    service_type: str,
    service_date: str,
    cost: float,
) -> int:
    record = _request(
        "POST",
        "/services",
        payload={
            "vehicle_number": vehicle_number,
            "service_type": service_type,
            "service_date": service_date,
            "cost": cost,
        },
    )
    return int(record["service_id"])


def update_service(
    service_id: int,
    vehicle_number: str,
    service_type: str,
    service_date: str,
    cost: float,
) -> bool:
    try:
        _request(
            "PUT",
            f"/services/{service_id}",
            payload={
                "vehicle_number": vehicle_number,
                "service_type": service_type,
                "service_date": service_date,
                "cost": cost,
            },
        )
    except APIClientError as exc:
        if exc.status_code == 404:
            return False
        raise
    return True


def delete_service(service_id: int) -> bool:
    try:
        _request("DELETE", f"/services/{service_id}")
    except APIClientError as exc:
        if exc.status_code == 404:
            return False
        raise
    return True


def get_total_services() -> int:
    result = _request("GET", "/analytics/services/count")
    return int(result["total"])


def get_most_common_service() -> list[dict[str, Any]]:
    return _request("GET", "/analytics/services/most-common")


def get_cost_by_service_type(
    *,
    vehicle_number: str | None = None,
    service_type: str | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
) -> list[dict[str, Any]]:
    return _request(
        "GET",
        "/analytics/services/cost-by-type",
        params={
            "vehicle_number": vehicle_number,
            "service_type": service_type,
            "start_date": start_date,
            "end_date": end_date,
        },
    )


def get_total_cost() -> float:
    result = _request("GET", "/analytics/services/total-cost")
    return float(result["total_cost"])


def get_spend_for_date(
    service_date: str,
    *,
    vehicle_number: str | None = None,
    service_type: str | None = None,
) -> dict[str, Any]:
    return _request(
        "GET",
        "/analytics/services/daily-spend",
        params={
            "service_date": service_date,
            "vehicle_number": vehicle_number,
            "service_type": service_type,
        },
    )


def get_monthly_spend(
    *,
    vehicle_number: str | None = None,
    service_type: str | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
) -> list[dict[str, Any]]:
    return _request(
        "GET",
        "/analytics/services/monthly-spend",
        params={
            "vehicle_number": vehicle_number,
            "service_type": service_type,
            "start_date": start_date,
            "end_date": end_date,
        },
    )


def get_vehicle_last_service(
    *,
    vehicle_number: str | None = None,
    service_type: str | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
) -> list[dict[str, Any]]:
    return _request(
        "GET",
        "/analytics/vehicles/last-service",
        params={
            "vehicle_number": vehicle_number,
            "service_type": service_type,
            "start_date": start_date,
            "end_date": end_date,
        },
    )


def get_vehicle_count() -> int:
    result = _request("GET", "/analytics/vehicles/count")
    return int(result["total"])


def get_service_jobs(status: str | None = None) -> list[dict[str, Any]]:
    return _request("GET", "/jobs", params={"status": status})


def get_service_job_by_id(job_id: int) -> dict[str, Any]:
    return _request("GET", f"/jobs/{job_id}")


def create_service_job(
    vehicle_number: str,
    service_description: str,
    garage_name: str,
    start_date: str,
    estimated_completion_date: str,
    status: str,
    estimated_cost: float,
    *,
    actual_completion_date: str | None = None,
    final_cost: float | None = None,
) -> int:
    job = _request(
        "POST",
        "/jobs",
        payload={
            "vehicle_number": vehicle_number,
            "service_description": service_description,
            "garage_name": garage_name,
            "start_date": start_date,
            "estimated_completion_date": estimated_completion_date,
            "status": status,
            "estimated_cost": estimated_cost,
            "actual_completion_date": actual_completion_date,
            "final_cost": final_cost,
        },
    )
    return int(job["job_id"])


def update_service_job(
    job_id: int,
    vehicle_number: str,
    service_description: str,
    garage_name: str,
    start_date: str,
    estimated_completion_date: str,
    status: str,
    estimated_cost: float,
    *,
    actual_completion_date: str | None = None,
    final_cost: float | None = None,
) -> bool:
    try:
        _request(
            "PUT",
            f"/jobs/{job_id}",
            payload={
                "vehicle_number": vehicle_number,
                "service_description": service_description,
                "garage_name": garage_name,
                "start_date": start_date,
                "estimated_completion_date": estimated_completion_date,
                "status": status,
                "estimated_cost": estimated_cost,
                "actual_completion_date": actual_completion_date,
                "final_cost": final_cost,
            },
        )
    except APIClientError as exc:
        if exc.status_code == 404:
            return False
        raise
    return True


def delete_service_job(job_id: int) -> bool:
    try:
        _request("DELETE", f"/jobs/{job_id}")
    except APIClientError as exc:
        if exc.status_code == 404:
            return False
        raise
    return True


def seed_sample_data() -> int:
    result = _request("POST", "/demo/seed-services")
    return int(result["inserted"])


def seed_sample_jobs() -> int:
    result = _request("POST", "/demo/seed-jobs")
    return int(result["inserted"])


def clear_all_services() -> int:
    result = _request("DELETE", "/demo/data")
    return int(result["total"])


def answer_question(
    question: str,
    *,
    vehicle_number: str | None = None,
    service_type: str | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
) -> str:
    result = _request(
        "POST",
        "/assistant/answer",
        payload={
            "question": question,
            "vehicle_number": vehicle_number,
            "service_type": service_type,
            "start_date": start_date,
            "end_date": end_date,
        },
    )
    return str(result["answer"])
