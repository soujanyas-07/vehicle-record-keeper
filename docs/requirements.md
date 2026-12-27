# Requirements analysis

## Problem statement

Vehicle owners often cannot recall what maintenance was performed, when it
happened, or how much it cost. Vehicle Service Record Keeper centralizes those
records so owners can review maintenance history, understand spending patterns,
and see each vehicle's latest service at a glance.

## Stakeholders

| Stakeholder | Need |
| --- | --- |
| Vehicle owner | Record services quickly and retrieve a trustworthy history |
| Household or fleet maintainer | Compare vehicles, service frequency, and costs |
| Evaluator / operator | Start the application locally and explore it with sample data |
| Developer | Maintain a small, testable application with a clear data layer |

## Scope

### In scope

- Local Streamlit dashboard backed by a project-root SQLite database.
- Add, search, filter, edit, delete, and CSV-export service records.
- Track active garage work through scheduled, in-progress, waiting-for-parts,
  completed, and cancelled statuses with expected completion dates.
- SQL-backed service, spend, service-type, monthly-spend, and last-service
  summaries.
- A local Garage Assistant for common service-history, due-job, overdue-job,
  job-status, and spending questions. Its filters, sample-data controls, and
  clear-data confirmation are contained in the assistant tab.
- A small, repeatable sample dataset for exploring an empty installation.
- Automated database tests and a manual UI test plan.

### Out of scope

- Accounts, authentication, multi-user synchronization, cloud hosting, and
  external service integrations.
- Automated maintenance recommendations, vehicle specifications, or reminders.
- Tax, invoice, or payment processing. Profit cannot be calculated because
  revenue and customer-payment data are not collected.
- External generative-AI services; assistant answers are derived from local
  database queries and supported question patterns.

## Functional requirements

1. Create `vehicle.db` and the exact `services` table on app startup; index
   service type and vehicle number.
2. Add a service with an uppercase vehicle number, a preset or custom service
   type, a valid ISO date, and a positive UI cost.
3. View records newest first; search and filter by vehicle, type, and date;
   export the current result as CSV.
4. Edit a selected record and delete it only after an explicit confirmation.
5. Show total service count, total spend, most common service(s), and unique
   vehicles.
6. Aggregate cost by service type and show the summary and interactive
   horizontal-bar and donut charts.
7. Show monthly spend and each vehicle's last matching service date and elapsed
   days.
8. Offer a 12-record sample dataset across three vehicles when the database is
   empty, and provide a confirmation-protected clear-data action.
9. Record garage/workshop, work description, drop-off date, estimated
   completion date, and estimated cost for each live job.
10. Record actual completion date and final cost when closing a job, then add
    that completed work to the existing service history exactly once.
11. Answer common questions about jobs due today or tomorrow, overdue and
    in-progress work, service counts, and filtered maintenance spending. The
    assistant must explain that profit is unavailable without income data.
12. Keep assistant-specific vehicle, type, and date filters, sample data
    actions, and safety-confirmed clear controls inside the Garage Assistant
    tab rather than a Garage Controls sidebar.

## Non-functional requirements

- **Data integrity:** SQLite constraints and application validation reject
  incomplete records, invalid dates, and negative costs.
- **Security:** All SQL values are bound parameters; user text is not assembled
  into SQL statements.
- **Reliability:** Database helpers accept an isolated database path for tests.
- **Usability:** Dark automotive palette, clear INR formatting, native
  accessible controls, responsive layout, and helpful empty/error states.
- **Performance:** Local indexed SQLite queries and lightweight aggregations
  provide responsive use for a personal service log.
- **Maintainability:** Keep Streamlit presentation code separate from SQLite
  operations and document the schema and test cases.

## User stories

- As a vehicle owner, I want to record a visit in a few fields so I can keep a
  reliable maintenance history.
- As a vehicle owner, I want to search and filter records so I can find a past
  repair without scanning the whole log.
- As a vehicle owner, I want to see service costs by category and month so I can
  understand maintenance spending.
- As a vehicle owner, I want the latest service date and elapsed days per
  vehicle so I can plan follow-up maintenance.
- As a record keeper, I want to correct an entry or confirm its deletion so
  mistakes can be managed safely.
- As a vehicle owner, I want to track my vehicle while service is underway and
  see whether the garage expects it to be ready by the promised date.
- As a vehicle owner, I want to record the actual completion date and final
  bill so completed work automatically becomes part of my service history.
- As a first-time evaluator, I want sample records so I can explore the
  dashboard before entering real data.
- As a vehicle owner, I want to ask how many vehicles are due or overdue so I
  can quickly understand current garage work.
- As a vehicle owner, I want to compare recorded spending for today and
  yesterday, while being told clearly that profit is unavailable without
  income records.
