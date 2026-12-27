# Database design

## Database and table

- File: `vehicle.db`, created in the project root when `app.py` starts.
- Required history table: `services`, with its original exact columns unchanged.
- Live work table: `service_jobs`, added separately so planned/in-progress work
  does not alter the required history schema.
- Storage: Python's standard-library `sqlite3`; dates are ISO `YYYY-MM-DD`
  text. Database helper methods accept an optional `db_path` for isolated
  testing.

```sql
CREATE TABLE IF NOT EXISTS services (
    service_id INTEGER PRIMARY KEY AUTOINCREMENT,
    vehicle_number TEXT NOT NULL,
    service_type TEXT NOT NULL,
    service_date TEXT NOT NULL,
    cost REAL NOT NULL CHECK (cost >= 0)
);

CREATE INDEX IF NOT EXISTS idx_services_service_type
    ON services (service_type);
CREATE INDEX IF NOT EXISTS idx_services_vehicle_number
    ON services (vehicle_number);
```

`service_id` is the stable record identifier. `vehicle_number`,
`service_type`, `service_date`, and `cost` are required. The database rejects
negative costs; the add-record UI asks for a strictly positive cost.

The live tracker uses this additional table:

```sql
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
);

CREATE INDEX IF NOT EXISTS idx_service_jobs_vehicle_number
    ON service_jobs (vehicle_number);
CREATE INDEX IF NOT EXISTS idx_service_jobs_status
    ON service_jobs (status);
```

Active jobs carry an expected completion date and estimate. Completing a job
requires an actual completion date and final cost; the linked service-history
record is inserted or updated in the same SQLite transaction. Completed jobs
cannot be reopened, preventing an accidental removal of their history entry.
Sample data includes two fictional garage jobs for demonstrating these states.

## Entity relationship

```mermaid
erDiagram
    SERVICES ||--o| SERVICE_JOBS : "completed job links to"
    SERVICES {
        INTEGER service_id PK
        TEXT vehicle_number
        TEXT service_type
        TEXT service_date
        REAL cost
    }
    SERVICE_JOBS {
        INTEGER job_id PK
        TEXT vehicle_number
        TEXT service_description
        TEXT garage_name
        TEXT start_date
        TEXT estimated_completion_date
        TEXT actual_completion_date
        TEXT status
        REAL estimated_cost
        REAL final_cost
        INTEGER service_id FK
    }
```

Vehicle numbers are intentionally stored on each service row; no separate
vehicle table is needed for the single-table record keeper. The vehicle index
supports vehicle history and grouping, while the service-type index supports
category aggregation and filters.

## Parameterized feature queries

All user-supplied values use SQLite placeholders. UI-selected filter lists
create only placeholder slots; values remain bound parameters.

### 1. Add a service

```sql
INSERT INTO services (vehicle_number, service_type, service_date, cost)
VALUES (?, ?, ?, ?);
```

### 2. View and filter service records

Unfiltered history:

```sql
SELECT service_id, vehicle_number, service_type, service_date, cost
FROM services
ORDER BY service_date DESC, service_id DESC;
```

Example filter shape (each optional predicate is added only when selected):

```sql
SELECT service_id, vehicle_number, service_type, service_date, cost
FROM services
WHERE vehicle_number = ?
  AND service_type = ?
  AND service_date >= ?
  AND service_date <= ?
ORDER BY service_date DESC, service_id DESC;
```

Search adds parameterized `LIKE` predicates for vehicle number and service
type. Edit and delete use `UPDATE ... WHERE service_id = ?` and
`DELETE ... WHERE service_id = ?`.

### 3. Total services done

```sql
SELECT COUNT(*) AS total FROM services;
```

### 4. Most common service type (including ties)

```sql
WITH frequencies AS (
    SELECT service_type, COUNT(*) AS service_count
    FROM services
    GROUP BY service_type
)
SELECT service_type, service_count,
       ROUND(service_count * 100.0 / (SELECT COUNT(*) FROM services), 2)
           AS share_percent
FROM frequencies
WHERE service_count = (SELECT MAX(service_count) FROM frequencies)
ORDER BY service_type COLLATE NOCASE;
```

The query returns an empty result for an empty table and returns every
highest-frequency service when there is a tie. `share_percent` is each tied
service's share of all service records.

### 5. Service-type cost summary

```sql
SELECT service_type, COUNT(*) AS service_count, SUM(cost) AS total_cost
FROM services
GROUP BY service_type
ORDER BY total_cost DESC, service_type COLLATE NOCASE;
```

This one SQL aggregation backs the formatted summary, horizontal bar chart, and
donut chart. Optional dashboard filters add parameterized `WHERE` clauses
before grouping.

## Additional dashboard queries

Total spend:

```sql
SELECT COALESCE(SUM(cost), 0) AS total_cost FROM services;
```

Monthly spend:

```sql
SELECT substr(service_date, 1, 7) AS month, SUM(cost) AS total_cost
FROM services
GROUP BY month
ORDER BY month;
```

Latest service date per vehicle:

```sql
SELECT vehicle_number, MAX(service_date) AS last_service_date
FROM services
GROUP BY vehicle_number
ORDER BY vehicle_number COLLATE NOCASE;
```

Elapsed days are calculated from the returned ISO date in Python so that the
result uses the current local date at display time.

Daily maintenance spend (assistant):

```sql
SELECT COALESCE(SUM(cost), 0) AS total_cost
FROM services
WHERE service_date = ?
  AND vehicle_number = ?
  AND service_type = ?;
```

Optional vehicle, service-type, and selected date-range predicates are added
only when supplied, with every value bound as a parameter. The assistant
compares today's and yesterday's sums and counts the matching service rows;
days outside the selected date range report zero for both values.

## Live garage job queries

Create a job with all values bound:

```sql
INSERT INTO service_jobs (
    vehicle_number, service_description, garage_name, start_date,
    estimated_completion_date, status, estimated_cost,
    actual_completion_date, final_cost
)
VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?);
```

Retrieve and filter by status:

```sql
SELECT job_id, vehicle_number, service_description, garage_name, start_date,
       estimated_completion_date, actual_completion_date, status,
       estimated_cost, final_cost, service_id
FROM service_jobs
WHERE status = ?
ORDER BY estimated_completion_date, job_id DESC;
```

Update job status, actual completion, and final cost:

```sql
UPDATE service_jobs
SET status = ?, actual_completion_date = ?, final_cost = ?
WHERE job_id = ?;
```

When the status changes to `Completed`, the application inserts the actual work
as a row in `services`; subsequent edits update that linked row rather than
creating duplicate history.
