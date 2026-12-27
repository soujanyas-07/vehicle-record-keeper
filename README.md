# Vehicle Service Record Keeper

A local automotive maintenance dashboard for keeping service history, tracking
spend, comparing service categories, and checking when each vehicle was last
serviced. Built with Streamlit, Python, SQLite, Pandas, Plotly, and pytest.

The SQLite file `vehicle.db` is auto-created in the project root when the API
starts and is intentionally excluded from Git. Streamlit accesses all persisted
data through the FastAPI backend; it does not connect to SQLite directly.

## Features

- Add records for common or custom service types with uppercase vehicle
  numbers, date validation, and positive-cost validation.
- Search and filter history by vehicle, service type, text, and date range.
- Edit or safely delete a selected record; export filtered history to CSV.
- Four at-a-glance KPIs, including tied most-common services and their share.
- SQL-grouped service-type costs displayed in a summary table, horizontal bar,
  and donut chart.
- Monthly maintenance spend and a per-vehicle last-service tracker.
- A 12-record, three-vehicle sample dataset and confirmation-protected
  clear-data action.
- A live garage-job tracker for scheduled, in-progress, waiting-for-parts,
  completed, and cancelled work, including workshop, estimated completion,
  estimated cost, actual completion, and final cost.
- Completing a tracked job records its actual work and final bill in service
  history without creating duplicates.
- A local Garage Assistant for questions about vehicles due today/tomorrow,
  overdue or in-progress jobs, service counts, and maintenance spending.
- A versioned FastAPI REST API for service and garage-job CRUD, analytics,
  demo-data controls, and assistant answers.
- Assistant filters for vehicle, service type, and date, plus sample-data and
  confirmation-protected clear controls in the assistant tab.
- Two optional fictional live-job examples to explore the tracker.
- Scroll-reveal chart animations and smooth transitions; motion automatically
  respects the device's reduced-motion setting.

The assistant uses deterministic local queries; it does not send data to an
external AI service. It cannot calculate profit because the app tracks
maintenance expenses but does not record revenue or customer payments.

## Technology

- Python 3.10+
- Streamlit
- FastAPI, Pydantic, Uvicorn, and HTTPX
- SQLite3 (Python standard library)
- Pandas and Plotly
- pytest

## Project structure

```text
.
├── .streamlit/
│   └── config.toml       # Dark slate and amber theme
├── docs/
│   ├── ai-log.md
│   ├── database_design.md
│   ├── requirements.md
│   └── test_cases.md
├── tests/
│   ├── test_assistant.py
│   ├── test_api.py
│   └── test_db.py
├── app.py                # Streamlit interface
├── assistant.py          # Streamlit assistant API client
├── assistant_service.py  # Backend-only assistant query logic
├── api.py                # FastAPI REST backend and SQLite access
├── api_client.py         # Streamlit's HTTP client for the backend
├── db.py                 # SQLite persistence, history, and live-job queries
├── requirements.txt
└── README.md
```

## Setup and run

### Windows PowerShell

```powershell
py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python -m uvicorn api:app --reload
```

In a second PowerShell terminal, activate the same environment and run:

```powershell
.\.venv\Scripts\Activate.ps1
streamlit run app.py
```

If PowerShell blocks activation, run the commands with
`.\.venv\Scripts\python.exe` directly or allow activation for the current user.

### macOS / Linux

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python -m uvicorn api:app --reload
```

In a second terminal, activate the same environment and run:

```bash
source .venv/bin/activate
streamlit run app.py
```

Open the local URL printed by Streamlit. The API runs at
`http://127.0.0.1:8000`, with interactive docs at `/docs`. The API creates
`vehicle.db` on startup. To use a different database file, set
`VEHICLE_DB_PATH` before starting Uvicorn. If the API is hosted elsewhere, set
`VEHICLE_API_URL` to its versioned base URL (for example,
`https://api.example.com/api/v1`) before starting Streamlit.

If the database is empty, open the
**Garage Assistant** tab and load sample service records to explore the charts,
or open **Add Service Record** to enter real history. Filters, sample-data
controls, and the clear-data confirmation are all in the assistant tab.

Example assistant questions:

- “How many vehicles are due today?”
- “Which garage jobs are overdue?”
- “How much did we spend today compared with yesterday?”
- “Show spend by service type.”
- “How many services are recorded?”

If asked about profit, the assistant explains that revenue data is not
available and offers a maintenance-spend comparison instead.

## Run tests

```bash
python -m pytest
```

Database and API tests use pytest's `tmp_path`; they do not create or modify
the project's `vehicle.db`.

## Database schema

The local `vehicle.db` file contains the required `services` table:

| Column | Type | Rule |
| --- | --- | --- |
| `service_id` | INTEGER | Primary key, autoincrement |
| `vehicle_number` | TEXT | Required |
| `service_type` | TEXT | Required |
| `service_date` | TEXT | Required ISO date (`YYYY-MM-DD`) |
| `cost` | REAL | Required; nonnegative check |

Indexes cover `service_type` and `vehicle_number`. The backend owns database
connections and all SQL operations. The Streamlit app uses `api_client.py` to
call the `/api/v1` endpoints. See
[`docs/database_design.md`](docs/database_design.md) for the ER diagram and
feature query details. The separate `service_jobs` table tracks active garage
work without changing the `services` schema. Jobs are entered manually; the
app does not connect to external garages or receive automatic repair-status
updates.

## Git workflow summary

Review changes with `git status`, stage the intended files with `git add`, and
commit only after reviewing the staged diff. Push the branch when ready. No
commits are created as part of this setup.
