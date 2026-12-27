"""FastAPI REST API for vehicle service records and garage jobs."""

from __future__ import annotations

import os
from contextlib import asynccontextmanager
from datetime import date
from pathlib import Path as FilePath
from typing import Annotated, Any, AsyncIterator, Literal

from fastapi import FastAPI, HTTPException, Path, Query, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    ValidationError,
    field_validator,
    model_validator,
)

from assistant_service import answer_question
from db import (
    DEFAULT_DB_PATH,
    add_service,
    clear_all_services,
    create_service_job,
    delete_service,
    delete_service_job,
    get_all_services,
    get_cost_by_service_type,
    get_filtered_services,
    get_monthly_spend,
    get_most_common_service,
    get_service_by_id,
    get_service_job_by_id,
    get_service_jobs,
    get_spend_for_date,
    get_total_cost,
    get_total_services,
    get_vehicle_last_service,
    init_db,
    seed_sample_data,
    seed_sample_jobs,
    update_service,
    update_service_job,
)

ServiceStatus = Literal[
    "Scheduled", "In progress", "Waiting for parts", "Completed", "Cancelled"
]
ACTIVE_JOB_STATUSES = {"Scheduled", "In progress", "Waiting for parts"}


def _strict_iso_date(value: object, label: str) -> date:
    """Require a calendar date encoded exactly as YYYY-MM-DD."""
    if isinstance(value, date):
        return value
    if not isinstance(value, str):
        raise ValueError(f"{label} must use YYYY-MM-DD format.")
    try:
        parsed = date.fromisoformat(value)
    except ValueError as exc:
        raise ValueError(f"{label} must be a valid date in YYYY-MM-DD format.") from exc
    if parsed.isoformat() != value:
        raise ValueError(f"{label} must use YYYY-MM-DD format.")
    return parsed


def _validate_service_date(value: object) -> date:
    """Require a strict ISO service date no later than today."""
    parsed = _strict_iso_date(value, "Service date")
    if parsed > date.today():
        raise ValueError("Service date cannot be in the future.")
    return parsed


class APIModel(BaseModel):
    """Base request model that rejects misspelled or unsupported fields."""

    model_config = ConfigDict(extra="forbid")


class ServiceWrite(APIModel):
    """Validated service payload for create and full replacement operations."""

    vehicle_number: str = Field(min_length=1, max_length=24)
    service_type: str = Field(min_length=1, max_length=100)
    service_date: date
    cost: float = Field(gt=0, allow_inf_nan=False)

    @field_validator("vehicle_number", "service_type", mode="before")
    @classmethod
    def trim_required_text(cls, value: object) -> str:
        """Reject non-text/blank values and trim surrounding whitespace."""
        if not isinstance(value, str):
            raise ValueError("must be a string")
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("must not be empty")
        return cleaned

    @field_validator("vehicle_number")
    @classmethod
    def uppercase_vehicle_number(cls, value: str) -> str:
        return value.upper()

    @field_validator("service_date", mode="before")
    @classmethod
    def strict_service_date(cls, value: object) -> date:
        return _validate_service_date(value)


class ServicePatch(APIModel):
    """Validated partial service update; nulls are not treated as omissions."""

    vehicle_number: str | None = Field(default=None, min_length=1, max_length=24)
    service_type: str | None = Field(default=None, min_length=1, max_length=100)
    service_date: date | None = None
    cost: float | None = Field(default=None, gt=0, allow_inf_nan=False)

    @model_validator(mode="before")
    @classmethod
    def require_non_null_update_fields(cls, values: object) -> object:
        if not isinstance(values, dict) or not values:
            raise ValueError("Provide at least one field to update.")
        if any(value is None for value in values.values()):
            raise ValueError("Update fields cannot be null.")
        return values

    @field_validator("vehicle_number", "service_type", mode="before")
    @classmethod
    def trim_required_text(cls, value: object) -> str:
        if not isinstance(value, str):
            raise ValueError("must be a string")
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("must not be empty")
        return cleaned

    @field_validator("vehicle_number")
    @classmethod
    def uppercase_vehicle_number(cls, value: str) -> str:
        return value.upper()

    @field_validator("service_date", mode="before")
    @classmethod
    def strict_service_date(cls, value: object) -> date:
        return _validate_service_date(value)


class ServiceJobWrite(APIModel):
    """Validated garage-job payload."""

    vehicle_number: str = Field(min_length=1, max_length=24)
    service_description: str = Field(min_length=1, max_length=200)
    garage_name: str = Field(min_length=1, max_length=200)
    start_date: date
    estimated_completion_date: date
    status: ServiceStatus
    estimated_cost: float = Field(ge=0, allow_inf_nan=False)
    actual_completion_date: date | None = None
    final_cost: float | None = Field(default=None, gt=0, allow_inf_nan=False)

    @field_validator("vehicle_number", "service_description", "garage_name", mode="before")
    @classmethod
    def trim_required_text(cls, value: object) -> str:
        if not isinstance(value, str):
            raise ValueError("must be a string")
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("must not be empty")
        return cleaned

    @field_validator("vehicle_number")
    @classmethod
    def uppercase_vehicle_number(cls, value: str) -> str:
        return value.upper()

    @field_validator(
        "start_date", "estimated_completion_date", "actual_completion_date",
        mode="before",
    )
    @classmethod
    def strict_job_dates(cls, value: object, info: Any) -> date | None:
        if value is None and info.field_name == "actual_completion_date":
            return None
        return _strict_iso_date(value, info.field_name.replace("_", " ").capitalize())

    @model_validator(mode="after")
    def validate_job_dates_and_completion(self) -> ServiceJobWrite:
        if self.estimated_completion_date < self.start_date:
            raise ValueError(
                "Estimated completion date cannot be before the start date."
            )
        if (
            self.actual_completion_date is not None
            and self.actual_completion_date < self.start_date
        ):
            raise ValueError(
                "Actual completion date cannot be before the start date."
            )
        if (
            self.actual_completion_date is not None
            and self.actual_completion_date > date.today()
        ):
            raise ValueError("Actual completion date cannot be in the future.")
        if self.status == "Completed":
            if self.actual_completion_date is None:
                raise ValueError(
                    "Set the actual completion date before completing a job."
                )
            if self.final_cost is None:
                raise ValueError("Enter the final cost before completing a job.")
        elif self.actual_completion_date is not None or self.final_cost is not None:
            raise ValueError(
                "Actual completion date and final cost are only for completed jobs."
            )
        return self


class ServiceRecord(APIModel):
    service_id: int
    vehicle_number: str
    service_type: str
    service_date: date
    cost: float


class ServiceJob(APIModel):
    job_id: int
    vehicle_number: str
    service_description: str
    garage_name: str
    start_date: date
    estimated_completion_date: date
    actual_completion_date: date | None
    status: ServiceStatus
    estimated_cost: float
    final_cost: float | None
    service_id: int | None
    days_until_completion: int


class CountResponse(APIModel):
    total: int


class TotalCostResponse(APIModel):
    total_cost: float


class DailySpendResponse(APIModel):
    service_date: date
    total_cost: float
    service_count: int


class DeleteResponse(APIModel):
    deleted: bool
    id: int


class SampleDataResponse(APIModel):
    inserted: int


class AssistantRequest(APIModel):
    question: str = Field(min_length=1, max_length=1000)
    vehicle_number: str | None = Field(default=None, min_length=1, max_length=24)
    service_type: str | None = Field(default=None, min_length=1, max_length=100)
    start_date: date | None = None
    end_date: date | None = None

    @field_validator("question", mode="before")
    @classmethod
    def trim_question(cls, value: object) -> str:
        if not isinstance(value, str) or not value.strip():
            raise ValueError("Question must not be empty.")
        return value.strip()

    @field_validator("vehicle_number", "service_type", mode="before")
    @classmethod
    def trim_optional_filters(cls, value: object) -> str | None:
        if value is None:
            return None
        if not isinstance(value, str) or not value.strip():
            raise ValueError("Filter values must not be empty.")
        return value.strip()

    @field_validator("vehicle_number")
    @classmethod
    def uppercase_vehicle_filter(cls, value: str | None) -> str | None:
        return value.upper() if value is not None else None

    @model_validator(mode="after")
    def validate_date_range(self) -> AssistantRequest:
        if (
            self.start_date is not None
            and self.end_date is not None
            and self.start_date > self.end_date
        ):
            raise ValueError("Start date must be on or before end date.")
        return self


def _clean_validation_errors(errors: list[dict[str, Any]]) -> list[dict[str, str]]:
    """Return concise field/message errors without echoing submitted values."""
    cleaned: list[dict[str, str]] = []
    for error in errors:
        location = error.get("loc", ())
        field_name = ".".join(str(part) for part in location[1:]) or "request"
        message = str(error.get("msg", "Invalid value."))
        if message.startswith("Value error, "):
            message = message.removeprefix("Value error, ")
        cleaned.append({"field": field_name, "message": message})
    return cleaned


def _service_values(payload: ServiceWrite) -> tuple[str, str, str, float]:
    return (
        payload.vehicle_number,
        payload.service_type,
        payload.service_date.isoformat(),
        payload.cost,
    )


def _job_values(
    payload: ServiceJobWrite,
) -> tuple[str, str, str, str, str, str, float, str | None, float | None]:
    return (
        payload.vehicle_number,
        payload.service_description,
        payload.garage_name,
        payload.start_date.isoformat(),
        payload.estimated_completion_date.isoformat(),
        payload.status,
        payload.estimated_cost,
        (
            payload.actual_completion_date.isoformat()
            if payload.actual_completion_date
            else None
        ),
        payload.final_cost,
    )


def _check_date_range(start_date: date | None, end_date: date | None) -> None:
    if start_date is not None and end_date is not None and start_date > end_date:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="start_date must be on or before end_date.",
        )


def _not_found(resource: str, resource_id: int) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail=f"{resource} {resource_id} was not found.",
    )


def create_app(db_path: str | FilePath | None = None) -> FastAPI:
    """Create an API instance; ``db_path`` supports isolated endpoint tests."""
    database_path = FilePath(
        db_path or os.environ.get("VEHICLE_DB_PATH", DEFAULT_DB_PATH)
    )

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        init_db(database_path)
        yield

    application = FastAPI(
        title="Vehicle Service Record Keeper API",
        version="1.0.0",
        description="REST API for service history, analytics, garage jobs, and assistant answers.",
        lifespan=lifespan,
    )
    application.state.db_path = database_path

    @application.exception_handler(RequestValidationError)
    async def request_validation_error(
        _: Request, exc: RequestValidationError
    ) -> JSONResponse:
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            content={"detail": _clean_validation_errors(exc.errors())},
        )

    @application.get("/api/v1/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @application.get("/api/v1/services", response_model=list[ServiceRecord])
    def list_services(
        request: Request,
        vehicle_number: str | None = None,
        service_type: str | None = None,
        start_date: date | None = None,
        end_date: date | None = None,
        search: str | None = Query(default=None, min_length=1),
        vehicle_numbers: Annotated[list[str] | None, Query()] = None,
        service_types: Annotated[list[str] | None, Query()] = None,
    ) -> list[dict[str, Any]]:
        _check_date_range(start_date, end_date)
        return get_filtered_services(
            vehicle_number=vehicle_number,
            service_type=service_type,
            start_date=start_date.isoformat() if start_date else None,
            end_date=end_date.isoformat() if end_date else None,
            search_query=search,
            vehicle_numbers=vehicle_numbers,
            service_types=service_types,
            db_path=request.app.state.db_path,
        )

    @application.get(
        "/api/v1/services/{service_id}", response_model=ServiceRecord
    )
    def get_service(
        service_id: Annotated[int, Path(ge=1)], request: Request
    ) -> dict[str, Any]:
        record = get_service_by_id(service_id, request.app.state.db_path)
        if record is None:
            raise _not_found("Service record", service_id)
        return record

    @application.post(
        "/api/v1/services",
        response_model=ServiceRecord,
        status_code=status.HTTP_201_CREATED,
    )
    def create_service(payload: ServiceWrite, request: Request) -> dict[str, Any]:
        try:
            service_id = add_service(*_service_values(payload), request.app.state.db_path)
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
            ) from exc
        record = get_service_by_id(service_id, request.app.state.db_path)
        if record is None:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="The service was created but could not be retrieved.",
            )
        return record

    def replace_service(
        service_id: int, payload: ServiceWrite, database_path: FilePath
    ) -> dict[str, Any]:
        if get_service_by_id(service_id, database_path) is None:
            raise _not_found("Service record", service_id)
        try:
            updated = update_service(
                service_id, *_service_values(payload), database_path
            )
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
            ) from exc
        if not updated:
            raise _not_found("Service record", service_id)
        record = get_service_by_id(service_id, database_path)
        if record is None:
            raise _not_found("Service record", service_id)
        return record

    @application.put(
        "/api/v1/services/{service_id}", response_model=ServiceRecord
    )
    def put_service(
        service_id: Annotated[int, Path(ge=1)],
        payload: ServiceWrite,
        request: Request,
    ) -> dict[str, Any]:
        return replace_service(service_id, payload, request.app.state.db_path)

    @application.patch(
        "/api/v1/services/{service_id}", response_model=ServiceRecord
    )
    def patch_service(
        service_id: Annotated[int, Path(ge=1)],
        payload: ServicePatch,
        request: Request,
    ) -> dict[str, Any] | JSONResponse:
        database_path: FilePath = request.app.state.db_path
        existing = get_service_by_id(service_id, database_path)
        if existing is None:
            raise _not_found("Service record", service_id)
        values = {
            "vehicle_number": existing["vehicle_number"],
            "service_type": existing["service_type"],
            "service_date": existing["service_date"],
            "cost": existing["cost"],
            **payload.model_dump(exclude_unset=True),
        }
        try:
            complete_payload = ServiceWrite.model_validate(values)
        except ValidationError as exc:
            return JSONResponse(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                content={"detail": _clean_validation_errors(exc.errors())},
            )
        return replace_service(service_id, complete_payload, database_path)

    @application.delete(
        "/api/v1/services/{service_id}", response_model=DeleteResponse
    )
    def remove_service(
        service_id: Annotated[int, Path(ge=1)], request: Request
    ) -> dict[str, int | bool]:
        if not delete_service(service_id, request.app.state.db_path):
            raise _not_found("Service record", service_id)
        return {"deleted": True, "id": service_id}

    @application.get(
        "/api/v1/analytics/services/count", response_model=CountResponse
    )
    def service_count(request: Request) -> dict[str, int]:
        return {"total": get_total_services(request.app.state.db_path)}

    @application.get(
        "/api/v1/analytics/services/most-common",
        response_model=list[dict[str, Any]],
    )
    def most_common_service(request: Request) -> list[dict[str, Any]]:
        return get_most_common_service(request.app.state.db_path)

    @application.get(
        "/api/v1/analytics/services/cost-by-type",
        response_model=list[dict[str, Any]],
    )
    def service_costs(
        request: Request,
        vehicle_number: str | None = None,
        service_type: str | None = None,
        start_date: date | None = None,
        end_date: date | None = None,
    ) -> list[dict[str, Any]]:
        _check_date_range(start_date, end_date)
        return get_cost_by_service_type(
            request.app.state.db_path,
            vehicle_number=vehicle_number,
            service_type=service_type,
            start_date=start_date.isoformat() if start_date else None,
            end_date=end_date.isoformat() if end_date else None,
        )

    @application.get(
        "/api/v1/analytics/services/total-cost",
        response_model=TotalCostResponse,
    )
    def total_cost(request: Request) -> dict[str, float]:
        return {"total_cost": get_total_cost(request.app.state.db_path)}

    @application.get(
        "/api/v1/analytics/services/monthly-spend",
        response_model=list[dict[str, Any]],
    )
    def monthly_spend(
        request: Request,
        vehicle_number: str | None = None,
        service_type: str | None = None,
        start_date: date | None = None,
        end_date: date | None = None,
    ) -> list[dict[str, Any]]:
        _check_date_range(start_date, end_date)
        return get_monthly_spend(
            request.app.state.db_path,
            vehicle_number=vehicle_number,
            service_type=service_type,
            start_date=start_date.isoformat() if start_date else None,
            end_date=end_date.isoformat() if end_date else None,
        )

    @application.get(
        "/api/v1/analytics/vehicles/last-service",
        response_model=list[dict[str, Any]],
    )
    def vehicle_last_service(
        request: Request,
        vehicle_number: str | None = None,
        service_type: str | None = None,
        start_date: date | None = None,
        end_date: date | None = None,
    ) -> list[dict[str, Any]]:
        _check_date_range(start_date, end_date)
        return get_vehicle_last_service(
            request.app.state.db_path,
            vehicle_number=vehicle_number,
            service_type=service_type,
            start_date=start_date.isoformat() if start_date else None,
            end_date=end_date.isoformat() if end_date else None,
        )

    @application.get(
        "/api/v1/analytics/services/daily-spend",
        response_model=DailySpendResponse,
    )
    def daily_spend(
        request: Request,
        service_date: date,
        vehicle_number: str | None = None,
        service_type: str | None = None,
    ) -> dict[str, date | float | int]:
        date_text = service_date.isoformat()
        total = get_spend_for_date(
            date_text,
            request.app.state.db_path,
            vehicle_number=vehicle_number,
            service_type=service_type,
        )
        records = get_filtered_services(
            vehicle_number=vehicle_number,
            service_type=service_type,
            start_date=date_text,
            end_date=date_text,
            db_path=request.app.state.db_path,
        )
        return {
            "service_date": service_date,
            "total_cost": total,
            "service_count": len(records),
        }

    @application.get(
        "/api/v1/analytics/vehicles/count", response_model=CountResponse
    )
    def vehicle_count(request: Request) -> dict[str, int]:
        vehicles = {
            row["vehicle_number"]
            for row in get_all_services(request.app.state.db_path)
        }
        vehicles.update(
            job["vehicle_number"]
            for job in get_service_jobs(request.app.state.db_path)
        )
        return {"total": len(vehicles)}

    @application.get("/api/v1/jobs", response_model=list[ServiceJob])
    def list_jobs(
        request: Request,
        job_status: ServiceStatus | None = Query(default=None, alias="status"),
    ) -> list[dict[str, Any]]:
        return get_service_jobs(
            request.app.state.db_path,
            status=job_status,
        )

    @application.get("/api/v1/jobs/due", response_model=list[ServiceJob])
    def jobs_due(
        request: Request,
        on: date | None = None,
        vehicle_number: str | None = None,
    ) -> list[dict[str, Any]]:
        due_date = (on or date.today()).isoformat()
        return [
            job
            for job in get_service_jobs(request.app.state.db_path)
            if job["status"] in ACTIVE_JOB_STATUSES
            and job["estimated_completion_date"] == due_date
            and (
                vehicle_number is None
                or job["vehicle_number"] == vehicle_number.strip().upper()
            )
        ]

    @application.get("/api/v1/jobs/overdue", response_model=list[ServiceJob])
    def overdue_jobs(
        request: Request,
        vehicle_number: str | None = None,
    ) -> list[dict[str, Any]]:
        return [
            job
            for job in get_service_jobs(request.app.state.db_path)
            if job["status"] in ACTIVE_JOB_STATUSES
            and job["days_until_completion"] < 0
            and (
                vehicle_number is None
                or job["vehicle_number"] == vehicle_number.strip().upper()
            )
        ]

    @application.get("/api/v1/jobs/{job_id}", response_model=ServiceJob)
    def get_job(
        job_id: Annotated[int, Path(ge=1)], request: Request
    ) -> dict[str, Any]:
        job = get_service_job_by_id(job_id, request.app.state.db_path)
        if job is None:
            raise _not_found("Garage job", job_id)
        return job

    @application.post(
        "/api/v1/jobs",
        response_model=ServiceJob,
        status_code=status.HTTP_201_CREATED,
    )
    def create_job(payload: ServiceJobWrite, request: Request) -> dict[str, Any]:
        values = _job_values(payload)
        try:
            job_id = create_service_job(
                *values[:7],
                db_path=request.app.state.db_path,
                actual_completion_date=values[7],
                final_cost=values[8],
            )
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
            ) from exc
        job = get_service_job_by_id(job_id, request.app.state.db_path)
        if job is None:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="The garage job was created but could not be retrieved.",
            )
        return job

    @application.put("/api/v1/jobs/{job_id}", response_model=ServiceJob)
    def put_job(
        job_id: Annotated[int, Path(ge=1)],
        payload: ServiceJobWrite,
        request: Request,
    ) -> dict[str, Any]:
        database_path: FilePath = request.app.state.db_path
        if get_service_job_by_id(job_id, database_path) is None:
            raise _not_found("Garage job", job_id)
        values = _job_values(payload)
        try:
            updated = update_service_job(
                job_id,
                *values[:7],
                db_path=database_path,
                actual_completion_date=values[7],
                final_cost=values[8],
            )
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
            ) from exc
        if not updated:
            raise _not_found("Garage job", job_id)
        job = get_service_job_by_id(job_id, database_path)
        if job is None:
            raise _not_found("Garage job", job_id)
        return job

    @application.delete(
        "/api/v1/jobs/{job_id}", response_model=DeleteResponse
    )
    def remove_job(
        job_id: Annotated[int, Path(ge=1)], request: Request
    ) -> dict[str, int | bool]:
        if not delete_service_job(job_id, request.app.state.db_path):
            raise _not_found("Garage job", job_id)
        return {"deleted": True, "id": job_id}

    @application.post(
        "/api/v1/demo/seed-services", response_model=SampleDataResponse
    )
    def seed_services(request: Request) -> dict[str, int]:
        return {"inserted": seed_sample_data(request.app.state.db_path)}

    @application.post(
        "/api/v1/demo/seed-jobs", response_model=SampleDataResponse
    )
    def seed_jobs(request: Request) -> dict[str, int]:
        return {"inserted": seed_sample_jobs(request.app.state.db_path)}

    @application.delete(
        "/api/v1/demo/data", response_model=CountResponse
    )
    def clear_demo_data(request: Request) -> dict[str, int]:
        return {"total": clear_all_services(request.app.state.db_path)}

    @application.post("/api/v1/assistant/answer")
    def assistant_answer(
        payload: AssistantRequest, request: Request
    ) -> dict[str, str]:
        answer = answer_question(
            payload.question,
            request.app.state.db_path,
            vehicle_number=payload.vehicle_number,
            service_type=payload.service_type,
            start_date=payload.start_date.isoformat() if payload.start_date else None,
            end_date=payload.end_date.isoformat() if payload.end_date else None,
        )
        return {"answer": answer}

    return application


app = create_app()

