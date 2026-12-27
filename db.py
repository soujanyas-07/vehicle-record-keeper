"""SQLite persistence and aggregate queries for vehicle service records."""

from __future__ import annotations

import math
import sqlite3
from contextlib import contextmanager
from datetime import date
from pathlib import Path
from typing import Any, Iterator, Sequence

DEFAULT_DB_PATH = Path(__file__).resolve().with_name("vehicle.db")
JOB_STATUSES = ("Scheduled", "In progress", "Waiting for parts", "Completed", "Cancelled")


@contextmanager
def _connect(db_path: str | Path = DEFAULT_DB_PATH) -> Iterator[sqlite3.Connection]:
    """Open a database connection with dictionary-like rows."""
    connection = sqlite3.connect(str(db_path))
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    try:
        with connection:
            yield connection
    finally:
        connection.close()


def _validate_service(
    vehicle_number: str,
    service_type: str,
    service_date: str,
    cost: float,
) -> tuple[str, str, str, float]:
    """Normalize and validate fields shared by insert and update operations."""
    if not isinstance(vehicle_number, str) or not vehicle_number.strip():
        raise ValueError("Vehicle number cannot be empty.")
    if not isinstance(service_type, str) or not service_type.strip():
        raise ValueError("Service type cannot be empty.")
    if not isinstance(service_date, str):
        raise ValueError("Service date must be a valid ISO date (YYYY-MM-DD).")
    try:
        parsed_date = date.fromisoformat(service_date)
    except ValueError as exc:
        raise ValueError("Service date must be a valid ISO date (YYYY-MM-DD).") from exc
    if parsed_date.isoformat() != service_date:
        raise ValueError("Service date must use ISO format (YYYY-MM-DD).")
    try:
        normalized_cost = float(cost)
    except (TypeError, ValueError) as exc:
        raise ValueError("Cost must be a number greater than or equal to zero.") from exc
    if not math.isfinite(normalized_cost) or normalized_cost < 0:
        raise ValueError("Cost must be a number greater than or equal to zero.")
    return vehicle_number.strip().upper(), service_type.strip(), service_date, normalized_cost


def _where_clause(
    *,
    vehicle_number: str | None = None,
    service_type: str | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
) -> tuple[str, list[str]]:
    """Build a parameterized WHERE clause from optional exact-match filters."""
    conditions: list[str] = []
    parameters: list[str] = []
    if vehicle_number:
        conditions.append("vehicle_number = ?")
        parameters.append(vehicle_number.strip().upper())
    if service_type:
        conditions.append("service_type = ?")
        parameters.append(service_type)
    if start_date:
        conditions.append("service_date >= ?")
        parameters.append(start_date)
    if end_date:
        conditions.append("service_date <= ?")
        parameters.append(end_date)
    return (" WHERE " + " AND ".join(conditions) if conditions else ""), parameters


def init_db(db_path: str | Path = DEFAULT_DB_PATH) -> None:
    """Create service-history and live-job tables and their indexes."""
    with _connect(db_path) as connection:
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS services (
                service_id INTEGER PRIMARY KEY AUTOINCREMENT,
                vehicle_number TEXT NOT NULL,
                service_type TEXT NOT NULL,
                service_date TEXT NOT NULL,
                cost REAL NOT NULL CHECK (cost >= 0)
            )
            """
        )
        connection.execute(
            "CREATE INDEX IF NOT EXISTS idx_services_service_type "
            "ON services (service_type)"
        )
        connection.execute(
            "CREATE INDEX IF NOT EXISTS idx_services_vehicle_number "
            "ON services (vehicle_number)"
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS service_jobs (
                job_id INTEGER PRIMARY KEY AUTOINCREMENT,
                vehicle_number TEXT NOT NULL,
                service_description TEXT NOT NULL,
                garage_name TEXT NOT NULL,
                start_date TEXT NOT NULL,
                estimated_completion_date TEXT NOT NULL,
                actual_completion_date TEXT,
                status TEXT NOT NULL CHECK (
                    status IN (
                        'Scheduled', 'In progress', 'Waiting for parts',
                        'Completed', 'Cancelled'
                    )
                ),
                estimated_cost REAL NOT NULL CHECK (estimated_cost >= 0),
                final_cost REAL CHECK (final_cost IS NULL OR final_cost >= 0),
                service_id INTEGER UNIQUE REFERENCES services(service_id)
                    ON DELETE SET NULL
            )
            """
        )
        connection.execute(
            "CREATE INDEX IF NOT EXISTS idx_service_jobs_vehicle_number "
            "ON service_jobs (vehicle_number)"
        )
        connection.execute(
            "CREATE INDEX IF NOT EXISTS idx_service_jobs_status "
            "ON service_jobs (status)"
        )


def _parse_iso_date(value: str, label: str) -> date:
    """Parse a strict ISO calendar date or raise a field-specific error."""
    if not isinstance(value, str):
        raise ValueError(f"{label} must be a valid date (YYYY-MM-DD).")
    try:
        parsed = date.fromisoformat(value)
    except ValueError as exc:
        raise ValueError(f"{label} must be a valid date (YYYY-MM-DD).") from exc
    if parsed.isoformat() != value:
        raise ValueError(f"{label} must use ISO format (YYYY-MM-DD).")
    return parsed


def _validate_job(
    vehicle_number: str,
    service_description: str,
    garage_name: str,
    start_date: str,
    estimated_completion_date: str,
    status: str,
    estimated_cost: float,
    actual_completion_date: str | None = None,
    final_cost: float | None = None,
) -> tuple[str, str, str, str, str, str, float, str | None, float | None]:
    """Normalize and validate fields for a garage service job."""
    if not isinstance(vehicle_number, str) or not vehicle_number.strip():
        raise ValueError("Vehicle number cannot be empty.")
    if not isinstance(service_description, str) or not service_description.strip():
        raise ValueError("Service/work description cannot be empty.")
    if not isinstance(garage_name, str) or not garage_name.strip():
        raise ValueError("Garage/workshop name cannot be empty.")
    start = _parse_iso_date(start_date, "Start date")
    expected = _parse_iso_date(
        estimated_completion_date, "Estimated completion date"
    )
    if expected < start:
        raise ValueError("Estimated completion date cannot be before the start date.")
    if status not in JOB_STATUSES:
        raise ValueError("Select a valid service job status.")
    try:
        estimate = float(estimated_cost)
    except (TypeError, ValueError) as exc:
        raise ValueError("Estimated cost must be a non-negative number.") from exc
    if not math.isfinite(estimate) or estimate < 0:
        raise ValueError("Estimated cost must be a non-negative number.")
    actual: str | None = None
    final: float | None = None
    if actual_completion_date is not None:
        actual_day = _parse_iso_date(
            actual_completion_date, "Actual completion date"
        )
        if actual_day < start:
            raise ValueError("Actual completion date cannot be before the start date.")
        actual = actual_day.isoformat()
    if final_cost is not None:
        try:
            final = float(final_cost)
        except (TypeError, ValueError) as exc:
            raise ValueError("Final cost must be a non-negative number.") from exc
        if not math.isfinite(final) or final < 0:
            raise ValueError("Final cost must be a non-negative number.")
    if status == "Completed":
        if actual is None:
            raise ValueError("Set the actual completion date before completing a job.")
        if final is None:
            raise ValueError("Enter the final cost before completing a job.")
    elif actual is not None or final is not None:
        raise ValueError("Actual completion date and final cost are for completed jobs.")
    return (
        vehicle_number.strip().upper(),
        service_description.strip(),
        garage_name.strip(),
        start.isoformat(),
        expected.isoformat(),
        status,
        estimate,
        actual,
        final,
    )


def _sync_completed_job(connection: sqlite3.Connection, job_id: int) -> None:
    """Create or update the service-history row for a completed garage job."""
    job = connection.execute(
        """
        SELECT vehicle_number, service_description, actual_completion_date,
               final_cost, service_id
        FROM service_jobs
        WHERE job_id = ?
        """,
        (job_id,),
    ).fetchone()
    if job is None:
        raise ValueError("Service job was not found.")
    if job["service_id"] is not None:
        cursor = connection.execute(
            """
            UPDATE services
            SET vehicle_number = ?, service_type = ?, service_date = ?, cost = ?
            WHERE service_id = ?
            """,
            (
                job["vehicle_number"],
                job["service_description"],
                job["actual_completion_date"],
                job["final_cost"],
                job["service_id"],
            ),
        )
        if cursor.rowcount:
            return
    cursor = connection.execute(
        """
        INSERT INTO services (vehicle_number, service_type, service_date, cost)
        VALUES (?, ?, ?, ?)
        """,
        (
            job["vehicle_number"],
            job["service_description"],
            job["actual_completion_date"],
            job["final_cost"],
        ),
    )
    connection.execute(
        "UPDATE service_jobs SET service_id = ? WHERE job_id = ?",
        (cursor.lastrowid, job_id),
    )


def create_service_job(
    vehicle_number: str,
    service_description: str,
    garage_name: str,
    start_date: str,
    estimated_completion_date: str,
    status: str,
    estimated_cost: float,
    db_path: str | Path = DEFAULT_DB_PATH,
    *,
    actual_completion_date: str | None = None,
    final_cost: float | None = None,
) -> int:
    """Create a garage job and return its ID; completed jobs enter service history."""
    values = _validate_job(
        vehicle_number,
        service_description,
        garage_name,
        start_date,
        estimated_completion_date,
        status,
        estimated_cost,
        actual_completion_date,
        final_cost,
    )
    with _connect(db_path) as connection:
        cursor = connection.execute(
            """
            INSERT INTO service_jobs (
                vehicle_number, service_description, garage_name, start_date,
                estimated_completion_date, status, estimated_cost,
                actual_completion_date, final_cost
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            values,
        )
        job_id = int(cursor.lastrowid)
        if status == "Completed":
            _sync_completed_job(connection, job_id)
        return job_id


def get_service_jobs(
    db_path: str | Path = DEFAULT_DB_PATH,
    *,
    status: str | None = None,
) -> list[dict[str, Any]]:
    """Return garage jobs, active jobs first, with days until the estimate."""
    query = """
        SELECT job_id, vehicle_number, service_description, garage_name, start_date,
               estimated_completion_date, actual_completion_date, status,
               estimated_cost, final_cost, service_id
        FROM service_jobs
    """
    parameters: tuple[str, ...] = ()
    if status is not None:
        if status not in JOB_STATUSES:
            raise ValueError("Select a valid service job status.")
        query += " WHERE status = ?"
        parameters = (status,)
    query += """
        ORDER BY
            CASE status
                WHEN 'In progress' THEN 0
                WHEN 'Waiting for parts' THEN 1
                WHEN 'Scheduled' THEN 2
                WHEN 'Completed' THEN 3
                ELSE 4
            END,
            estimated_completion_date,
            job_id DESC
    """
    with _connect(db_path) as connection:
        rows = connection.execute(query, parameters).fetchall()
    today = date.today()
    jobs = [dict(row) for row in rows]
    for job in jobs:
        due = date.fromisoformat(job["estimated_completion_date"])
        job["days_until_completion"] = (due - today).days
    return jobs


def get_service_job_by_id(
    job_id: int, db_path: str | Path = DEFAULT_DB_PATH
) -> dict[str, Any] | None:
    """Return one garage job by ID, including its days-until-completion value."""
    with _connect(db_path) as connection:
        row = connection.execute(
            """
            SELECT job_id, vehicle_number, service_description, garage_name, start_date,
                   estimated_completion_date, actual_completion_date, status,
                   estimated_cost, final_cost, service_id
            FROM service_jobs
            WHERE job_id = ?
            """,
            (job_id,),
        ).fetchone()
    if row is None:
        return None
    job = dict(row)
    job["days_until_completion"] = (
        date.fromisoformat(job["estimated_completion_date"]) - date.today()
    ).days
    return job


def update_service_job(
    job_id: int,
    vehicle_number: str,
    service_description: str,
    garage_name: str,
    start_date: str,
    estimated_completion_date: str,
    status: str,
    estimated_cost: float,
    db_path: str | Path = DEFAULT_DB_PATH,
    *,
    actual_completion_date: str | None = None,
    final_cost: float | None = None,
) -> bool:
    """Update a job and sync a completed job to history exactly once."""
    values = _validate_job(
        vehicle_number,
        service_description,
        garage_name,
        start_date,
        estimated_completion_date,
        status,
        estimated_cost,
        actual_completion_date,
        final_cost,
    )
    with _connect(db_path) as connection:
        existing = connection.execute(
            "SELECT status FROM service_jobs WHERE job_id = ?", (job_id,)
        ).fetchone()
        if existing is None:
            return False
        if existing["status"] == "Completed" and status != "Completed":
            raise ValueError("Completed service jobs cannot be reopened.")
        connection.execute(
            """
            UPDATE service_jobs
            SET vehicle_number = ?, service_description = ?, garage_name = ?,
                start_date = ?, estimated_completion_date = ?, status = ?,
                estimated_cost = ?, actual_completion_date = ?, final_cost = ?
            WHERE job_id = ?
            """,
            (*values, job_id),
        )
        if status == "Completed":
            _sync_completed_job(connection, job_id)
        return True


def delete_service_job(
    job_id: int, db_path: str | Path = DEFAULT_DB_PATH
) -> bool:
    """Delete one garage job without deleting its linked service-history row."""
    with _connect(db_path) as connection:
        cursor = connection.execute(
            "DELETE FROM service_jobs WHERE job_id = ?", (job_id,)
        )
        return cursor.rowcount > 0


def add_service(
    vehicle_number: str,
    service_type: str,
    service_date: str,
    cost: float,
    db_path: str | Path = DEFAULT_DB_PATH,
) -> int:
    """Validate and insert one service record; return its generated ID."""
    values = _validate_service(vehicle_number, service_type, service_date, cost)
    with _connect(db_path) as connection:
        cursor = connection.execute(
            """
            INSERT INTO services (vehicle_number, service_type, service_date, cost)
            VALUES (?, ?, ?, ?)
            """,
            values,
        )
        return int(cursor.lastrowid)


def get_all_services(db_path: str | Path = DEFAULT_DB_PATH) -> list[dict[str, Any]]:
    """Return every service, newest first."""
    with _connect(db_path) as connection:
        rows = connection.execute(
            """
            SELECT service_id, vehicle_number, service_type, service_date, cost
            FROM services
            ORDER BY service_date DESC, service_id DESC
            """
        ).fetchall()
    return [dict(row) for row in rows]


def get_service_by_id(
    service_id: int, db_path: str | Path = DEFAULT_DB_PATH
) -> dict[str, Any] | None:
    """Return one service record by ID, or ``None`` when it does not exist."""
    with _connect(db_path) as connection:
        row = connection.execute(
            """
            SELECT service_id, vehicle_number, service_type, service_date, cost
            FROM services
            WHERE service_id = ?
            """,
            (service_id,),
        ).fetchone()
    return dict(row) if row is not None else None


def get_filtered_services(
    vehicle_number: str | None = None,
    service_type: str | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    search_query: str | None = None,
    vehicle_numbers: Sequence[str] | None = None,
    service_types: Sequence[str] | None = None,
    db_path: str | Path = DEFAULT_DB_PATH,
) -> list[dict[str, Any]]:
    """Return newest-first services matching the supplied exact and text filters."""
    where, parameters = _where_clause(
        vehicle_number=vehicle_number,
        service_type=service_type,
        start_date=start_date,
        end_date=end_date,
    )
    conditions = [where.removeprefix(" WHERE ")] if where else []
    if search_query and search_query.strip():
        literal_query = search_query.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        conditions.append(
            "(vehicle_number LIKE ? ESCAPE '\\' OR service_type LIKE ? ESCAPE '\\')"
        )
        parameters.extend((f"%{literal_query}%", f"%{literal_query}%"))
    for column, selected in (
        ("vehicle_number", vehicle_numbers),
        ("service_type", service_types),
    ):
        if selected:
            placeholders = ", ".join("?" for _ in selected)
            conditions.append(f"{column} IN ({placeholders})")
            parameters.extend(selected)
    clause = " WHERE " + " AND ".join(conditions) if conditions else ""
    with _connect(db_path) as connection:
        rows = connection.execute(
            """
            SELECT service_id, vehicle_number, service_type, service_date, cost
            FROM services
            """
            + clause
            + " ORDER BY service_date DESC, service_id DESC",
            parameters,
        ).fetchall()
    return [dict(row) for row in rows]


def update_service(
    service_id: int,
    vehicle_number: str,
    service_type: str,
    service_date: str,
    cost: float,
    db_path: str | Path = DEFAULT_DB_PATH,
) -> bool:
    """Update a record and return whether an existing row was changed."""
    values = _validate_service(vehicle_number, service_type, service_date, cost)
    with _connect(db_path) as connection:
        cursor = connection.execute(
            """
            UPDATE services
            SET vehicle_number = ?, service_type = ?, service_date = ?, cost = ?
            WHERE service_id = ?
            """,
            (*values, service_id),
        )
        if cursor.rowcount:
            connection.execute(
                """
                UPDATE service_jobs
                SET vehicle_number = ?, service_description = ?, actual_completion_date = ?,
                    final_cost = ?
                WHERE service_id = ?
                """,
                (values[0], values[1], values[2], values[3], service_id),
            )
        return cursor.rowcount > 0


def delete_service(
    service_id: int, db_path: str | Path = DEFAULT_DB_PATH
) -> bool:
    """Delete one record and return whether an existing row was removed."""
    with _connect(db_path) as connection:
        cursor = connection.execute(
            "DELETE FROM services WHERE service_id = ?", (service_id,)
        )
        return cursor.rowcount > 0


def get_total_services(db_path: str | Path = DEFAULT_DB_PATH) -> int:
    """Return the number of stored service records."""
    with _connect(db_path) as connection:
        row = connection.execute("SELECT COUNT(*) AS total FROM services").fetchone()
    return int(row["total"])


def get_most_common_service(
    db_path: str | Path = DEFAULT_DB_PATH,
) -> list[dict[str, Any]]:
    """Return every tied most-common service type and its count and share."""
    with _connect(db_path) as connection:
        rows = connection.execute(
            """
            WITH frequencies AS (
                SELECT service_type, COUNT(*) AS service_count
                FROM services
                GROUP BY service_type
            )
            SELECT
                service_type,
                service_count,
                ROUND(service_count * 100.0 / (SELECT COUNT(*) FROM services), 2)
                    AS share_percent
            FROM frequencies
            WHERE service_count = (SELECT MAX(service_count) FROM frequencies)
            ORDER BY service_type COLLATE NOCASE
            """
        ).fetchall()
    return [dict(row) for row in rows]


def get_cost_by_service_type(
    db_path: str | Path = DEFAULT_DB_PATH,
    *,
    vehicle_number: str | None = None,
    service_type: str | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
) -> list[dict[str, Any]]:
    """Return SQL-aggregated service counts and costs, optionally filtered."""
    where, parameters = _where_clause(
        vehicle_number=vehicle_number,
        service_type=service_type,
        start_date=start_date,
        end_date=end_date,
    )
    with _connect(db_path) as connection:
        rows = connection.execute(
            """
            SELECT service_type, COUNT(*) AS service_count, SUM(cost) AS total_cost
            FROM services
            """
            + where
            + " GROUP BY service_type ORDER BY total_cost DESC, service_type COLLATE NOCASE",
            parameters,
        ).fetchall()
    return [dict(row) for row in rows]


def get_total_cost(db_path: str | Path = DEFAULT_DB_PATH) -> float:
    """Return total maintenance spend, or zero when no records exist."""
    with _connect(db_path) as connection:
        row = connection.execute(
            "SELECT COALESCE(SUM(cost), 0) AS total_cost FROM services"
        ).fetchone()
    return float(row["total_cost"])


def get_spend_for_date(
    service_date: str,
    db_path: str | Path = DEFAULT_DB_PATH,
    *,
    vehicle_number: str | None = None,
    service_type: str | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
) -> float:
    """Return service costs for one date, respecting optional history filters."""
    _parse_iso_date(service_date, "Service date")
    where, parameters = _where_clause(
        vehicle_number=vehicle_number,
        service_type=service_type,
        start_date=start_date,
        end_date=end_date,
    )
    conditions = [where.removeprefix(" WHERE ")] if where else []
    conditions.append("service_date = ?")
    parameters.append(service_date)
    clause = " WHERE " + " AND ".join(conditions)
    with _connect(db_path) as connection:
        row = connection.execute(
            "SELECT COALESCE(SUM(cost), 0) AS total_cost FROM services" + clause,
            parameters,
        ).fetchone()
    return float(row["total_cost"])


def get_monthly_spend(
    db_path: str | Path = DEFAULT_DB_PATH,
    *,
    vehicle_number: str | None = None,
    service_type: str | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
) -> list[dict[str, Any]]:
    """Return monthly service spend, optionally scoped to dashboard filters."""
    where, parameters = _where_clause(
        vehicle_number=vehicle_number,
        service_type=service_type,
        start_date=start_date,
        end_date=end_date,
    )
    with _connect(db_path) as connection:
        rows = connection.execute(
            """
            SELECT substr(service_date, 1, 7) AS month, SUM(cost) AS total_cost
            FROM services
            """
            + where
            + " GROUP BY month ORDER BY month",
            parameters,
        ).fetchall()
    return [dict(row) for row in rows]


def get_vehicle_last_service(
    db_path: str | Path = DEFAULT_DB_PATH,
    *,
    vehicle_number: str | None = None,
    service_type: str | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
) -> list[dict[str, Any]]:
    """Return each matching vehicle's latest service and elapsed days."""
    where, parameters = _where_clause(
        vehicle_number=vehicle_number,
        service_type=service_type,
        start_date=start_date,
        end_date=end_date,
    )
    with _connect(db_path) as connection:
        rows = connection.execute(
            """
            SELECT vehicle_number, MAX(service_date) AS last_service_date
            FROM services
            """
            + where
            + " GROUP BY vehicle_number ORDER BY vehicle_number COLLATE NOCASE",
            parameters,
        ).fetchall()
    today = date.today()
    result: list[dict[str, Any]] = []
    for row in rows:
        last_service = date.fromisoformat(row["last_service_date"])
        result.append(
            {
                "vehicle_number": row["vehicle_number"],
                "last_service_date": row["last_service_date"],
                "days_since_last_service": max(0, (today - last_service).days),
            }
        )
    return result


def seed_sample_data(db_path: str | Path = DEFAULT_DB_PATH) -> int:
    """Insert 12 example records across three vehicles only when the table is empty."""
    today = date.today()
    samples = [
        ("KA03MN4821", "Oil Change", -330, 2450.00),
        ("KA03MN4821", "Tire Rotation", -275, 900.00),
        ("KA03MN4821", "Brake Service", -210, 6800.00),
        ("KA03MN4821", "Oil Change", -155, 2600.00),
        ("KA03MN4821", "Wheel Alignment", -95, 1800.00),
        ("KA03MN4821", "Oil Change", -28, 2750.00),
        ("MH12PQ7314", "General Service", -300, 5200.00),
        ("MH12PQ7314", "Battery Replacement", -185, 7400.00),
        ("MH12PQ7314", "AC Repair", -120, 3900.00),
        ("MH12PQ7314", "General Service", -42, 5600.00),
        ("TN09RS2058", "Engine Tune-up", -240, 8500.00),
        ("TN09RS2058", "Oil Change", -65, 2950.00),
    ]
    values = [
        (vehicle, kind, date.fromordinal(today.toordinal() + offset).isoformat(), cost)
        for vehicle, kind, offset, cost in samples
    ]
    with _connect(db_path) as connection:
        existing = connection.execute("SELECT COUNT(*) FROM services").fetchone()[0]
        if existing:
            return 0
        connection.executemany(
            """
            INSERT INTO services (vehicle_number, service_type, service_date, cost)
            VALUES (?, ?, ?, ?)
            """,
            values,
        )
        connection.executemany(
            """
            INSERT INTO service_jobs (
                vehicle_number, service_description, garage_name, start_date,
                estimated_completion_date, status, estimated_cost
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    "KA03MN4821",
                    "Engine diagnostics and repair",
                    "City Motors, Bengaluru",
                    date.fromordinal(today.toordinal() - 1).isoformat(),
                    date.fromordinal(today.toordinal() + 4).isoformat(),
                    "In progress",
                    18500.00,
                ),
                (
                    "MH12PQ7314",
                    "AC compressor replacement",
                    "Northside Auto Care, Pune",
                    date.fromordinal(today.toordinal() - 2).isoformat(),
                    date.fromordinal(today.toordinal() + 2).isoformat(),
                    "Waiting for parts",
                    12400.00,
                ),
            ],
        )
    return len(values)


def seed_sample_jobs(db_path: str | Path = DEFAULT_DB_PATH) -> int:
    """Insert two realistic in-progress jobs only when no jobs exist."""
    today = date.today()
    samples = [
        (
            "KA03MN4821",
            "Engine diagnostics and repair",
            "City Motors, Bengaluru",
            date.fromordinal(today.toordinal() - 1).isoformat(),
            date.fromordinal(today.toordinal() + 4).isoformat(),
            "In progress",
            18500.00,
        ),
        (
            "MH12PQ7314",
            "AC compressor replacement",
            "Northside Auto Care, Pune",
            date.fromordinal(today.toordinal() - 2).isoformat(),
            date.fromordinal(today.toordinal() + 2).isoformat(),
            "Waiting for parts",
            12400.00,
        ),
    ]
    with _connect(db_path) as connection:
        existing = connection.execute(
            "SELECT COUNT(*) FROM service_jobs"
        ).fetchone()[0]
        if existing:
            return 0
        connection.executemany(
            """
            INSERT INTO service_jobs (
                vehicle_number, service_description, garage_name, start_date,
                estimated_completion_date, status, estimated_cost
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            samples,
        )
    return len(samples)


def clear_all_services(db_path: str | Path = DEFAULT_DB_PATH) -> int:
    """Delete all service records and return the number of rows removed."""
    with _connect(db_path) as connection:
        connection.execute("DELETE FROM service_jobs")
        cursor = connection.execute("DELETE FROM services")
        return cursor.rowcount
