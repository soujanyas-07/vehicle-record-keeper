"""Local, data-grounded answers for common garage and service questions."""

from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

from db import (
    DEFAULT_DB_PATH,
    get_cost_by_service_type,
    get_filtered_services,
    get_service_jobs,
    get_spend_for_date,
)

ACTIVE_JOB_STATUSES = {"Scheduled", "In progress", "Waiting for parts"}


def _currency(value: float) -> str:
    """Format a cost in the dashboard's default Indian rupee currency."""
    return f"₹{value:,.2f}"


def _service_filters(
    vehicle_number: str | None,
    service_type: str | None,
    start_date: str | None,
    end_date: str | None,
) -> dict[str, str | None]:
    """Build a reusable set of optional service-history filters."""
    return {
        "vehicle_number": vehicle_number,
        "service_type": service_type,
        "start_date": start_date,
        "end_date": end_date,
    }


def _daily_spend(
    target: date,
    *,
    db_path: str | Path,
    vehicle_number: str | None,
    service_type: str | None,
    start_date: str | None,
    end_date: str | None,
) -> tuple[float, int]:
    """Return cost and service count for a day under the active history filters."""
    target_text = target.isoformat()
    if (
        (start_date and target_text < start_date)
        or (end_date and target_text > end_date)
    ):
        return 0.0, 0
    total = get_spend_for_date(
        target_text,
        db_path,
        vehicle_number=vehicle_number,
        service_type=service_type,
        start_date=start_date,
        end_date=end_date,
    )
    records = get_filtered_services(
        start_date=target_text,
        end_date=target_text,
        vehicle_number=vehicle_number,
        service_type=service_type,
        db_path=db_path,
    )
    return total, len(records)


def _spend_comparison(
    today: date,
    *,
    db_path: str | Path,
    vehicle_number: str | None,
    service_type: str | None,
    start_date: str | None,
    end_date: str | None,
) -> str:
    """Compare today's and yesterday's maintenance expenses."""
    yesterday = today - timedelta(days=1)
    today_total, today_count = _daily_spend(
        today,
        db_path=db_path,
        vehicle_number=vehicle_number,
        service_type=service_type,
        start_date=start_date,
        end_date=end_date,
    )
    yesterday_total, yesterday_count = _daily_spend(
        yesterday,
        db_path=db_path,
        vehicle_number=vehicle_number,
        service_type=service_type,
        start_date=start_date,
        end_date=end_date,
    )
    difference = today_total - yesterday_total
    if difference > 0:
        comparison = f"Spend is up {_currency(difference)} today."
    elif difference < 0:
        comparison = f"Spend is down {_currency(abs(difference))} today."
    else:
        comparison = "Spend is unchanged from yesterday."
    if yesterday_total > 0:
        percent = abs(difference) / yesterday_total * 100
        comparison += f" That is a {percent:.1f}% change."
    elif today_total > 0:
        comparison += " There was no recorded spend yesterday to calculate a percentage."
    return (
        f"Today's recorded maintenance spend: {_currency(today_total)} "
        f"({today_count} service(s)). Yesterday: {_currency(yesterday_total)} "
        f"({yesterday_count} service(s)). {comparison}"
    )


def answer_question(
    question: str,
    db_path: str | Path = DEFAULT_DB_PATH,
    *,
    vehicle_number: str | None = None,
    service_type: str | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    today: date | None = None,
) -> str:
    """Answer common service, expense, and garage-job questions from local data."""
    normalized = question.casefold().strip()
    if not normalized:
        return "Ask about garage jobs, service counts, or maintenance spending."
    current_day = today or date.today()
    selected_vehicle = vehicle_number.strip().upper() if vehicle_number else None

    filters = _service_filters(
        selected_vehicle, service_type, start_date, end_date
    )
    services = get_filtered_services(db_path=db_path, **filters)
    jobs = get_service_jobs(db_path)
    if selected_vehicle:
        jobs = [job for job in jobs if job["vehicle_number"] == selected_vehicle]
    active_jobs = [job for job in jobs if job["status"] in ACTIVE_JOB_STATUSES]

    if "profit" in normalized or "profitability" in normalized:
        explanation = (
            "Profit is not available because this app records maintenance costs "
            "but does not track income or customer payments. "
        )
        if "today" in normalized or "yesterday" in normalized:
            return explanation + _spend_comparison(
                current_day,
                db_path=db_path,
                vehicle_number=selected_vehicle,
                service_type=service_type,
                start_date=start_date,
                end_date=end_date,
            )
        return explanation + (
            "I can compare today's and yesterday's recorded maintenance spend instead."
        )

    if "overdue" in normalized or "past due" in normalized or "late" in normalized:
        overdue = [
            job for job in active_jobs if job["days_until_completion"] < 0
        ]
        vehicles = sorted({job["vehicle_number"] for job in overdue})
        if not overdue:
            return "No active garage jobs are past their estimated completion date."
        return (
            f"{len(vehicles)} vehicle(s) have {len(overdue)} overdue job(s): "
            + ", ".join(vehicles)
            + "."
        )

    if any(
        phrase in normalized
        for phrase in ("open job", "active job", "currently in the garage", "in shop")
    ):
        if not active_jobs:
            return "There are no active garage jobs for the selected vehicle."
        vehicles = sorted({job["vehicle_number"] for job in active_jobs})
        return (
            f"{len(vehicles)} vehicle(s) have {len(active_jobs)} active garage "
            f"job(s): "
            + ", ".join(vehicles)
            + "."
        )

    if "waiting for parts" in normalized:
        waiting = [
            job for job in active_jobs if job["status"] == "Waiting for parts"
        ]
        if not waiting:
            return "There are no active jobs waiting for parts."
        vehicles = sorted({job["vehicle_number"] for job in waiting})
        return (
            f"{len(vehicles)} vehicle(s) have {len(waiting)} job(s) waiting for "
            "parts: "
            + ", ".join(vehicles)
            + "."
        )

    due_day: date | None = None
    due_label = ""
    if "today" in normalized and any(
        word in normalized for word in ("due", "ready", "completion", "complete")
    ):
        due_day, due_label = current_day, "today"
    elif "tomorrow" in normalized and any(
        word in normalized for word in ("due", "ready", "completion", "complete")
    ):
        due_day, due_label = current_day + timedelta(days=1), "tomorrow"
    if due_day:
        due_jobs = [
            job
            for job in active_jobs
            if job["estimated_completion_date"] == due_day.isoformat()
        ]
        due_vehicles = sorted({job["vehicle_number"] for job in due_jobs})
        if not due_jobs:
            return f"No active vehicles are due for completion {due_label}."
        descriptions = "; ".join(
            f"{job['vehicle_number']} — {job['service_description']} "
            f"at {job['garage_name']} ({job['status']})"
            for job in due_jobs
        )
        return (
            f"{len(due_vehicles)} vehicle(s) have {len(due_jobs)} active job(s) "
            f"estimated for completion {due_label}: {descriptions}."
        )

    if any(
        phrase in normalized
        for phrase in ("in progress", "ongoing", "being serviced", "under service")
    ):
        in_progress = [
            job for job in active_jobs if job["status"] == "In progress"
        ]
        vehicles = sorted({job["vehicle_number"] for job in in_progress})
        if not in_progress:
            return "There are no garage jobs currently marked In progress."
        return (
            f"{len(vehicles)} vehicle(s) have {len(in_progress)} job(s) marked "
            f"In progress: "
            + ", ".join(vehicles)
            + "."
        )

    if (
        "today" in normalized
        and "yesterday" in normalized
        and any(word in normalized for word in ("spend", "spent", "cost", "expense"))
    ):
        return _spend_comparison(
            current_day,
            db_path=db_path,
            vehicle_number=selected_vehicle,
            service_type=service_type,
            start_date=start_date,
            end_date=end_date,
        )

    if any(
        phrase in normalized
        for phrase in ("by service", "service type", "category")
    ):
        costs = get_cost_by_service_type(
            db_path,
            vehicle_number=selected_vehicle,
            service_type=service_type,
            start_date=start_date,
            end_date=end_date,
        )
        if not costs:
            return "No completed service expenses match the selected filters."
        return "Spend by service type: " + "; ".join(
            f"{row['service_type']}: {_currency(float(row['total_cost']))}"
            for row in costs
        ) + "."

    if any(word in normalized for word in ("spend", "spent", "cost", "expense")):
        target_day: date | None = None
        label = ""
        if "today" in normalized:
            target_day, label = current_day, "today"
        elif "yesterday" in normalized:
            target_day, label = current_day - timedelta(days=1), "yesterday"
        if target_day:
            total, count = _daily_spend(
                target_day,
                db_path=db_path,
                vehicle_number=selected_vehicle,
                service_type=service_type,
                start_date=start_date,
                end_date=end_date,
            )
            return (
                f"Recorded maintenance spend {label}: {_currency(total)} "
                f"across {count} service(s)."
            )
        total_spend = sum(float(service["cost"]) for service in services)
        return (
            f"Recorded maintenance spend for the selected filters: "
            f"{_currency(total_spend)} across {len(services)} service(s)."
        )

    if any(word in normalized for word in ("due", "ready", "completion")) and (
        "week" in normalized or "next 7" in normalized
    ):
        due_through = current_day + timedelta(days=6)
        due_jobs = [
            job
            for job in active_jobs
            if current_day.isoformat()
            <= job["estimated_completion_date"]
            <= due_through.isoformat()
        ]
        due_vehicles = sorted({job["vehicle_number"] for job in due_jobs})
        if not due_jobs:
            return "No active jobs are estimated to finish in the next 7 days."
        return (
            f"{len(due_vehicles)} vehicle(s) have {len(due_jobs)} active job(s) "
            f"estimated to finish in the next 7 days."
        )

    if "service" in normalized and any(
        word in normalized for word in ("how many", "count", "number")
    ):
        return f"{len(services)} service record(s) match the selected filters."

    if "vehicle" in normalized and any(
        word in normalized for word in ("how many", "count", "number", "tracked")
    ):
        vehicles = {service["vehicle_number"] for service in services}
        vehicles.update(job["vehicle_number"] for job in jobs)
        return f"{len(vehicles)} unique vehicle(s) match the selected filters."

    if any(
        phrase in normalized
        for phrase in ("help", "what can you", "what questions", "examples")
    ):
        return (
            "Try asking: “How many vehicles are due today?”, “Which jobs are "
            "overdue?”, “How many jobs are waiting for parts?”, “How much did we "
            "spend today compared with yesterday?”, "
            "“How many services are recorded?”, or “Show spend by service type.”"
        )

    return (
        "I can answer questions about jobs due today or tomorrow, overdue, "
        "in-progress, or waiting-for-parts work, service counts, and maintenance spend. I only use "
        "the records stored in this app. Profit needs income data, which is not "
        "currently tracked."
    )
