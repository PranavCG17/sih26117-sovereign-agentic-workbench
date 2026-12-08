import json
from typing import Dict

import pandas as pd
import streamlit as st

from auth import create_local_user, password_policy_feedback, remove_local_user
from local_store import (
    get_guardrail_policy,
    list_audit_events,
    list_users,
    log_event,
    set_guardrail_policy,
    verify_audit_ledger,
)
from ui_theme import render_section_header


def _event_frame(events: list) -> pd.DataFrame:
    rows = []
    for event in events:
        try:
            details = json.loads(event["details_json"])
        except (TypeError, ValueError):
            details = {}
        rows.append(
            {
                "Time (UTC)": event["created_at"],
                "User": event.get("full_name") or event["username"],
                "Email": event.get("email") or "—",
                "Role": event["role"],
                "Action": event["action"],
                "Details": json.dumps(details, ensure_ascii=True),
            }
        )
    return pd.DataFrame(
        rows,
        columns=["Time (UTC)", "User", "Email", "Role", "Action", "Details"],
    )


def render_security_workspace(user: Dict) -> None:
    render_section_header(
        "Governance",
        "Security, audit & users",
        "Review the tamper-evident audit ledger, compliance posture, and governed local accounts.",
    )
    if user["role"] not in {"Admin", "Auditor"}:
        st.warning("Restricted workspace · Auditor or Admin access is required.")
        return

    tabs = ["Audit logs", "Compliance reports"]
    if user["role"] == "Admin":
        tabs.extend(["Guardrail policy", "User management"])
    rendered_tabs = st.tabs(tabs)
    audit_tab, compliance_tab = rendered_tabs[:2]
    with audit_tab:
        if st.button("Verify Audit Ledger Integrity", type="primary"):
            verification = verify_audit_ledger()
            if user["role"] == "Admin":
                log_event(
                    "audit_ledger_verified",
                    actor=user,
                    details={
                        "verified": verification["verified"],
                        "records_checked": verification["records_checked"],
                        "broken_event_id": verification["event_id"],
                    },
                )
            st.toast("Audit ledger verification complete.", icon="🔐")
            if verification["verified"]:
                st.success("VERIFIED — 0 tampered records")
            else:
                st.error(f"TAMPER DETECTED — broken event ID {verification['event_id']}")

        events = list_audit_events(limit=10000)
        frame = _event_frame(events)
        search_col, action_col = st.columns([2, 1])
        search_text = search_col.text_input("Search audit history", key="audit_search")
        actions = ["All actions"] + sorted(frame["Action"].dropna().unique().tolist()) if not frame.empty else ["All actions"]
        selected_action = action_col.selectbox("Filter by action", actions)
        filtered = frame
        if selected_action != "All actions":
            filtered = filtered[filtered["Action"] == selected_action]
        if search_text:
            searchable = filtered.astype(str).agg(" ".join, axis=1)
            filtered = filtered[searchable.str.contains(search_text, case=False, na=False)]

        st.caption(f"{len(filtered)} events shown · stored locally in SQLite")
        st.dataframe(filtered, width="stretch", hide_index=True)
        exported = st.download_button(
            "Export filtered audit log as CSV",
            data=filtered.to_csv(index=False).encode("utf-8"),
            file_name="sovereign_workbench_audit.csv",
            mime="text/csv",
            use_container_width=True,
        )
        if exported:
            st.toast("Audit log export is ready.", icon="📄")

    with compliance_tab:
        verification = verify_audit_ledger()
        st.subheader("Audit ledger")
        if verification["verified"]:
            st.success(
                f"VERIFIED — 0 tampered records · {verification['records_checked']} records checked"
            )
        else:
            st.error(f"TAMPER DETECTED — broken event ID {verification['event_id']}")
        events = list_audit_events(limit=10000)
        action_counts = pd.Series([item["action"] for item in events]).value_counts()
        threat_count = int(action_counts.get("security_threat_blocked", 0))
        st.subheader("Security event summary")
        st.metric("Blocked high-risk prompts", threat_count)
        st.caption("Compliance summary is read-only and derived from locally stored audit events.")

    if user["role"] == "Admin":
        policy_tab, users_tab = rendered_tabs[2:]
        with policy_tab:
            st.subheader("Sensitive-data redaction policy")
            st.caption("Changes apply to subsequent text sanitation across the workbench.")
            policy = get_guardrail_policy()
            labels = {
                "AADHAAR_ID": "National ID patterns (Aadhaar)",
                "PAN_CARD": "PAN",
                "EMAIL_ADDRESS": "Email",
                "PHONE_NUMBER": "Phone",
                "IPV4_ADDRESS": "IPv4",
                "SECRET_KEY": "API secrets",
                "CREDIT_CARD": "Credit cards",
            }
            with st.form("guardrail_policy_form"):
                updated_policy = {}
                for category, enabled in policy.items():
                    updated_policy[category] = st.checkbox(
                        labels[category],
                        value=enabled,
                        key=f"guardrail_{category}",
                    )
                save_policy = st.form_submit_button("Save guardrail policy", type="primary")
            if save_policy:
                set_guardrail_policy(updated_policy)
                log_event("guardrail_policy_updated", actor=user, details=updated_policy)
                st.toast("Redaction guardrail policy saved.", icon="🛡️")
                st.success("Guardrail policy saved.")

        with users_tab:
            users = list_users()
            user_columns = ["full_name", "email", "role", "created_at", "last_login_at"]
            user_labels = ["Full Name", "Email", "Role", "Created At", "Last Login"]
            st.dataframe(
                pd.DataFrame(users).reindex(columns=user_columns).set_axis(user_labels, axis=1),
                width="stretch",
                hide_index=True,
            )
            st.subheader("Add a local user")
            full_name = st.text_input("Full Name", key="admin_user_full_name")
            email = st.text_input(
                "Email address",
                placeholder="you@example.com",
                autocomplete="email",
                key="admin_user_email",
            )
            password = st.text_input("Password", type="password", key="admin_user_password")
            feedback = password_policy_feedback(password)
            st.caption(
                "Password policy · "
                + " · ".join(
                    f"{'✓' if passed else '○'} {requirement}"
                    for requirement, passed in feedback.items()
                )
            )
            role = st.selectbox("Role", ["Analyst", "Auditor", "Admin"])
            if st.button("Create user", type="primary", key="admin_create_user"):
                try:
                    created = create_local_user(email, full_name, password, role, acting_user=user)
                    log_event(
                        "user_created",
                        actor=user,
                        details={
                            "target_email": created["email"],
                            "target_full_name": created["full_name"],
                            "target_role": created["role"],
                        },
                    )
                    st.toast("Local account created.", icon="✅")
                    st.success(f"Created the {created['role']} account for `{created['full_name']}`.")
                    st.rerun()
                except ValueError as exc:
                    st.error(str(exc))

            removable_users = [item for item in users if item["id"] != user["id"]]
            if removable_users:
                st.subheader("Remove a user")
                target_id = st.selectbox(
                    "Account to remove",
                    [item["id"] for item in removable_users],
                    format_func=lambda value: next(
                        f"{item['full_name']} ({item['email']}) · {item['role']}"
                        for item in removable_users
                        if item["id"] == value
                    ),
                )
                if st.button("Remove selected user"):
                    target = next(item for item in removable_users if item["id"] == target_id)
                    try:
                        remove_local_user(target_id, user)
                        log_event(
                            "user_removed",
                            actor=user,
                            details={
                                "target_email": target["email"],
                                "target_full_name": target["full_name"],
                                "target_role": target["role"],
                            },
                        )
                        st.success(f"Removed `{target['full_name']}` and its owned conversations and documents.")
                        st.rerun()
                    except ValueError as exc:
                        st.error(str(exc))
