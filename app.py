import os
import re
from html import escape
from datetime import datetime, timedelta, timezone
from typing import Dict

import streamlit as st

from agent_orchestrator import render_agent_orchestrator
from auth import current_user, initialize_auth, render_login_screen, sign_out
from chat_workspace import render_sovereign_chat
from core_engine import (
    check_ollama_health,
    get_cloud_config,
    get_deployment_mode,
    get_hardware_telemetry,
    is_local_endpoint,
    model_options,
)
from dashboard_workspace import render_home_dashboard
from local_store import count_documents, list_recent_events, log_event
from multimodal_studio import render_multimodal_studio
from security_workspace import render_security_workspace
from sovereign_rag_sandbox import render_sovereign_rag_sandbox
from ui_theme import (
    apply_login_theme,
    apply_workbench_theme,
    render_context_rail,
    render_info_panel,
    render_runtime_pill,
    render_sidebar_brand,
    render_sidebar_profile,
)


WORKSPACE_GROUPS = {
    "Overview": ("Home Dashboard",),
    "Workspaces": (
        "Sovereign Chat",
        "Agent Orchestration",
        "Vision Studio",
        "Knowledge Vault",
    ),
    "Governance": ("Security, Audit & Users",),
}
WORKSPACES = tuple(workspace for items in WORKSPACE_GROUPS.values() for workspace in items)
HEADER_TABS = ("Workbench", "System Status", "Release Notes / Quick-Facts")
QUICK_JUMP_TARGETS = {
    "Home Dashboard": "Home Dashboard",
    "Sovereign Chat": "Sovereign Chat",
    "New chat": "Sovereign Chat",
    "Agent Orchestration": "Agent Orchestration",
    "Run a mission": "Agent Orchestration",
    "Vision Studio": "Vision Studio",
    "Industrial inspection": "Vision Studio",
    "Knowledge Vault": "Knowledge Vault",
    "RAG query": "Knowledge Vault",
    "Security, Audit & Users": "Security, Audit & Users",
    "Audit logs": "Security, Audit & Users",
    "User management": "Security, Audit & Users",
}
RELATED_WORKSPACES = {
    "Home Dashboard": ("Sovereign Chat", "Agent Orchestration", "Vision Studio", "Knowledge Vault"),
    "Sovereign Chat": ("Agent Orchestration", "Knowledge Vault", "Vision Studio"),
    "Agent Orchestration": ("Sovereign Chat", "Knowledge Vault", "Security, Audit & Users"),
    "Vision Studio": ("Sovereign Chat", "Knowledge Vault", "Agent Orchestration"),
    "Knowledge Vault": ("Sovereign Chat", "Agent Orchestration", "Vision Studio"),
    "Security, Audit & Users": ("Home Dashboard", "Sovereign Chat", "Knowledge Vault"),
}

st.set_page_config(
    page_title="Sovereign AI Workbench | SIH26117",
    page_icon="🟩",
    layout="wide",
    initial_sidebar_state="expanded",
)

initialize_auth()
apply_workbench_theme()
user = current_user()

if user is None:
    apply_login_theme()
    render_login_screen()
    st.stop()


def _slug(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")


def _set_workspace(workspace: str) -> None:
    st.session_state["workspace_nav"] = workspace
    st.session_state["header_view"] = "Workbench"
    st.rerun()


def _handle_quick_jump() -> None:
    selection = st.session_state.get("quick_jump_choice")
    target = QUICK_JUMP_TARGETS.get(selection)
    if target:
        st.session_state["workspace_nav"] = target
        st.session_state["header_view"] = "Workbench"
    st.session_state["quick_jump_choice"] = None


def _render_sidebar_navigation(active_workspace: str, user: Dict) -> None:
    render_sidebar_brand()
    render_sidebar_profile(user)
    for section, items in WORKSPACE_GROUPS.items():
        if section == "Governance" and user["role"] not in {"Admin", "Auditor"}:
            continue
        st.sidebar.markdown(
            f'<div class="wb-nav-section">{escape(section)}</div>',
            unsafe_allow_html=True,
        )
        for workspace in items:
            slug = _slug(workspace)
            item_state = "active" if workspace == active_workspace else "item"
            with st.sidebar.container(key=f"wb-nav-{item_state}-{slug}"):
                if st.button(
                    workspace,
                    key=f"workspace_nav_{slug}",
                    use_container_width=True,
                ):
                    _set_workspace(workspace)


def _render_topbar(user: Dict) -> None:
    full_name = (user.get("full_name") or "").strip()
    email_prefix = (user.get("email") or "").split("@", 1)[0].strip() or "there"
    first_name = full_name.split()[0] if full_name else email_prefix
    with st.container(key="wb-topbar"):
        brand_col, search_col, ask_col, user_col, signout_col = st.columns(
            [2.4, 4.1, 1.25, 1.55, .9],
            vertical_alignment="center",
            gap="small",
        )
        brand_col.markdown(
            """
            <div class="wb-top-brand">
                <div class="wb-brand-mark">S/</div>
                <div class="wb-top-brand-name">Sovereign AI Workbench</div>
            </div>
            """,
            unsafe_allow_html=True,
        )
        if get_deployment_mode() == "cloud_showcase":
            brand_col.caption("☁️ Cloud Showcase Mode")
        search_col.selectbox(
            "Search / Quick Jump",
            list(QUICK_JUMP_TARGETS),
            index=None,
            placeholder="Search / Quick Jump",
            label_visibility="collapsed",
            key="quick_jump_choice",
            on_change=_handle_quick_jump,
        )

        with ask_col:
            with st.container(key="wb-topbar-ask"):
                ask_ai = st.button("Ask AI ✦", key="topbar_ask_ai", use_container_width=True)
        user_col.markdown(
            f"""
            <div class="wb-top-user">
                <div class="wb-top-user-name">Hi, {escape(first_name)}</div>
                <div class="wb-top-user-role">{escape(user["role"])}</div>
            </div>
            """,
            unsafe_allow_html=True,
        )
        if signout_col.button("Sign out", key="topbar_sign_out", use_container_width=True):
            sign_out(user)

    if ask_ai:
        _set_workspace("Sovereign Chat")


def _render_secondary_nav() -> str:
    active_tab = st.session_state.get("header_view", "Workbench")
    if active_tab not in HEADER_TABS:
        active_tab = "Workbench"

    with st.container(key="wb-secondary-nav"):
        columns = st.columns([1.5, 1.7, 2.8], gap="small")
        for column, tab in zip(columns, HEADER_TABS):
            slug = _slug(tab)
            state = "active" if tab == active_tab else "idle"
            with column:
                with st.container(key=f"wb-tab-{state}-{slug}"):
                    if st.button(tab, key=f"header_tab_{slug}", use_container_width=True):
                        st.session_state["header_view"] = tab
                        st.rerun()
    return active_tab


def _render_workspace(
    workspace: str,
    user: Dict,
    ollama_url: str,
    selected_llm: str,
    selected_vlm: str,
    simulation_mode: bool,
    ollama_online: bool,
    installed_models: list,
) -> None:
    if workspace == "Home Dashboard":
        render_home_dashboard(user, ollama_online, len(installed_models))
    elif workspace == "Sovereign Chat":
        render_sovereign_chat(
            user=user,
            base_url=ollama_url,
            llm_model=selected_llm,
            vlm_model=selected_vlm,
            simulation_mode=simulation_mode,
        )
    elif workspace == "Agent Orchestration":
        render_agent_orchestrator(
            base_url=ollama_url,
            llm_model=selected_llm,
            simulation_mode=simulation_mode,
            user=user,
        )
    elif workspace == "Vision Studio":
        render_multimodal_studio(
            base_url=ollama_url,
            vlm_model=selected_vlm,
            simulation_mode=simulation_mode,
            user=user,
        )
    elif workspace == "Knowledge Vault":
        render_sovereign_rag_sandbox(
            user=user,
            base_url=ollama_url,
            llm_model=selected_llm,
            simulation_mode=simulation_mode,
        )
    else:
        render_security_workspace(user)


def _render_system_status(
    endpoint: str,
    runtime_online: bool,
    simulation_mode: bool,
    llm_model: str,
    vlm_model: str,
    installed_models: list,
    hardware: Dict,
    security_score: int,
) -> None:
    render_info_panel(
        "System Status",
        "Local runtime and model inventory. Inference remains on the configured loopback Ollama service.",
        [
            {
                "title": "Ollama runtime",
                "description": (
                    "Connected and responding over local HTTP."
                    if runtime_online
                    else "Not reachable. Simulation remains available."
                ),
            },
            {
                "title": "Execution mode",
                "description": "Simulation Mode" if simulation_mode else "Live Local Ollama",
            },
            {
                "title": "Active model selections",
                "description": f"Reasoning: {llm_model} · Vision: {vlm_model}",
            },
            {
                "title": "Installed model tags",
                "description": ", ".join(installed_models) if installed_models else "No Ollama models detected.",
            },
            {
                "title": "Configured endpoint",
                "description": endpoint,
            },
            {
                "title": "Hardware telemetry",
                "description": (
                    f"CPU {hardware['cpu_percent']:.1f}% · RAM "
                    f"{hardware['ram_used_gb']:.2f}/{hardware['ram_total_gb']:.2f} GB"
                ),
            },
            {
                "title": "Active security score",
                "description": f"{security_score}/100",
            },
            {
                "title": "Egress policy",
                "description": hardware["egress_policy"],
            },
        ],
    )


def _active_security_score() -> int:
    cutoff = datetime.now(timezone.utc) - timedelta(hours=24)
    threats = 0
    for event in list_recent_events(limit=5000):
        if event["action"] != "security_threat_blocked":
            continue
        try:
            created = datetime.fromisoformat(event["created_at"])
        except ValueError:
            continue
        if created >= cutoff:
            threats += 1
    return max(0, 100 - threats * 10)


def _render_quick_facts() -> None:
    render_info_panel(
        "Release Notes / Quick-Facts",
        "A concise guide to the workbench's local-first operating model.",
        [
            {
                "title": "On-premise by default",
                "description": "Model requests use the configured local Ollama endpoint; no hosted inference is configured.",
            },
            {
                "title": "Local persistence",
                "description": "Accounts, conversations, indexed documents, and audit history are stored in the local SQLite database.",
            },
            {
                "title": "Privacy controls",
                "description": "Text workflows can scrub sensitive identifiers before sending prompts to local models.",
            },
            {
                "title": "Safe validation",
                "description": "Python input is parsed, not executed. SQL validation uses a read-only in-memory schema.",
            },
        ],
    )


workspace = st.session_state.get("workspace_nav", "Home Dashboard")
if workspace not in WORKSPACES or (
    workspace == "Security, Audit & Users" and user["role"] not in {"Admin", "Auditor"}
):
    workspace = "Home Dashboard"
    st.session_state["workspace_nav"] = workspace
_render_sidebar_navigation(workspace, user)

workspace = st.session_state["workspace_nav"]

with st.sidebar.container(key="wb-runtime-controls"):
    st.markdown('<div class="wb-runtime-heading">Runtime &amp; Models</div>', unsafe_allow_html=True)
    deployment_mode = get_deployment_mode()
    if deployment_mode == "cloud_showcase":
        st.markdown(
            '<div class="wb-enclave-strip" style="margin:.35rem 0">Cloud Showcase Mode · public demo</div>',
            unsafe_allow_html=True,
        )
    cloud_config = get_cloud_config()
    live_cloud_configured = deployment_mode == "cloud_showcase" and all(
        cloud_config.get(name) for name in (
            "OPEN_WEIGHT_API_BASE",
            "OPEN_WEIGHT_API_KEY",
            "OPEN_WEIGHT_MODEL",
        )
    )
    ollama_url = st.text_input(
        "Local Ollama endpoint",
        value=os.getenv("OLLAMA_BASE_URL", "http://localhost:11434"),
        key="ollama_base_url",
    )
    ollama_online, installed_models = check_ollama_health(ollama_url)
    st.session_state["runtime_online"] = ollama_online
    endpoint_is_local = is_local_endpoint(ollama_url)
    if not endpoint_is_local:
        st.error("Only localhost HTTP inference endpoints are allowed.")
    elif ollama_online and installed_models:
        pass
    elif ollama_online:
        st.warning("Ollama is online · no models installed")
    else:
        st.warning("Ollama offline · simulation is available")

    simulation_mode = st.toggle(
        "Simulation mode",
        value=not ollama_online and not live_cloud_configured,
        key="simulation_mode",
        help="Use deterministic local demo responses without sending inference requests.",
    )
    render_runtime_pill(ollama_online, simulation_mode, len(installed_models))

    reasoning_models, vision_models = model_options(installed_models)
    if live_cloud_configured:
        cloud_model = cloud_config["OPEN_WEIGHT_MODEL"]
        if cloud_model not in reasoning_models:
            reasoning_models = [cloud_model] + reasoning_models
    if st.session_state.get("selected_reasoning_model") not in reasoning_models:
        st.session_state["selected_reasoning_model"] = reasoning_models[0]
    if st.session_state.get("selected_vision_model") not in vision_models:
        st.session_state["selected_vision_model"] = vision_models[0]

    selected_llm = st.selectbox(
        "Reasoning model",
        reasoning_models,
        key="selected_reasoning_model",
    )
    selected_vlm = st.selectbox(
        "Vision model",
        vision_models,
        key="selected_vision_model",
    )

with st.sidebar.expander("Local data & access"):
    st.caption("Users, conversations, indexed documents, and audit events are stored in the local SQLite database.")
    st.caption(f"Signed in as {user['email']} · {user['role']}")

if st.session_state.get("last_logged_workspace") != workspace:
    log_event("workspace_view", actor=user, details={"workspace": workspace})
    st.session_state["last_logged_workspace"] = workspace

_render_topbar(user)
header_view = _render_secondary_nav()

runtime_label = "Simulation" if simulation_mode else "Live Local Ollama"
indexed_document_count = count_documents(user["id"], is_admin=user["role"] == "Admin")
hardware_telemetry = get_hardware_telemetry()
active_security_score = _active_security_score()
with st.container(key="wb-main-layout"):
    main_column, context_column = st.columns([3.55, 1], gap="large")

    with main_column:
        if header_view == "System Status":
            _render_system_status(
                ollama_url,
                ollama_online,
                simulation_mode,
                selected_llm,
                selected_vlm,
                installed_models,
                hardware_telemetry,
                active_security_score,
            )
        elif header_view == "Release Notes / Quick-Facts":
            _render_quick_facts()
        else:
            _render_workspace(
                workspace,
                user,
                ollama_url,
                selected_llm,
                selected_vlm,
                simulation_mode,
                ollama_online,
                installed_models,
            )

    with context_column:
        selected_workspace = render_context_rail(
            runtime_label=runtime_label,
            runtime_online=ollama_online,
            reasoning_model=selected_llm,
            vision_model=selected_vlm,
            endpoint=ollama_url,
            indexed_documents=indexed_document_count,
            quick_links=list(RELATED_WORKSPACES[workspace]),
            hardware=hardware_telemetry,
            security_score=active_security_score,
        )

if selected_workspace:
    _set_workspace(selected_workspace)
