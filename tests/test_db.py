"""Database-layer tests using isolated temporary SQLite files."""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta

import pytest

from db import (
    JOB_STATUSES,
    add_service,
    clear_all_services,
    create_service_job,
    delete_service,
    get_all_services,
    get_cost_by_service_type,
    get_filtered_services,
    get_monthly_spend,
    get_most_common_service,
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


@pytest.fixture
def database(tmp_path):
    """Initialize a private database for one test."""
    path = tmp_path / "test_vehicle.db"
    init_db(path)
    return path


def _add(
    path,
    vehicle: str = "KA01AB1234",
    kind: str = "Oil Change",
    when: date | None = None,
    cost: float = 1000.0,
) -> int:
    """Add a convenient test service using a deterministic ISO date."""
    return add_service(
        vehicle,
        kind,
        (when or date(2025, 1, 10)).isoformat(),
        cost,
        path,
    )


def test_init_db_creates_exact_schema_and_indexes(database):
    with sqlite3.connect(database) as connection:
        columns = connection.execute("PRAGMA table_info(services)").fetchall()
        indexes = {
            row[1] for row in connection.execute("PRAGMA index_list(services)")
        }
    assert [column[1] for column in columns] == [
        "service_id",
        "vehicle_number",
        "service_type",
        "service_date",
        "cost",
    ]
    assert columns[0][5] == 1
    assert columns[1][3] == columns[2][3] == columns[3][3] == columns[4][3] == 1
    assert {"idx_services_service_type", "idx_services_vehicle_number"} <= indexes
    with sqlite3.connect(database) as connection:
        job_columns = {
            column[1] for column in connection.execute("PRAGMA table_info(service_jobs)")
        }
    assert {
        "job_id",
        "vehicle_number",
        "service_description",
        "garage_name",
        "start_date",
        "estimated_completion_date",
        "actual_completion_date",
        "status",
        "estimated_cost",
        "final_cost",
        "service_id",
    } == job_columns


def test_init_db_is_idempotent(database):
    init_db(database)
    assert get_total_services(database) == 0


def test_add_service_normalizes_vehicle_and_returns_id(database):
    record_id = _add(database, vehicle="  ka01ab1234  ")
    assert record_id == 1
    assert get_all_services(database)[0]["vehicle_number"] == "KA01AB1234"


@pytest.mark.parametrize(
    ("vehicle", "kind", "when", "cost", "message"),
    [
        ("", "Oil Change", "2025-01-10", 100, "Vehicle number"),
        ("KA01", " ", "2025-01-10", 100, "Service type"),
        ("KA01", "Oil Change", "10/01/2025", 100, "ISO"),
        ("KA01", "Oil Change", "2025-02-30", 100, "valid ISO date"),
        ("KA01", "Oil Change", "2025-01-10", -0.01, "greater than or equal to zero"),
    ],
)
def test_add_service_rejects_invalid_values(database, vehicle, kind, when, cost, message):
    with pytest.raises(ValueError, match=message):
        add_service(vehicle, kind, when, cost, database)
    assert get_total_services(database) == 0


def test_zero_cost_is_supported_by_nonnegative_database_constraint(database):
    _add(database, cost=0)
    assert get_total_cost(database) == 0


def test_get_all_services_sorts_newest_first(database):
    _add(database, when=date(2025, 1, 1))
    _add(database, when=date(2025, 3, 1))
    _add(database, when=date(2025, 3, 1))
    records = get_all_services(database)
    assert [row["service_id"] for row in records] == [3, 2, 1]


def test_filter_services_by_vehicle_type_dates_and_search(database):
    _add(database, vehicle="KA01AB1234", kind="Oil Change", when=date(2025, 1, 10))
    _add(database, vehicle="MH02CD5678", kind="Brake Service", when=date(2025, 2, 10))
    _add(database, vehicle="KA01AB1234", kind="Brake Service", when=date(2025, 3, 10))

    filtered = get_filtered_services(
        vehicle_number="KA01AB1234",
        service_type="Brake Service",
        start_date="2025-03-01",
        end_date="2025-03-31",
        db_path=database,
    )
    assert len(filtered) == 1
    assert filtered[0]["service_date"] == "2025-03-10"
    assert len(get_filtered_services(search_query="ka01ab", db_path=database)) == 2
    assert len(
        get_filtered_services(
            vehicle_numbers=["MH02CD5678"],
            service_types=["Brake Service"],
            db_path=database,
        )
    ) == 1


def test_search_treats_sql_wildcards_as_literal_text(database):
    _add(database, vehicle="KA%01AB")
    _add(database, vehicle="KA9001AB")
    assert len(get_filtered_services(search_query="%", db_path=database)) == 1


def test_update_service_changes_fields_and_reports_missing_id(database):
    record_id = _add(database)
    changed = update_service(
        record_id, "mh02cd5678", "Brake Service", "2025-04-12", 2500, database
    )
    assert changed is True
    record = get_all_services(database)[0]
    assert record["vehicle_number"] == "MH02CD5678"
    assert record["service_type"] == "Brake Service"
    assert record["service_date"] == "2025-04-12"
    assert record["cost"] == 2500
    assert update_service(999, "MH02", "Oil Change", "2025-04-12", 1, database) is False


def test_update_service_validates_fields(database):
    record_id = _add(database)
    with pytest.raises(ValueError, match="greater than or equal to zero"):
        update_service(record_id, "KA01", "Oil Change", "2025-01-10", -1, database)
    assert get_all_services(database)[0]["cost"] == 1000


def test_delete_service_only_removes_existing_record(database):
    record_id = _add(database)
    assert delete_service(record_id, database) is True
    assert delete_service(record_id, database) is False
    assert get_total_services(database) == 0


def test_total_services_and_total_cost_handle_empty_and_populated_database(database):
    assert get_total_services(database) == 0
    assert get_total_cost(database) == 0
    _add(database, cost=1250.25)
    _add(database, kind="Brake Service", cost=2000)
    assert get_total_services(database) == 2
    assert get_total_cost(database) == pytest.approx(3250.25)


def test_spend_for_date_respects_service_filters_and_validates_date(database):
    _add(database, vehicle="KA01AB1234", kind="Oil Change", when=date(2025, 1, 10), cost=100)
    _add(database, vehicle="KA01AB1234", kind="Brake Service", when=date(2025, 1, 10), cost=200)
    _add(database, vehicle="MH02CD5678", kind="Oil Change", when=date(2025, 1, 10), cost=500)
    _add(database, vehicle="KA01AB1234", kind="Oil Change", when=date(2025, 1, 9), cost=900)

    assert get_spend_for_date("2025-01-10", database) == 800
    assert get_spend_for_date(
        "2025-01-10",
        database,
        vehicle_number="KA01AB1234",
        service_type="Oil Change",
    ) == 100
    assert get_spend_for_date(
        "2025-01-10",
        database,
        start_date="2025-01-11",
    ) == 0
    with pytest.raises(ValueError, match="valid date"):
        get_spend_for_date("2025-02-30", database)


def test_most_common_service_returns_all_ties_and_percentage(database):
    assert get_most_common_service(database) == []
    _add(database, kind="Oil Change")
    _add(database, kind="Brake Service")
    _add(database, kind="Oil Change")
    _add(database, kind="Brake Service")
    common = get_most_common_service(database)
    assert [row["service_type"] for row in common] == ["Brake Service", "Oil Change"]
    assert all(row["service_count"] == 2 for row in common)
    assert all(row["share_percent"] == 50.0 for row in common)


def test_cost_aggregation_by_service_type_and_filters(database):
    _add(database, kind="Oil Change", cost=100)
    _add(database, kind="Oil Change", cost=300)
    _add(database, kind="Brake Service", cost=800)
    totals = get_cost_by_service_type(database)
    assert totals == [
        {"service_type": "Brake Service", "service_count": 1, "total_cost": 800.0},
        {"service_type": "Oil Change", "service_count": 2, "total_cost": 400.0},
    ]
    scoped = get_cost_by_service_type(database, service_type="Oil Change")
    assert len(scoped) == 1
    assert scoped[0]["total_cost"] == 400


def test_monthly_spend_groups_by_iso_month(database):
    _add(database, when=date(2025, 1, 2), cost=100)
    _add(database, when=date(2025, 1, 28), cost=250)
    _add(database, when=date(2025, 2, 1), cost=400)
    assert get_monthly_spend(database) == [
        {"month": "2025-01", "total_cost": 350.0},
        {"month": "2025-02", "total_cost": 400.0},
    ]


def test_vehicle_last_service_uses_latest_matching_date(database):
    _add(database, vehicle="KA01AB1234", when=date.today() - timedelta(days=30))
    _add(database, vehicle="KA01AB1234", when=date.today() - timedelta(days=4))
    _add(database, vehicle="MH02CD5678", when=date.today() - timedelta(days=12))
    tracker = get_vehicle_last_service(database)
    assert tracker[0] == {
        "vehicle_number": "KA01AB1234",
        "last_service_date": (date.today() - timedelta(days=4)).isoformat(),
        "days_since_last_service": 4,
    }
    assert tracker[1]["days_since_last_service"] == 12


def test_sample_data_seeds_once_and_clear_returns_deleted_count(database):
    assert seed_sample_data(database) == 12
    assert get_total_services(database) == 12
    assert len({row["vehicle_number"] for row in get_all_services(database)}) == 3
    assert len(get_service_jobs(database)) == 2
    assert seed_sample_data(database) == 0
    assert clear_all_services(database) == 12
    assert get_total_services(database) == 0
    assert get_service_jobs(database) == []


def test_create_service_job_normalizes_vehicle_and_tracks_due_date(database):
    start = date.today()
    expected = start + timedelta(days=5)
    job_id = create_service_job(
        " ka03mn4821 ",
        "Engine diagnostics",
        "City Motors",
        start.isoformat(),
        expected.isoformat(),
        "In progress",
        18000,
        database,
    )
    job = get_service_jobs(database)[0]
    assert job["job_id"] == job_id
    assert job["vehicle_number"] == "KA03MN4821"
    assert job["status"] == "In progress"
    assert job["days_until_completion"] == 5
    assert job["service_id"] is None
    assert get_total_services(database) == 0


@pytest.mark.parametrize(
    ("vehicle", "description", "garage", "start", "expected", "status", "estimate"),
    [
        ("", "Repair", "Garage", "2025-01-01", "2025-01-02", "Scheduled", 100),
        ("KA01", "", "Garage", "2025-01-01", "2025-01-02", "Scheduled", 100),
        ("KA01", "Repair", "", "2025-01-01", "2025-01-02", "Scheduled", 100),
        ("KA01", "Repair", "Garage", "2025-01-01", "2024-12-31", "Scheduled", 100),
        ("KA01", "Repair", "Garage", "2025-01-01", "2025-01-02", "Unknown", 100),
        ("KA01", "Repair", "Garage", "2025-01-01", "2025-01-02", "Scheduled", -1),
    ],
)
def test_create_service_job_rejects_invalid_fields(
    database, vehicle, description, garage, start, expected, status, estimate
):
    with pytest.raises(ValueError):
        create_service_job(
            vehicle,
            description,
            garage,
            start,
            expected,
            status,
            estimate,
            database,
        )
    assert get_service_jobs(database) == []


def test_create_job_completed_requires_actual_date_and_final_cost(database):
    today = date.today().isoformat()
    with pytest.raises(ValueError, match="actual completion date"):
        create_service_job(
            "KA01",
            "Repair",
            "Garage",
            today,
            today,
            "Completed",
            100,
            database,
        )
    with pytest.raises(ValueError, match="final cost"):
        create_service_job(
            "KA01",
            "Repair",
            "Garage",
            today,
            today,
            "Completed",
            100,
            database,
            actual_completion_date=today,
        )


def test_completing_job_adds_and_updates_service_history_once(database):
    start = date.today() - timedelta(days=2)
    expected = date.today() + timedelta(days=3)
    job_id = create_service_job(
        "KA03MN4821",
        "Engine diagnostics and repair",
        "City Motors",
        start.isoformat(),
        expected.isoformat(),
        "In progress",
        18500,
        database,
    )
    assert update_service_job(
        job_id,
        "KA03MN4821",
        "Engine diagnostics and repair",
        "City Motors",
        start.isoformat(),
        expected.isoformat(),
        "Completed",
        18500,
        database,
        actual_completion_date=date.today().isoformat(),
        final_cost=19200,
    )
    assert get_total_services(database) == 1
    completed_service = get_all_services(database)[0]
    assert completed_service["service_type"] == "Engine diagnostics and repair"
    assert completed_service["cost"] == 19200
    assert get_service_jobs(database)[0]["service_id"] == completed_service["service_id"]

    update_service_job(
        job_id,
        "KA03MN1234",
        "Engine diagnostics and repair",
        "City Motors",
        start.isoformat(),
        expected.isoformat(),
        "Completed",
        18500,
        database,
        actual_completion_date=date.today().isoformat(),
        final_cost=19500,
    )
    assert get_total_services(database) == 1
    assert get_all_services(database)[0]["vehicle_number"] == "KA03MN1234"
    assert get_all_services(database)[0]["cost"] == 19500


def test_completed_job_cannot_be_reopened(database):
    today = date.today()
    job_id = create_service_job(
        "KA01",
        "Repair",
        "Garage",
        today.isoformat(),
        today.isoformat(),
        "Completed",
        100,
        database,
        actual_completion_date=today.isoformat(),
        final_cost=120,
    )
    with pytest.raises(ValueError, match="cannot be reopened"):
        update_service_job(
            job_id,
            "KA01",
            "Repair",
            "Garage",
            today.isoformat(),
            today.isoformat(),
            "In progress",
            100,
            database,
        )
    assert get_total_services(database) == 1


def test_cancelled_or_waiting_job_does_not_enter_service_history(database):
    today = date.today()
    job_id = create_service_job(
        "KA01",
        "Parts replacement",
        "Garage",
        today.isoformat(),
        (today + timedelta(days=4)).isoformat(),
        "Waiting for parts",
        3500,
        database,
    )
    assert get_service_jobs(database, status="Waiting for parts")[0]["job_id"] == job_id
    assert get_service_jobs(database, status="Cancelled") == []
    assert JOB_STATUSES == (
        "Scheduled",
        "In progress",
        "Waiting for parts",
        "Completed",
        "Cancelled",
    )
    assert get_total_services(database) == 0


def test_service_history_edits_sync_completed_job(database):
    today = date.today()
    job_id = create_service_job(
        "KA01",
        "Repair",
        "Garage",
        today.isoformat(),
        today.isoformat(),
        "Completed",
        100,
        database,
        actual_completion_date=today.isoformat(),
        final_cost=120,
    )
    service_id = get_service_jobs(database)[0]["service_id"]
    update_service(service_id, "MH02", "Brake repair", today.isoformat(), 300, database)
    job = next(job for job in get_service_jobs(database) if job["job_id"] == job_id)
    assert job["vehicle_number"] == "MH02"
    assert job["service_description"] == "Brake repair"
    assert job["final_cost"] == 300


def test_sample_live_jobs_are_repeatable(database):
    assert seed_sample_jobs(database) == 2
    assert seed_sample_jobs(database) == 0
    jobs = get_service_jobs(database)
    assert {job["status"] for job in jobs} == {"In progress", "Waiting for parts"}
    assert {job["vehicle_number"] for job in jobs} == {
        "KA03MN4821",
        "MH12PQ7314",
    }
