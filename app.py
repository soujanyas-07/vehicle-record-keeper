"""Automotive service-history dashboard powered by Streamlit and the REST API."""

from __future__ import annotations

import html
from datetime import date
from typing import Any

import pandas as pd
import plotly.express as px
import streamlit as st

from assistant import answer_question
from api_client import (
    APIClientError,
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
    get_total_cost,
    get_total_services,
    get_vehicle_last_service,
    seed_sample_data,
    seed_sample_jobs,
    update_service,
    update_service_job,
)

CURRENCY_SYMBOL = "₹"
SERVICE_TYPES = [
    "Oil Change",
    "Tire Rotation",
    "Brake Service",
    "Battery Replacement",
    "General Service",
    "AC Repair",
    "Wheel Alignment",
    "Engine Tune-up",
]
CUSTOM_SERVICE = "Other (Custom)"

st.set_page_config(
    page_title="Vehicle Service Record Keeper",
    page_icon=":material/directions_car:",
    layout="wide",
)

st.html(
    """
    <style>
    @keyframes garage-chart-open {
      from {
        clip-path: inset(0 100% 0 0 round 12px);
        opacity: 0.35;
        transform: translateY(12px);
      }
      to {
        clip-path: inset(0 0 0 0 round 12px);
        opacity: 1;
        transform: translateY(0);
      }
    }
    @keyframes garage-chart-scroll-reveal {
      from { clip-path: inset(0 100% 0 0 round 12px); }
      to { clip-path: inset(0 0 0 0 round 12px); }
    }
    .st-key-service-cost-bars,
    .st-key-service-cost-donut,
    .st-key-monthly-spend-chart {
      animation: garage-chart-open 1.2s cubic-bezier(0.22, 1, 0.36, 1) both;
    }
    @supports (animation-timeline: view()) {
      .st-key-scroll-service-cost-bars,
      .st-key-scroll-service-cost-donut,
      .st-key-scroll-monthly-spend-chart {
        animation: garage-chart-scroll-reveal linear both;
        animation-timeline: view(block);
        animation-range: entry 0% entry 100%;
      }
    }
    @media (prefers-reduced-motion: reduce) {
      .st-key-service-cost-bars,
      .st-key-service-cost-donut,
      .st-key-monthly-spend-chart,
      .st-key-scroll-service-cost-bars,
      .st-key-scroll-service-cost-donut,
      .st-key-scroll-monthly-spend-chart {
        animation: none !important;
        clip-path: none;
        opacity: 1;
        transform: none;
      }
    }
    </style>
    """
)


def _currency(value: float) -> str:
    """Format a numeric value using the configured currency symbol."""
    return f"{CURRENCY_SYMBOL}{value:,.2f}"


def _service_frame(records: list[dict[str, Any]]) -> pd.DataFrame:
    """Convert database rows to display-ready data with native date values."""
    frame = pd.DataFrame(records)
    if not frame.empty:
        frame["service_date"] = pd.to_datetime(frame["service_date"]).dt.date
    return frame


def _date_value(value: date | None) -> str | None:
    """Convert an optional widget date to an ISO string for SQL filters."""
    return value.isoformat() if value else None


def _service_type_input(
    prefix: str,
    current_value: str | None = None,
) -> tuple[str, str]:
    """Render a preset service selector and its custom-value companion."""
    options = list(SERVICE_TYPES)
    if current_value and current_value not in options:
        options.append(current_value)
    options.append(CUSTOM_SERVICE)
    selected_default = current_value if current_value in options else SERVICE_TYPES[0]
    selected = st.selectbox(
        "Service type",
        options,
        index=options.index(selected_default),
        key=f"{prefix}_service_type",
    )
    custom = st.text_input(
        "Custom service type",
        placeholder="Enter a service name when using Other (Custom)",
        key=f"{prefix}_custom_type",
    )
    return selected, custom


def _resolve_service_type(selected: str, custom: str) -> str:
    """Resolve the custom dropdown choice, raising a user-facing validation error."""
    if selected == CUSTOM_SERVICE:
        if not custom.strip():
            raise ValueError("Enter a name for the custom service type.")
        return custom.strip()
    return selected


def _render_hero(vehicle_count: int, last_service: str) -> None:
    """Render the requested compact automotive hero banner."""
    safe_date = html.escape(last_service)
    st.markdown(
        f"""
        <section role="banner" aria-label="Vehicle service dashboard"
          style="padding:1.45rem 1.7rem; margin:.25rem 0 1.15rem; border-radius:18px;
          background:linear-gradient(115deg,#17212c 0%,#202b37 58%,#352719 100%);
          border:1px solid #33404d;">
          <div style="display:flex;justify-content:space-between;align-items:center;
            gap:1rem;flex-wrap:wrap;">
            <div>
              <div style="font-size:.72rem;letter-spacing:.16em;text-transform:uppercase;
                color:#F59E0B;font-weight:700;">Your maintenance command center</div>
              <h1 style="margin:.35rem 0 .25rem;color:#f3f6f9;font-size:1.8rem;
                line-height:1.2;">Vehicle Service Record Keeper</h1>
              <div style="color:#aeb9c4;font-size:.96rem;">
                Every service, every rupee, one clear road ahead.
              </div>
            </div>
            <div aria-label="{vehicle_count} vehicles tracked; latest service {safe_date}"
              style="padding:.72rem 1rem;border:1px solid #4b5661;border-radius:12px;
              background:#101820;color:#dce3e9;font-size:.86rem;">
              <span style="color:#F59E0B;font-weight:700;">{vehicle_count}</span>
              vehicles tracked
              <span style="color:#72808d;padding:0 .45rem;">•</span>
              Latest service <strong>{safe_date}</strong>
            </div>
          </div>
        </section>
        """,
        unsafe_allow_html=True,
    )


def _render_kpi(label: str, value: str, detail: str) -> None:
    """Render one consistent, accessible KPI card."""
    safe_label, safe_value, safe_detail = (
        html.escape(label),
        html.escape(value),
        html.escape(detail),
    )
    st.markdown(
        f"""
        <article role="group" aria-label="{safe_label}: {safe_value}. {safe_detail}"
          style="min-height:112px;padding:1rem 1.05rem;border-radius:14px;
          background:#151c24;border:1px solid #283440;">
          <div style="color:#aab6c2;font-size:.78rem;font-weight:600;
            letter-spacing:.04em;">{safe_label}</div>
          <div style="color:#f4f6f8;font-size:1.35rem;font-weight:750;
            margin:.45rem 0 .22rem;line-height:1.2;">{safe_value}</div>
          <div style="color:#8795a2;font-size:.75rem;">{safe_detail}</div>
        </article>
        """,
        unsafe_allow_html=True,
    )


def _format_table(frame: pd.DataFrame) -> None:
    """Display service rows with native currency, date, and ID formatting."""
    st.dataframe(
        frame,
        column_config={
            "service_id": st.column_config.NumberColumn("Record ID", format="%d"),
            "vehicle_number": st.column_config.TextColumn("Vehicle number"),
            "service_type": st.column_config.TextColumn("Service type"),
            "service_date": st.column_config.DateColumn(
                "Service date", format="MMM DD, YYYY"
            ),
            "cost": st.column_config.NumberColumn(
                "Cost", format=f"{CURRENCY_SYMBOL}%.2f"
            ),
        },
        hide_index=True,
        alt="Vehicle service records with dates and maintenance costs",
    )


def _clear_data() -> None:
    """Clear records after the assistant-tab confirmation has been checked."""
    removed = clear_all_services()
    st.session_state["confirm_clear_data"] = False
    st.session_state["assistant_vehicle"] = "All vehicles"
    st.session_state["assistant_service_type"] = "All service types"
    st.session_state["assistant_start_date"] = None
    st.session_state["assistant_end_date"] = None
    st.session_state["history_filters"] = {
        "search": "",
        "vehicles": [],
        "types": [],
        "start": None,
        "end": None,
    }
    st.session_state["history_search"] = ""
    st.session_state["history_vehicle_filter"] = []
    st.session_state["history_type_filter"] = []
    st.session_state["history_start"] = None
    st.session_state["history_end"] = None
    st.session_state["analytics_chat_messages"] = []
    st.toast(f"Cleared {removed} service record(s).", icon=":material/delete:")


def _plotly_layout(figure: Any, *, height: int = 330) -> Any:
    """Apply the dashboard's dark, low-chrome Plotly presentation."""
    figure.update_layout(
        template="plotly_dark",
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font={"color": "#d8e0e7"},
        margin={"l": 12, "r": 16, "t": 18, "b": 12},
        height=height,
        legend={"orientation": "h", "yanchor": "bottom", "y": -0.15},
        transition={"duration": 700, "easing": "cubic-in-out"},
    )
    return figure


def _render_overview(filters: dict[str, Any], records: list[dict[str, Any]]) -> None:
    """Render headline metrics, analytics, trend, and maintenance tracker."""
    count = get_total_services()
    total_cost = get_total_cost()
    vehicles = {row["vehicle_number"] for row in records}
    vehicles.update(job["vehicle_number"] for job in get_service_jobs())
    latest = max(
        (row["service_date"] for row in records),
        default="No services recorded",
    )
    common = get_most_common_service()
    common_name = " / ".join(row["service_type"] for row in common) if common else "—"
    common_count = common[0]["service_count"] if common else 0
    common_share = common[0]["share_percent"] if common else 0.0

    _render_hero(len(vehicles), latest)
    kpi_columns = st.columns(4, gap="small")
    kpis = [
        ("Total services done", f"{count:,}", "All recorded maintenance visits"),
        ("Total maintenance spend", _currency(total_cost), "Lifetime recorded spend"),
        (
            "Most common service",
            common_name,
            f"{common_count} records · {common_share:.1f}% share",
        ),
        ("Unique vehicles tracked", f"{len(vehicles):,}", "Distinct vehicle numbers"),
    ]
    for column, (label, value, detail) in zip(kpi_columns, kpis):
        with column:
            _render_kpi(label, value, detail)

    has_date_error = (
        filters["start_date"]
        and filters["end_date"]
        and filters["start_date"] > filters["end_date"]
    )
    if has_date_error:
        st.warning("The selected start date is after the end date.")
    if count == 0:
        with st.container(border=True):
            st.subheader("Your service history starts here")
            st.write(
                "Add your first maintenance visit, or load a small sample garage "
                "from the Garage Assistant tab to explore the dashboard and charts."
            )
        return

    st.subheader("Service type-wise total cost")
    st.caption("The charts animate on load and reveal as you scroll.")
    cost_rows = get_cost_by_service_type(
        vehicle_number=filters["vehicle_number"],
        service_type=filters["service_type"],
        start_date=filters["start_date"],
        end_date=filters["end_date"],
    )
    if not cost_rows:
        st.info("No services match the current quick filters.")
    else:
        cost_frame = pd.DataFrame(cost_rows)
        cost_frame["total_cost"] = cost_frame["total_cost"].astype(float)
        ordered = cost_frame.sort_values("total_cost", ascending=True)
        with st.container(border=True, key="scroll-service-cost-bars"):
            st.markdown("**Spend by service**")
            bar = px.bar(
                ordered,
                x="total_cost",
                y="service_type",
                orientation="h",
                labels={"total_cost": "Total cost", "service_type": "Service"},
                color_discrete_sequence=["#F59E0B"],
            )
            bar.update_traces(
                hovertemplate="%{y}<br>Spend: "
                + CURRENCY_SYMBOL
                + "%{x:,.2f}<extra></extra>"
            )
            bar.update_xaxes(showgrid=True, gridcolor="#283440", tickprefix=CURRENCY_SYMBOL, rangemode="tozero")
            bar.update_yaxes(title=None)
            st.plotly_chart(
                _plotly_layout(bar, height=max(300, 55 + 38 * len(ordered))),
                width="stretch",
                config={"displayModeBar": False},
                alt="Horizontal comparison of maintenance spend by service type",
                key="service-cost-bars",
            )

        with st.container(border=True, key="scroll-service-cost-donut"):
            st.markdown("**Share of maintenance spend**")
            donut = px.pie(
                cost_frame,
                names="service_type",
                values="total_cost",
                hole=0.68,
                color_discrete_sequence=[
                    "#F59E0B",
                    "#38BDF8",
                    "#A78BFA",
                    "#34D399",
                    "#FB7185",
                    "#FBBF24",
                    "#60A5FA",
                    "#2DD4BF",
                ],
            )
            donut.update_traces(
                textposition="inside",
                textinfo="percent",
                hovertemplate="%{label}<br>Spend: "
                + CURRENCY_SYMBOL
                + "%{value:,.2f}<extra></extra>",
            )
            donut_figure = _plotly_layout(donut, height=400)
            donut_figure.update_layout(
                legend={
                    "orientation": "v",
                    "x": 1.02,
                    "xanchor": "left",
                    "y": 0.5,
                    "yanchor": "middle",
                },
                margin={"l": 20, "r": 190, "t": 18, "b": 18},
            )
            st.plotly_chart(
                donut_figure,
                width="stretch",
                config={"displayModeBar": False},
                alt="Share of total maintenance spend across service types",
                key="service-cost-donut",
            )

        summary = cost_frame.rename(
            columns={
                "service_type": "Service type",
                "service_count": "Services",
                "total_cost": "Total cost",
            }
        )
        summary["Total cost"] = summary["Total cost"].astype(float)
        st.dataframe(
            summary,
            column_config={
                "Service type": st.column_config.TextColumn("Service type"),
                "Services": st.column_config.NumberColumn("Services", format="%d"),
                "Total cost": st.column_config.NumberColumn(
                    "Total cost", format=f"{CURRENCY_SYMBOL}%.2f"
                ),
            },
            hide_index=True,
            alt="Total maintenance cost and service count grouped by service type",
        )

    spend_rows = get_monthly_spend(
        vehicle_number=filters["vehicle_number"],
        service_type=filters["service_type"],
        start_date=filters["start_date"],
        end_date=filters["end_date"],
    )
    st.subheader("Monthly maintenance spend")
    if spend_rows:
        spend_frame = pd.DataFrame(spend_rows)
        spend_frame["month"] = pd.to_datetime(spend_frame["month"])
        area = px.area(
            spend_frame,
            x="month",
            y="total_cost",
            labels={"month": "Month", "total_cost": "Spend"},
            color_discrete_sequence=["#F59E0B"],
        )
        area.update_traces(
            line={"color": "#F59E0B", "width": 2.5},
            fillcolor="rgba(245,158,11,0.18)",
            hovertemplate="%{x|%b %Y}<br>Spend: "
            + CURRENCY_SYMBOL
            + "%{y:,.2f}<extra></extra>",
        )
        upper_spend = max(float(spend_frame["total_cost"].max()) * 1.1, 1.0)
        area.update_yaxes(
            showgrid=True,
            gridcolor="#283440",
            tickprefix=CURRENCY_SYMBOL,
            range=[0, upper_spend],
            title=None,
        )
        area.update_xaxes(showgrid=False, title=None)
        with st.container(border=True, key="scroll-monthly-spend-chart"):
            st.plotly_chart(
                _plotly_layout(area, height=330),
                width="stretch",
                config={"displayModeBar": False},
                alt="Monthly maintenance spend over time for the selected filters",
                key="monthly-spend-chart",
            )
    else:
        st.info("No monthly spend matches the current quick filters.")

    tracker_rows = get_vehicle_last_service(
        vehicle_number=filters["vehicle_number"],
        service_type=filters["service_type"],
        start_date=filters["start_date"],
        end_date=filters["end_date"],
    )
    st.subheader("Maintenance tracker")
    if tracker_rows:
        tracker = pd.DataFrame(tracker_rows).rename(
            columns={
                "vehicle_number": "Vehicle number",
                "last_service_date": "Last service date",
                "days_since_last_service": "Days since last service",
            }
        )
        tracker["Last service date"] = pd.to_datetime(
            tracker["Last service date"]
        ).dt.date
        st.dataframe(
            tracker,
            column_config={
                "Vehicle number": st.column_config.TextColumn("Vehicle number"),
                "Last service date": st.column_config.DateColumn(
                    "Last service date", format="MMM DD, YYYY"
                ),
                "Days since last service": st.column_config.NumberColumn(
                    "Days since last service", format="%d days"
                ),
            },
            hide_index=True,
            alt="Each vehicle's most recent service date and elapsed days",
        )
    else:
        st.info("No vehicle service dates match the current quick filters.")


def _job_schedule_label(job: dict[str, Any]) -> str:
    """Describe a job's schedule in human-friendly, status-aware language."""
    status = job["status"]
    if status == "Completed":
        return f"Completed {job['actual_completion_date']}"
    if status == "Cancelled":
        return "Cancelled"
    days = int(job["days_until_completion"])
    if days < 0:
        return f"Overdue by {abs(days)} day(s)"
    if days == 0:
        return "Due today"
    return f"Due in {days} day(s)"


def _render_service_job_tracker() -> None:
    """Create, review, and update garage jobs with expected completion dates."""
    st.subheader("Live garage jobs")
    st.caption(
        "Track work while a vehicle is at the garage. Completing a job adds its "
        "actual date and final cost to Service History."
    )
    jobs = get_service_jobs()
    active_jobs = [
        job for job in jobs if job["status"] in {"Scheduled", "In progress", "Waiting for parts"}
    ]
    overdue_count = sum(
        job["days_until_completion"] < 0 for job in active_jobs
    )
    completed_count = sum(job["status"] == "Completed" for job in jobs)
    metrics = st.columns(3)
    metrics[0].metric("Open jobs", len(active_jobs))
    metrics[1].metric("Past target date", overdue_count)
    metrics[2].metric("Completed jobs", completed_count)

    if jobs:
        display = pd.DataFrame(
            [
                {
                    "Job ID": job["job_id"],
                    "Vehicle": job["vehicle_number"],
                    "Work": job["service_description"],
                    "Garage": job["garage_name"],
                    "Status": job["status"],
                    "Started": date.fromisoformat(job["start_date"]),
                    "Estimated completion": date.fromisoformat(
                        job["estimated_completion_date"]
                    ),
                    "Schedule": _job_schedule_label(job),
                    "Estimate": job["estimated_cost"],
                    "Final cost": job["final_cost"],
                }
                for job in jobs
            ]
        )
        st.dataframe(
            display,
            column_config={
                "Job ID": st.column_config.NumberColumn("Job ID", format="%d"),
                "Vehicle": st.column_config.TextColumn("Vehicle"),
                "Work": st.column_config.TextColumn("Service / work"),
                "Garage": st.column_config.TextColumn("Garage / workshop"),
                "Status": st.column_config.TextColumn("Status"),
                "Started": st.column_config.DateColumn(
                    "Drop-off date", format="MMM DD, YYYY"
                ),
                "Estimated completion": st.column_config.DateColumn(
                    "Estimated completion", format="MMM DD, YYYY"
                ),
                "Schedule": st.column_config.TextColumn("Schedule"),
                "Estimate": st.column_config.NumberColumn(
                    "Estimated cost", format=f"{CURRENCY_SYMBOL}%.2f"
                ),
                "Final cost": st.column_config.NumberColumn(
                    "Final cost", format=f"{CURRENCY_SYMBOL}%.2f"
                ),
            },
            hide_index=True,
            alt="Garage jobs with status, target completion dates, and costs",
        )
    else:
        st.info("No garage jobs yet. Add a job or load sample jobs to explore tracking.")
        if st.button(
            "Load sample live jobs",
            icon=":material/dataset:",
            key="load_sample_jobs",
        ):
            inserted = seed_sample_jobs()
            if inserted:
                st.toast(f"Added {inserted} sample garage jobs.")
            st.rerun()

    with st.expander("Add a garage job", icon=":material/build:"):
        with st.form("create_service_job_form", border=True):
            vehicle_number = st.text_input(
                "Vehicle number",
                placeholder="e.g. KA03MN4821",
                key="new_job_vehicle",
            )
            description = st.text_input(
                "Service / work description",
                placeholder="e.g. Engine diagnostics and repair",
                key="new_job_description",
            )
            garage_name = st.text_input(
                "Garage / workshop name",
                placeholder="e.g. City Motors, Bengaluru",
                key="new_job_garage",
            )
            start_column, estimate_column = st.columns(2)
            with start_column:
                start_date = st.date_input(
                    "Start / drop-off date",
                    value=date.today(),
                    key="new_job_start_date",
                )
            with estimate_column:
                expected_date = st.date_input(
                    "Estimated completion date",
                    value=date.today(),
                    key="new_job_expected_date",
                )
            status_column, cost_column = st.columns(2)
            with status_column:
                status = st.selectbox(
                    "Current status",
                    ["Scheduled", "In progress", "Waiting for parts"],
                    key="new_job_status",
                )
            with cost_column:
                estimated_cost = st.number_input(
                    "Estimated cost",
                    min_value=0.0,
                    value=0.0,
                    step=500.0,
                    format="%.2f",
                    key="new_job_estimated_cost",
                )
            submitted = st.form_submit_button(
                "Save garage job",
                type="primary",
                icon=":material/save:",
                key="submit_new_job",
            )
        if submitted:
            try:
                create_service_job(
                    vehicle_number,
                    description,
                    garage_name,
                    start_date.isoformat(),
                    expected_date.isoformat(),
                    status,
                    float(estimated_cost),
                )
            except ValueError as exc:
                st.error(str(exc))
            else:
                st.toast("Garage job saved.", icon=":material/check_circle:")
                st.rerun()

    if jobs:
        with st.expander("Update job status or completion details", icon=":material/edit:"):
            job_by_id = {int(job["job_id"]): job for job in jobs}
            selected_id = st.selectbox(
                "Select a garage job",
                list(job_by_id),
                format_func=lambda job_id: (
                    f"#{job_id} · {job_by_id[job_id]['vehicle_number']} · "
                    f"{job_by_id[job_id]['service_description']} · "
                    f"{job_by_id[job_id]['status']}"
                ),
                key="selected_job_id",
            )
            selected_job = job_by_id[selected_id]
            with st.form("update_service_job_form", border=True):
                edit_vehicle = st.text_input(
                    "Vehicle number",
                    value=selected_job["vehicle_number"],
                    key=f"edit_job_vehicle_{selected_id}",
                )
                edit_description = st.text_input(
                    "Service / work description",
                    value=selected_job["service_description"],
                    key=f"edit_job_description_{selected_id}",
                )
                edit_garage = st.text_input(
                    "Garage / workshop name",
                    value=selected_job["garage_name"],
                    key=f"edit_job_garage_{selected_id}",
                )
                edit_start_column, edit_expected_column = st.columns(2)
                with edit_start_column:
                    edit_start = st.date_input(
                        "Start / drop-off date",
                        value=date.fromisoformat(selected_job["start_date"]),
                        key=f"edit_job_start_date_{selected_id}",
                    )
                with edit_expected_column:
                    edit_expected = st.date_input(
                        "Estimated completion date",
                        value=date.fromisoformat(
                            selected_job["estimated_completion_date"]
                        ),
                        key=f"edit_job_expected_date_{selected_id}",
                    )
                allowed_statuses = (
                    ["Completed"]
                    if selected_job["status"] == "Completed"
                    else list(JOB_STATUSES)
                )
                edit_status = st.selectbox(
                    "Current status",
                    allowed_statuses,
                    index=allowed_statuses.index(selected_job["status"]),
                    key=f"edit_job_status_{selected_id}",
                )
                edit_estimate = st.number_input(
                    "Estimated cost",
                    min_value=0.0,
                    value=float(selected_job["estimated_cost"]),
                    step=500.0,
                    format="%.2f",
                    key=f"edit_job_estimated_cost_{selected_id}",
                )
                actual_date_default = (
                    date.fromisoformat(selected_job["actual_completion_date"])
                    if selected_job["actual_completion_date"]
                    else None
                )
                actual_date = st.date_input(
                    "Actual completion date",
                    value=actual_date_default,
                    key=f"edit_job_actual_date_{selected_id}",
                    help="Required only when the job status is Completed.",
                )
                final_cost = st.number_input(
                    "Final cost",
                    min_value=0.0,
                    value=float(
                        selected_job["final_cost"]
                        if selected_job["final_cost"] is not None
                        else selected_job["estimated_cost"]
                    ),
                    step=500.0,
                    format="%.2f",
                    key=f"edit_job_final_cost_{selected_id}",
                    help="Required only when the job status is Completed.",
                )
                save_job = st.form_submit_button(
                    "Save job updates",
                    type="primary",
                    icon=":material/save:",
                    key="submit_job_update",
                )
            if save_job:
                try:
                    if edit_status == "Completed" and float(final_cost) <= 0:
                        raise ValueError("Final cost must be greater than zero.")
                    update_service_job(
                        selected_id,
                        edit_vehicle,
                        edit_description,
                        edit_garage,
                        edit_start.isoformat(),
                        edit_expected.isoformat(),
                        edit_status,
                        float(edit_estimate),
                        actual_completion_date=(
                            actual_date.isoformat()
                            if edit_status == "Completed" and actual_date
                            else None
                        ),
                        final_cost=(
                            float(final_cost) if edit_status == "Completed" else None
                        ),
                    )
                except ValueError as exc:
                    st.error(str(exc))
                else:
                    if edit_status == "Completed":
                        st.toast(
                            "Job completed and added to Service History.",
                            icon=":material/check_circle:",
                        )
                    else:
                        st.toast("Garage job updated.", icon=":material/check_circle:")
                    st.rerun()


def _render_add_form() -> None:
    """Render and validate the centered add-record form."""
    st.subheader("Add a service record")
    st.caption(
        "Vehicle numbers are saved in uppercase. Dates are stored as YYYY-MM-DD."
    )
    _, form_column, _ = st.columns([1, 1.7, 1])
    with form_column:
        with st.form("add_service_form", border=True):
            vehicle_number = st.text_input(
                "Vehicle number",
                placeholder="e.g. KA03MN4821",
                max_chars=24,
                key="add_vehicle_number",
            )
            selected_type, custom_type = _service_type_input("add")
            service_date = st.date_input(
                "Service date",
                value=date.today(),
                max_value=date.today(),
                format="DD/MM/YYYY",
                key="add_service_date",
            )
            cost = st.number_input(
                "Cost",
                min_value=0.0,
                value=1000.0,
                step=100.0,
                format="%.2f",
                help="Enter a positive amount in Indian rupees.",
                key="add_cost",
            )
            preview_vehicle = vehicle_number.strip().upper() or "VEHICLE"
            preview_type = (
                custom_type.strip() or CUSTOM_SERVICE
                if selected_type == CUSTOM_SERVICE
                else selected_type
            )
            st.caption(
                f"Record preview: {preview_vehicle} · {preview_type} · "
                f"{service_date:%d %b %Y} · "
                f"{_currency(float(cost))}"
            )
            submitted = st.form_submit_button(
                "Save service record",
                type="primary",
                icon=":material/save:",
                width="stretch",
                key="submit_add_service",
            )
        if submitted:
            try:
                resolved_type = _resolve_service_type(selected_type, custom_type)
                if float(cost) <= 0:
                    raise ValueError("Cost must be greater than zero.")
                add_service(
                    vehicle_number,
                    resolved_type,
                    service_date.isoformat(),
                    float(cost),
                )
            except ValueError as exc:
                st.error(str(exc))
            else:
                st.toast("Service record saved.", icon=":material/check_circle:")
                st.rerun()


def _render_manage_records(records: list[dict[str, Any]]) -> None:
    """Show edit and confirmed-delete controls for existing service rows."""
    with st.expander("Edit or delete a service record", icon=":material/edit:"):
        if not records:
            st.info("There are no records to manage yet.")
            return
        by_id = {int(row["service_id"]): row for row in records}
        record_id = st.selectbox(
            "Select a record",
            list(by_id),
            format_func=lambda identifier: (
                f"#{identifier} · {by_id[identifier]['vehicle_number']} · "
                f"{by_id[identifier]['service_type']} · "
                f"{by_id[identifier]['service_date']}"
            ),
            key="manage_record_id",
        )
        record = by_id[record_id]
        with st.form("edit_service_form", border=True):
            vehicle_number = st.text_input(
                "Vehicle number",
                value=record["vehicle_number"],
                key="edit_vehicle_number",
                max_chars=24,
            )
            selected_type, custom_type = _service_type_input(
                "edit", record["service_type"]
            )
            service_date = st.date_input(
                "Service date",
                value=date.fromisoformat(record["service_date"]),
                key="edit_service_date",
                format="DD/MM/YYYY",
            )
            cost = st.number_input(
                "Cost",
                min_value=0.0,
                value=float(record["cost"]),
                step=100.0,
                format="%.2f",
                key="edit_cost",
            )
            save_changes = st.form_submit_button(
                "Save changes", type="primary", icon=":material/save:"
            )
        if save_changes:
            try:
                resolved_type = _resolve_service_type(selected_type, custom_type)
                if float(cost) <= 0:
                    raise ValueError("Cost must be greater than zero.")
                update_service(
                    record_id,
                    vehicle_number,
                    resolved_type,
                    service_date.isoformat(),
                    float(cost),
                )
            except ValueError as exc:
                st.error(str(exc))
            else:
                st.toast("Service record updated.", icon=":material/check_circle:")
                st.rerun()

        st.checkbox(
            f"Confirm deletion of record #{record_id}",
            key=f"confirm_delete_{record_id}",
        )
        if st.button(
            "Delete selected record",
            icon=":material/delete:",
            type="secondary",
            key=f"delete_record_{record_id}",
            disabled=not st.session_state.get(f"confirm_delete_{record_id}", False),
        ):
            if delete_service(record_id):
                st.toast("Service record deleted.", icon=":material/delete:")
                st.rerun()
            st.warning("That record no longer exists.")


def _render_history(records: list[dict[str, Any]]) -> None:
    """Render searchable, filterable service history and record management."""
    st.subheader("Service history")
    vehicle_options = sorted({row["vehicle_number"] for row in records})
    type_options = sorted({row["service_type"] for row in records})
    with st.form("history_filter_form", border=False):
        search = st.text_input(
            "Search records",
            placeholder="Search vehicle number or service type",
            key="history_search",
        )
        vehicle_filter = st.multiselect(
            "Vehicle numbers", vehicle_options, key="history_vehicle_filter"
        )
        type_filter = st.multiselect(
            "Service types", type_options, key="history_type_filter"
        )
        date_columns = st.columns(2)
        with date_columns[0]:
            start_date = st.date_input("From date", value=None, key="history_start")
        with date_columns[1]:
            end_date = st.date_input("Through date", value=None, key="history_end")
        apply_filters = st.form_submit_button(
            "Apply filters", icon=":material/filter_list:", key="apply_history_filters"
        )
    if "history_filters" not in st.session_state:
        st.session_state["history_filters"] = {
            "search": "",
            "vehicles": [],
            "types": [],
            "start": None,
            "end": None,
        }
    if apply_filters:
        st.session_state["history_filters"] = {
            "search": search,
            "vehicles": vehicle_filter,
            "types": type_filter,
            "start": _date_value(start_date),
            "end": _date_value(end_date),
        }
    active = st.session_state["history_filters"]
    if active["start"] and active["end"] and active["start"] > active["end"]:
        st.error("The start date must be on or before the end date.")
        filtered: list[dict[str, Any]] = []
    else:
        filtered = get_filtered_services(
            search_query=active["search"],
            vehicle_numbers=active["vehicles"],
            service_types=active["types"],
            start_date=active["start"],
            end_date=active["end"],
        )
    st.caption(f"{len(filtered):,} matching service record(s)")
    if filtered:
        frame = _service_frame(filtered)
        _format_table(frame)
        st.download_button(
            "Download filtered records as CSV",
            data=frame.to_csv(index=False).encode("utf-8"),
            file_name="vehicle_service_records.csv",
            mime="text/csv",
            icon=":material/download:",
        )
    else:
        st.info("No service records match the current search and filters.")
    _render_manage_records(records)


def _render_garage_assistant(records: list[dict[str, Any]]) -> None:
    """Render local analytics chat, its filters, and data-management controls."""
    st.subheader("Ask your garage assistant")
    st.caption(
        "Answers are calculated from your local records. Filters here apply to "
        "service-history and spending answers; due-job answers use the selected vehicle."
    )
    jobs = get_service_jobs()
    vehicle_options = sorted(
        {row["vehicle_number"] for row in records}
        | {job["vehicle_number"] for job in jobs}
    )
    type_options = sorted({row["service_type"] for row in records})

    with st.expander("Assistant filters and data controls", expanded=True):
        filter_columns = st.columns(2)
        with filter_columns[0]:
            selected_vehicle = st.selectbox(
                "Vehicle",
                ["All vehicles", *vehicle_options],
                key="assistant_vehicle",
            )
            selected_type = st.selectbox(
                "Service type",
                ["All service types", *type_options],
                key="assistant_service_type",
            )
        with filter_columns[1]:
            date_columns = st.columns(2)
            with date_columns[0]:
                start_date = st.date_input(
                    "From date",
                    value=None,
                    key="assistant_start_date",
                )
            with date_columns[1]:
                end_date = st.date_input(
                    "Through date",
                    value=None,
                    key="assistant_end_date",
                )
            st.caption("Date filters apply to completed service history and spend.")

        filters = {
            "vehicle_number": (
                selected_vehicle if selected_vehicle != "All vehicles" else None
            ),
            "service_type": (
                selected_type
                if selected_type != "All service types"
                else None
            ),
            "start_date": _date_value(start_date),
            "end_date": _date_value(end_date),
        }
        invalid_range = bool(
            filters["start_date"]
            and filters["end_date"]
            and filters["start_date"] > filters["end_date"]
        )
        matched_records = (
            []
            if invalid_range
            else get_filtered_services(
                vehicle_number=filters["vehicle_number"],
                service_type=filters["service_type"],
                start_date=filters["start_date"],
                end_date=filters["end_date"],
            )
        )
        selected_jobs = [
            job
            for job in jobs
            if filters["vehicle_number"] is None
            or job["vehicle_number"] == filters["vehicle_number"]
        ]
        active_jobs = [
            job
            for job in selected_jobs
            if job["status"] in {"Scheduled", "In progress", "Waiting for parts"}
        ]
        due_today = sum(
            job["estimated_completion_date"] == date.today().isoformat()
            for job in active_jobs
        )
        metric_columns = st.columns(3)
        metric_columns[0].metric("Matching service records", len(matched_records))
        metric_columns[1].metric("Open garage jobs", len(active_jobs))
        metric_columns[2].metric("Jobs due today", due_today)
        if invalid_range:
            st.warning("The start date must be on or before the end date.")

        st.markdown("**Demo data**")
        demo_columns = st.columns(2)
        if demo_columns[0].button(
            "Load sample service records",
            icon=":material/dataset:",
            key="assistant_load_sample_records",
        ):
            inserted = seed_sample_data()
            if inserted:
                st.toast(f"Loaded {inserted} sample service records.")
            else:
                st.info("Sample records load only when service history is empty.")
            st.rerun()
        if demo_columns[1].button(
            "Load sample garage jobs",
            icon=":material/build:",
            key="assistant_load_sample_jobs",
        ):
            inserted = seed_sample_jobs()
            if inserted:
                st.toast(f"Loaded {inserted} sample garage jobs.")
            else:
                st.info("Sample jobs load only when there are no garage jobs.")
            st.rerun()

        st.markdown("**Data management**")
        st.checkbox(
            "I understand this removes all service records and garage jobs",
            key="confirm_clear_data",
        )
        st.button(
            "Clear All Data",
            icon=":material/delete:",
            type="secondary",
            disabled=not st.session_state.get("confirm_clear_data", False),
            on_click=_clear_data,
            key="clear_all_data",
        )
        st.caption("All data is stored locally. Clearing also resets this chat.")

    messages: list[dict[str, str]] = st.session_state.setdefault(
        "analytics_chat_messages", []
    )
    for message in messages:
        with st.chat_message(message["role"]):
            st.markdown(message["content"])

    prompt: str | None = None
    if not messages:
        st.caption("Try one of these:")
        suggestion_columns = st.columns(2)
        if suggestion_columns[0].button(
            "Vehicles due today",
            key="assistant_suggest_due",
        ):
            prompt = "How many vehicles are due today?"
        if suggestion_columns[1].button(
            "Overdue garage jobs",
            key="assistant_suggest_overdue",
        ):
            prompt = "Which garage jobs are overdue?"
        if suggestion_columns[0].button(
            "Today's spend vs yesterday",
            key="assistant_suggest_spend",
        ):
            prompt = "Compare today's spend with yesterday's"
        if suggestion_columns[1].button(
            "Today's profit vs yesterday",
            key="assistant_suggest_profit",
        ):
            prompt = "How much profit did we make today compared with yesterday?"

    chat_prompt = st.chat_input(
        "Ask about vehicles, garage jobs, service history, or spending",
        key="analytics_chat_input",
    )
    if chat_prompt:
        prompt = chat_prompt
    if prompt:
        messages.append({"role": "user", "content": prompt})
        with st.chat_message("user"):
            st.markdown(prompt)
        job_question = any(
            phrase in prompt.casefold()
            for phrase in (
                "due",
                "ready",
                "completion",
                "complete",
                "overdue",
                "past due",
                "job",
                "garage",
                "in progress",
                "waiting for parts",
                "in shop",
            )
        )
        if invalid_range and not job_question:
            response = "Please correct the date range before asking a spending question."
        else:
            response = answer_question(
                prompt,
                vehicle_number=filters["vehicle_number"],
                service_type=filters["service_type"],
                start_date=None if invalid_range else filters["start_date"],
                end_date=None if invalid_range else filters["end_date"],
            )
        messages.append({"role": "assistant", "content": response})
        with st.chat_message("assistant"):
            st.markdown(response)


try:
    all_records = get_all_services()
    overview_tab, jobs_tab, add_tab, history_tab, assistant_tab = st.tabs(
        [
            "Overview & Analytics",
            "Live Garage Jobs",
            "Add Service Record",
            "Service History",
            "Garage Assistant",
        ],
        key="vehicle_service_tabs",
    )
    with overview_tab:
        _render_overview(
            {
                "vehicle_number": None,
                "service_type": None,
                "start_date": None,
                "end_date": None,
            },
            all_records,
        )
    with jobs_tab:
        _render_service_job_tracker()
    with add_tab:
        _render_add_form()
    with history_tab:
        _render_history(all_records)
    with assistant_tab:
        _render_garage_assistant(all_records)
except APIClientError as exc:
    st.error(f"Vehicle API is unavailable: {exc}")
    st.info("Start the backend with `python -m uvicorn api:app --reload`.")
    st.stop()
