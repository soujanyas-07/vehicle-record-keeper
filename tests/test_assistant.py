"""Tests for deterministic answers produced from local garage data."""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from assistant_service import answer_question
from db import add_service, create_service_job, init_db


@pytest.fixture
def database(tmp_path):
    """Create an isolated database for one assistant test."""
    path = tmp_path / "assistant.db"
    init_db(path)
    return path


def _add_service(
    database,
    vehicle: str,
    kind: str,
    when: date,
    cost: float,
) -> None:
    add_service(vehicle, kind, when.isoformat(), cost, database)


def _add_job(database, vehicle: str, status: str, due: date) -> None:
    create_service_job(
        vehicle,
        "Scheduled maintenance",
        "Local Auto Care",
        due.isoformat(),
        due.isoformat(),
        status,
        1200,
        database,
    )


def test_due_today_answer_obeys_selected_vehicle(database):
    today = date(2025, 5, 12)
    _add_job(database, "KA01AB1234", "In progress", today)
    _add_job(database, "MH02CD5678", "Scheduled", today)

    answer = answer_question(
        "How many vehicles are due today?",
        database,
        vehicle_number="ka01ab1234",
        today=today,
    )

    assert "1 vehicle(s)" in answer
    assert "KA01AB1234" in answer
    assert "MH02CD5678" not in answer


def test_overdue_and_waiting_job_questions(database):
    overdue_date = date.today() - timedelta(days=5)
    _add_job(database, "KA01AB1234", "Waiting for parts", overdue_date)
    waiting = answer_question("How many jobs are waiting for parts?", database)
    overdue = answer_question("Which garage jobs are overdue?", database)

    assert "1 vehicle(s)" in waiting
    assert "KA01AB1234" in waiting
    assert "overdue job(s)" in overdue


def test_spend_comparison_obeys_vehicle_type_and_date_filters(database):
    today = date(2025, 5, 12)
    yesterday = date(2025, 5, 11)
    _add_service(database, "KA01AB1234", "Oil Change", today, 1200)
    _add_service(database, "KA01AB1234", "Oil Change", yesterday, 800)
    _add_service(database, "KA01AB1234", "Brake Service", today, 300)
    _add_service(database, "MH02CD5678", "Oil Change", today, 5000)

    answer = answer_question(
        "Compare today's spend with yesterday's",
        database,
        vehicle_number="KA01AB1234",
        service_type="Oil Change",
        start_date="2025-05-11",
        end_date="2025-05-12",
        today=today,
    )

    assert "₹1,200.00" in answer
    assert "₹800.00" in answer
    assert "Spend is up ₹400.00 today." in answer
    assert "MH02CD5678" not in answer


def test_spend_outside_selected_date_range_is_zero(database):
    today = date(2025, 5, 12)
    _add_service(database, "KA01AB1234", "Oil Change", today, 1200)

    answer = answer_question(
        "Compare today's spend with yesterday's",
        database,
        start_date="2025-05-13",
        end_date="2025-05-14",
        today=today,
    )

    assert "₹0.00 (0 service(s))" in answer


def test_service_type_spend_question_is_not_treated_as_total_spend(database):
    today = date.today()
    _add_service(database, "KA01AB1234", "Oil Change", today, 1200)
    _add_service(database, "KA01AB1234", "Brake Service", today, 3400)

    answer = answer_question("Show spend by service type", database)

    assert answer.startswith("Spend by service type:")
    assert "Brake Service: ₹3,400.00" in answer
    assert "Oil Change: ₹1,200.00" in answer


def test_generic_compare_question_does_not_assume_today_vs_yesterday(database):
    today = date(2025, 5, 12)
    _add_service(database, "KA01AB1234", "Oil Change", today, 1200)

    answer = answer_question(
        "Compare maintenance spend",
        database,
        today=today,
    )

    assert "selected filters: ₹1,200.00" in answer
    assert "Yesterday" not in answer


def test_profit_question_explains_missing_income_and_offers_spend(database):
    today = date(2025, 5, 12)
    _add_service(database, "KA01AB1234", "Oil Change", today, 1200)
    _add_service(database, "KA01AB1234", "Oil Change", date(2025, 5, 11), 800)

    answer = answer_question(
        "How much profit did we make today compared with yesterday?",
        database,
        today=today,
    )

    assert "does not track income or customer payments" in answer
    assert "Today's recorded maintenance spend: ₹1,200.00" in answer
    assert "Yesterday: ₹800.00" in answer
