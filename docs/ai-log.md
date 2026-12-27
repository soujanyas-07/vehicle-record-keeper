# AI-assisted development log

This log records the prompts and implementation outcomes for Vehicle Service
Record Keeper. Prompt wording is summarized; the original requests supplied
the detailed acceptance criteria.

## Prompt and implementation history

| Phase | Prompt used | Result |
| --- | --- | --- |
| Initial application | Build a production-quality Vehicle Service Record Keeper using Python, Streamlit, SQLite, Pandas, Plotly, and pytest; implement the required dashboard, CRUD controls, analytics, demo data, docs, and tests. | Created the dashboard, SQLite data layer, five service-history features, documentation, and database tests. |
| Requirements audit | Inspect `db.py`, `app.py`, `assistant.py`, `README.md`, and tests against the project requirements without editing; identify missing features, direct database access, and proposed REST endpoints. | Found that Streamlit and the assistant accessed `db.py` directly and that the first draft had no REST API. |
| REST backend | Wrap SQLite operations in FastAPI; preserve existing features and schema; add service/job CRUD, Pydantic validation, and FastAPI/Uvicorn dependencies. | Added the versioned API and request validation without changing the required `services` columns. |
| API-client integration and tests | Follow-up implementation from the API-only data-access requirement: route Streamlit and assistant requests through an API client and cover CRUD/validation with isolated tests. | Added `api_client.py`, moved the UI to HTTP calls, and added API tests using temporary databases. The backend assistant query implementation is kept in `assistant_service.py`; the Streamlit-facing `assistant.py` delegates to the client. |
| Validation edge cases | Reject future service dates, prevent negative elapsed-service days, and make API/UI cost rules consistent; update API tests. | Added future-date validation to create/replace/patch and completed-job actual dates, clamped legacy tracker values to zero or more, and made service costs and completed-job final costs strictly positive in both API and UI paths. |
| Development log | Document the prompts, implementation issues, fixes, and final verification. | This file. |

## AI-generated implementation issues and fixes

| Issue caught | Evidence / impact | Fix or current disposition |
| --- | --- | --- |
| The initial app draft had no REST layer. | Streamlit and the assistant imported database helpers directly, contrary to the API-only data-access requirement. | Added FastAPI endpoints and `api_client.py`; Streamlit now uses HTTP. The UI-facing `assistant.py` calls the client, while the API calls backend-only query logic in `assistant_service.py`. |
| Garage-job creation passed keyword-only values positionally. | The database helper accepts actual completion date and final cost as keyword-only arguments; splatting all job values could fail at runtime. | The API now passes the shared positional fields separately from those keyword-only values. API job-creation and completion tests cover the path. |
| Partial service updates included database-only fields. | Passing the fetched `service_id` into the strict Pydantic replacement model caused valid PATCH requests to fail with an “extra inputs” error. | PATCH now builds the replacement payload from writable service fields only, then overlays the supplied changes. |
| An unset job filter was sent as a query value. | `get_service_jobs()` sent `status=None`; the server received an invalid status and returned 422, preventing the dashboard from rendering. | The API client now omits `None` query parameters. A regression test and Streamlit runtime check cover the no-filter request. |
| A future service date could display a negative elapsed-day count. | A future `last_service_date` made `(today - last_service).days` negative. | The API rejects future service dates with 422 (including PUT/PATCH), completed jobs cannot generate future-dated service records, and the tracker clamps elapsed days to at least zero for legacy rows. |
| API and UI cost rules differed. | The API accepted zero while the add form intended a positive cost; the edit form also allowed zero. | Service cost is now strictly greater than zero in API create/update validation and Streamlit add/edit submissions. A completed job's final cost is also positive because it becomes a service-history cost. |
| Starlette/FastAPI test deprecation warnings remain. | The latest recorded pytest run passed but emitted warnings that Starlette's `TestClient` integration with `httpx` is deprecated and that `HTTP_422_UNPROCESSABLE_ENTITY` is deprecated. | These are dependency-stack warnings, not test failures. They have **not** been suppressed or represented as fixed; keep them visible and revisit when updating the test client/framework compatibility. |

## Final verification checklist

| Requirement | Verification evidence | Status |
| --- | --- | --- |
| 1. Add service record | Streamlit form posts to `POST /api/v1/services`; validates required text, ISO date, and positive cost. API tests cover validation and future dates. | Pass |
| 2. View and manage records | `GET /api/v1/services` supports search and filters; Streamlit provides newest-first history and CSV export. Service records support GET-by-ID, PUT, PATCH, and DELETE with confirmation in the UI. | Pass |
| 3. Total services done | `GET /api/v1/analytics/services/count` returns the SQL `COUNT(*)` KPI. | Pass |
| 4. Most common service type | `GET /api/v1/analytics/services/most-common` uses grouped counts and returns tied leaders with share; empty results are handled. | Pass |
| 5. Service-type total cost | `GET /api/v1/analytics/services/cost-by-type` returns grouped totals used by the summary table, horizontal bar chart, and donut chart. | Pass |
| FastAPI / SQLite separation | Streamlit calls `api_client.py`; SQLite access is in the backend's `db.py` layer. Assistant requests also travel through the API from the Streamlit side. | Pass |
| Full CRUD and validation | Services have list/get/create/replace/partial-update/delete endpoints; garage jobs have list/get/create/update/delete endpoints. Pydantic and database validation cover required fields, dates, and costs. | Pass |
| Virtual environment | Project `.venv` is present; the recorded verification used its Python 3.15.2 interpreter and installed `requirements.txt`. | Pass |
| Automated tests | `python -m pytest -q` in `.venv`: **58 passed**. The run also reported **8 upstream Starlette deprecation warnings** noted above. | Pass with warnings |
| Git history | REST/API, client integration, test, and validation commits are present in the repository history. No commit was created for this log. | Pass |

Relevant commits in the inspected history:

- `63eec08` — `feat(api):add FastAPI backend with CRUD endpoints and validation`
- `2775e87` — `refactor(ui): route Streamlit operations through FastAPI client`
- `c9ff33e` — `test(api): add REST API CRUD tests and update README`
- `01fcffd` — `fix(validation): reject future service dates and align API validation rules`

At log creation, `README.md`, `db.py`, and `tests/test_assistant.py` had
uncommitted changes, and `assistant_service.py` was untracked. This log itself
is also uncommitted; no history was rewritten.
