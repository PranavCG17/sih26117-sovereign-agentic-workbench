import json
from datetime import datetime, timedelta, timezone
from typing import Dict, List

import pandas as pd
import streamlit as st

from core_engine import get_hardware_telemetry
from local_store import count_audit_events, count_documents, list_recent_events
from ui_theme import render_section_header


WORKSPACE_ACTIONS = (
    ("Sovereign Chat", "Ask a private local assistant", "Open chat"),
    ("Agent Orchestration", "Run a governed multi-step mission", "Build a mission"),
    ("Vision Studio", "Inspect an industrial image locally", "Open vision"),
    ("Knowledge Vault", "Search trusted local documents", "Open vault"),
)


def _recent_activity(events: List[Dict]) -> pd.DataFrame:
    rows = []
    for event in events:
        try:
            details = json.loads(event["details_json"])
        except (TypeError, ValueError):
            details = {}
        detail_text = ", ".join(f"{key}: {value}" for key, value in details.items())
        rows.append(
            {
                "Time (UTC)": event["created_at"],
                "Activity": event["action"].replace("_", " ").title(),
                "Details": detail_text or "—",
            }
        )
    return pd.DataFrame(rows, columns=["Time (UTC)", "Activity", "Details"])


def render_home_dashboard(
    user: Dict,
    ollama_online: bool,
    installed_model_count: int,
) -> None:
    render_section_header(
        "Overview",
        f"Hi, {user['full_name']}",
        "Your local workbench is ready for secure analysis.",
    )

    is_admin = user["role"] == "Admin"
    telemetry = get_hardware_telemetry()
    events = list_recent_events(user_id=None if is_admin else user["id"], limit=5000)
    cutoff = datetime.now(timezone.utc) - timedelta(hours=24)
    security_events = list_recent_events(limit=5000)
    threat_count = 0
    for event in security_events:
        if event["action"] != "security_threat_blocked":
            continue
        try:
            created = datetime.fromisoformat(event["created_at"])
        except ValueError:
            continue
        if created >= cutoff:
            threat_count += 1
    security_score = max(0, 100 - threat_count * 10)
    metric_a, metric_b, metric_c, metric_d = st.columns(4)
    metric_a.metric("CPU utilization", f"{telemetry['cpu_percent']:.0f}%")
    metric_b.metric(
        "RAM used / total",
        f"{telemetry['ram_used_gb']:.1f} / {telemetry['ram_total_gb']:.1f} GB",
    )
    metric_c.metric("Active security score", f"{security_score} / 100")
    metric_d.metric("Zero egress", "ENFORCED")
    st.caption(
        f"Ollama {'online' if ollama_online else 'offline'} · "
        f"{installed_model_count} installed models · "
        f"{count_documents(user['id'], is_admin=is_admin)} indexed documents · "
        f"{count_audit_events(user['id'], is_admin=is_admin)} audit events"
    )

    st.subheader("Quick actions")
    for start in range(0, len(WORKSPACE_ACTIONS), 2):
        columns = st.columns(2)
        for column, action in zip(columns, WORKSPACE_ACTIONS[start:start + 2]):
            workspace, description, button_label = action
            with column:
                with st.container(border=True):
                    st.markdown(f"### {workspace}")
                    st.caption(description)
                    if st.button(button_label, key=f"quick_{workspace}", type="primary"):
                        st.session_state["workspace_nav"] = workspace
                        st.rerun()

    st.subheader("Recent activity")
    activity = _recent_activity(events[:12])
    if activity.empty:
        st.info("Your workbench activity will appear here.")
    else:
        st.dataframe(activity, width="stretch", hide_index=True)

    st.subheader("Activity & security events timeline")
    daily_counts = {}
    workspace_counts = {}
    for event in events:
        day = event["created_at"][:10]
        bucket = daily_counts.setdefault(day, {"Activity": 0, "Security events": 0})
        bucket["Activity"] += 1
        if event["action"] in {"security_threat_blocked", "account_locked"}:
            bucket["Security events"] += 1
        if event["action"] == "workspace_view":
            try:
                details = json.loads(event["details_json"])
            except (TypeError, ValueError):
                details = {}
            workspace = details.get("workspace")
            if workspace:
                workspace_counts[workspace] = workspace_counts.get(workspace, 0) + 1
    timeline = pd.DataFrame.from_dict(daily_counts, orient="index").sort_index()
    chart_dates = pd.date_range(
        end=datetime.now(timezone.utc).date(),
        periods=7,
        freq="D",
    ).strftime("%Y-%m-%d")
    timeline = timeline.reindex(chart_dates, fill_value=0)
    if not timeline.empty:
        with st.container(border=True):
            st.line_chart(timeline, color=["#76B900", "#D7A600"], height=220)
    else:
        st.info("Activity timeline will populate as you use the workbench.")

    st.subheader("Workspace usage breakdown")
    if workspace_counts:
        usage = pd.DataFrame(
            {"Workspace views": workspace_counts.values()},
            index=workspace_counts.keys(),
        ).sort_values("Workspace views", ascending=False)
        with st.container(border=True):
            st.bar_chart(usage, color="#76B900", height=220)
    else:
        st.info("Workspace usage will appear after navigating between workspaces.")
