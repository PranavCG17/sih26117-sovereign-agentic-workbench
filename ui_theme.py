from html import escape
from typing import Dict, List, Optional

import streamlit as st


def apply_workbench_theme() -> None:
    st.markdown(
        """
        <style>
        :root {
            color-scheme: dark;
            --wb-black: #000000;
            --wb-surface: #0B0B0B;
            --wb-surface-raised: #121212;
            --wb-hover: #1A1A1A;
            --wb-border: #1F1F1F;
            --wb-border-strong: #262626;
            --wb-green: #76B900;
            --wb-green-hover: #8AD100;
            --wb-green-wash: rgba(118, 185, 0, .12);
            --wb-white: #FFFFFF;
            --wb-body: #E5E5E5;
            --wb-muted: #9A9A9A;
            --wb-font: Inter, ui-sans-serif, system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
        }

        html, body, .stApp, [data-testid="stAppViewContainer"], [data-testid="stMain"] {
            color: var(--wb-body);
            background: var(--wb-black);
            font-family: var(--wb-font);
        }

        [data-testid="stHeader"] {
            background: var(--wb-black);
        }

        [data-testid="stToolbar"], [data-testid="stDecoration"], #MainMenu,
        footer, [data-testid="stAppDeployButton"] {
            display: none !important;
        }

        [data-testid="stMain"] .block-container {
            max-width: 1800px;
            padding: .8rem 2rem 3.5rem;
        }

        [data-testid="stSidebar"] {
            background: var(--wb-black);
            border-right: 1px solid var(--wb-border);
        }

        [data-testid="stSidebar"][aria-expanded="true"] {
            width: 19.5rem !important;
            min-width: 19.5rem !important;
        }

        [data-testid="stSidebar"] [data-testid="stVerticalBlock"] {
            gap: .55rem;
        }

        h1, h2, h3, h4 {
            color: var(--wb-white);
            font-family: var(--wb-font);
            letter-spacing: -.025em;
        }

        h3 {
            font-size: 1.08rem !important;
            line-height: 1.35 !important;
        }

        p, li, label, [data-testid="stMarkdownContainer"] {
            color: var(--wb-body);
        }

        [data-testid="stWidgetLabel"] p {
            color: var(--wb-muted);
            font-size: .78rem;
            font-weight: 600;
        }

        [data-testid="stTextInput"] input,
        [data-testid="stTextArea"] textarea,
        [data-testid="stSelectbox"] [data-baseweb="select"] > div,
        [data-testid="stNumberInput"] input {
            color: var(--wb-white);
            background: var(--wb-surface);
            border: 1px solid var(--wb-border-strong);
            border-radius: 6px;
        }

        [data-testid="stTextInput"] input:focus,
        [data-testid="stTextArea"] textarea:focus,
        [data-testid="stSelectbox"] [data-baseweb="select"] > div:focus-within {
            border-color: var(--wb-green);
            box-shadow: 0 0 0 1px var(--wb-green);
        }

        [data-testid="stButton"] button,
        [data-testid="stDownloadButton"] button {
            min-height: 2.45rem;
            color: var(--wb-body);
            background: var(--wb-surface);
            border: 1px solid var(--wb-border-strong);
            border-radius: 6px;
            font-family: var(--wb-font);
            font-weight: 650;
            transition: background-color .14s ease, border-color .14s ease, color .14s ease;
        }

        [data-testid="stButton"] button:hover,
        [data-testid="stDownloadButton"] button:hover {
            color: var(--wb-white);
            background: var(--wb-hover);
            border-color: #3A3A3A;
            box-shadow: none;
            transform: none;
        }

        [data-testid="stBaseButton-primary"] {
            color: #000000 !important;
            background: var(--wb-green) !important;
            border: 1px solid var(--wb-green) !important;
            font-weight: 750 !important;
        }

        [data-testid="stButton"] button[kind="primary"],
        [data-testid="stDownloadButton"] button[kind="primary"] {
            color: #000000 !important;
        }

        [data-testid="stBaseButton-primary"]:hover {
            color: #000000 !important;
            background: var(--wb-green-hover) !important;
            border-color: var(--wb-green-hover) !important;
        }

        [data-testid="stCheckbox"] input:checked,
        [data-testid="stToggle"] input:checked {
            accent-color: var(--wb-green);
        }

        [data-testid="stMetric"] {
            padding: .9rem 1rem;
            background: var(--wb-surface);
            border: 1px solid var(--wb-border);
            border-radius: 6px;
        }

        [data-testid="stMetricLabel"], [data-testid="stCaptionContainer"] {
            color: var(--wb-muted);
        }

        [data-testid="stVerticalBlockBorderWrapper"] {
            background: var(--wb-surface);
            border: 1px solid var(--wb-border);
            border-radius: 7px;
        }

        [data-testid="stDataFrame"] {
            background: var(--wb-surface);
            border: 1px solid var(--wb-border);
            border-radius: 6px;
            overflow: hidden;
        }

        [data-testid="stExpander"] {
            background: var(--wb-surface);
            border: 1px solid var(--wb-border);
            border-radius: 6px;
        }

        [data-testid="stChatMessage"] {
            background: var(--wb-surface);
            border: 1px solid var(--wb-border);
            border-radius: 7px;
        }

        hr, .wb-divider {
            border: 0;
            border-top: 1px solid var(--wb-border);
        }

        .st-key-wb-topbar {
            position: sticky;
            top: 0;
            z-index: 999;
            margin: -.8rem -2rem .55rem;
            padding: .65rem 2rem .7rem;
            background: rgba(0, 0, 0, .98);
            border-bottom: 1px solid var(--wb-border);
        }

        [data-testid="stMain"] .st-key-wb-topbar [data-testid="stHorizontalBlock"] {
            display: flex !important;
            flex-direction: row !important;
            flex-wrap: nowrap !important;
            align-items: center;
            gap: .75rem;
        }

        [data-testid="stMain"] .st-key-wb-topbar [data-testid="stHorizontalBlock"] > [data-testid="stColumn"] {
            min-width: 0;
        }

        .st-key-wb-topbar [data-testid="stSelectbox"] [data-baseweb="select"] > div {
            border-radius: 999px;
        }

        .st-key-wb-topbar [data-testid="stButton"] button {
            min-height: 2.45rem;
            white-space: nowrap;
        }

        .st-key-wb-topbar-ask [data-testid="stButton"] button {
            color: var(--wb-green);
            background: var(--wb-green-wash);
            border-color: rgba(118, 185, 0, .45);
        }

        .st-key-wb-topbar-ask [data-testid="stButton"] button:hover {
            color: var(--wb-green-hover);
            background: rgba(118, 185, 0, .18);
            border-color: var(--wb-green);
        }

        .wb-top-brand {
            display: flex;
            align-items: center;
            gap: .65rem;
            min-width: max-content;
        }

        .wb-brand-mark {
            display: grid;
            place-items: center;
            width: 1.8rem;
            height: 1.8rem;
            color: var(--wb-green);
            border: 1px solid var(--wb-green);
            border-radius: 4px;
            font-size: .78rem;
            font-weight: 850;
            letter-spacing: -.08em;
        }

        .wb-top-brand-name {
            color: var(--wb-white);
            font-size: .88rem;
            font-weight: 760;
            letter-spacing: -.015em;
            white-space: nowrap;
        }

        .wb-top-user {
            display: flex;
            flex-direction: column;
            gap: .1rem;
            min-width: max-content;
            padding: .28rem .65rem;
            border: 1px solid var(--wb-border);
            border-radius: 5px;
            background: var(--wb-surface);
        }

        .wb-top-user-name {
            color: var(--wb-white);
            font-size: .72rem;
            font-weight: 700;
        }

        .wb-top-user-role {
            color: var(--wb-green);
            font-size: .59rem;
            font-weight: 750;
            letter-spacing: .08em;
            text-transform: uppercase;
        }

        .st-key-wb-secondary-nav {
            margin: 0 0 1.2rem;
            border-bottom: 1px solid var(--wb-border);
        }

        [data-testid="stMain"] .st-key-wb-secondary-nav [data-testid="stHorizontalBlock"] {
            display: flex !important;
            flex-direction: row !important;
            flex-wrap: nowrap !important;
            align-items: stretch;
            gap: .25rem;
        }

        .st-key-wb-secondary-nav [data-testid="stButton"] button {
            min-height: 2.4rem;
            padding: .35rem .85rem;
            color: var(--wb-muted);
            background: transparent;
            border: 0;
            border-bottom: 2px solid transparent;
            border-radius: 0;
            text-align: left;
        }

        .st-key-wb-secondary-nav [data-testid="stButton"] button:hover {
            color: var(--wb-white);
            background: var(--wb-hover);
            border-color: transparent;
        }

        [class*="st-key-wb-tab-active-"] [data-testid="stButton"] button {
            color: var(--wb-white);
            border-bottom: 2px solid var(--wb-green);
        }

        [data-testid="stSidebar"] .wb-brand {
            display: flex;
            align-items: center;
            gap: .65rem;
            padding: .7rem .2rem .9rem;
            border-bottom: 1px solid var(--wb-border);
        }

        .wb-sidebar-brand-name {
            color: var(--wb-white);
            font-size: .88rem;
            font-weight: 760;
        }

        .wb-sidebar-brand-meta {
            margin-top: .13rem;
            color: var(--wb-muted);
            font-size: .6rem;
            letter-spacing: .04em;
        }

        .wb-sidebar-profile {
            margin: .55rem .15rem .35rem;
            padding: .65rem .7rem;
            border: 1px solid var(--wb-border);
            border-radius: 5px;
            background: var(--wb-surface);
        }

        .wb-sidebar-profile-name {
            color: var(--wb-white);
            font-size: .76rem;
            font-weight: 720;
        }

        .wb-sidebar-profile-email {
            margin-top: .18rem;
            color: var(--wb-muted);
            font-size: .64rem;
            overflow-wrap: anywhere;
        }

        .wb-sidebar-profile-role {
            display: inline-block;
            margin-top: .45rem;
            padding: .16rem .38rem;
            color: var(--wb-green);
            background: var(--wb-green-wash);
            border: 1px solid rgba(118, 185, 0, .35);
            border-radius: 3px;
            font-size: .58rem;
            font-weight: 750;
            letter-spacing: .07em;
            text-transform: uppercase;
        }

        .wb-nav-section {
            margin: .8rem .35rem .3rem;
            color: var(--wb-white);
            font-size: .69rem;
            font-weight: 760;
            letter-spacing: .04em;
        }

        [data-testid="stSidebar"] [class*="st-key-wb-nav-item-"] [data-testid="stButton"] button,
        [data-testid="stSidebar"] [class*="st-key-wb-nav-active-"] [data-testid="stButton"] button {
            width: 100%;
            min-height: 2.25rem;
            padding: .35rem .75rem;
            color: var(--wb-muted);
            background: transparent;
            border: 0;
            border-left: 2px solid transparent;
            border-radius: 0;
            text-align: left;
            font-size: .8rem;
            font-weight: 550;
        }

        [data-testid="stSidebar"] [class*="st-key-wb-nav-item-"] [data-testid="stButton"] button:hover {
            color: var(--wb-white);
            background: var(--wb-hover);
        }

        [data-testid="stSidebar"] [class*="st-key-wb-nav-active-"] [data-testid="stButton"] button {
            color: var(--wb-white);
            background: var(--wb-green-wash);
            border-left: 2px solid var(--wb-green);
            font-weight: 750;
        }

        .st-key-wb-runtime-controls {
            margin-top: .7rem;
            padding-top: .7rem;
            border-top: 1px solid var(--wb-border);
        }

        .wb-runtime-heading {
            margin: 0 0 .45rem;
            color: var(--wb-white);
            font-size: .7rem;
            font-weight: 760;
        }

        .wb-runtime-pill {
            display: flex;
            align-items: center;
            gap: .4rem;
            width: fit-content;
            margin: 0 0 .45rem;
            padding: .25rem .48rem;
            color: var(--wb-green);
            background: var(--wb-green-wash);
            border: 1px solid rgba(118, 185, 0, .35);
            border-radius: 4px;
            font-size: .64rem;
            font-weight: 740;
        }

        .wb-runtime-pill.offline {
            color: var(--wb-muted);
            background: var(--wb-surface);
            border-color: var(--wb-border);
        }

        .wb-section-head {
            margin: .15rem 0 .75rem;
        }

        .wb-section-kicker {
            margin-bottom: .35rem;
            color: var(--wb-green);
            font-size: .66rem;
            font-weight: 780;
            letter-spacing: .12em;
            text-transform: uppercase;
        }

        .wb-section-title {
            margin: 0 0 .35rem;
            color: var(--wb-white);
            font-size: clamp(1.7rem, 2.5vw, 2.3rem);
            font-weight: 730;
            letter-spacing: -.045em;
            line-height: 1.15;
        }

        .wb-section-copy {
            max-width: 54rem;
            margin: 0;
            color: var(--wb-muted);
            font-size: .89rem;
            line-height: 1.55;
        }

        .wb-enclave-strip {
            display: flex;
            align-items: center;
            gap: .45rem;
            width: fit-content;
            margin: .6rem 0 .75rem;
            padding: .3rem .5rem;
            color: var(--wb-green);
            background: var(--wb-green-wash);
            border: 1px solid rgba(118, 185, 0, .3);
            border-radius: 4px;
            font-size: .63rem;
            font-weight: 720;
            letter-spacing: .04em;
            text-transform: uppercase;
        }

        .wb-enclave-dot {
            width: .42rem;
            height: .42rem;
            background: var(--wb-green);
            border-radius: 50%;
            box-shadow: 0 0 .45rem rgba(118, 185, 0, .7);
        }

        .wb-context-rail {
            color: var(--wb-body);
        }

        .st-key-wb-context-rail {
            position: sticky;
            top: 6.5rem;
            align-self: start;
            min-width: 0;
            padding: .1rem 0 .25rem 1rem;
            border-left: 1px solid var(--wb-border);
        }

        .st-key-wb-context-rail:before {
            position: absolute;
            top: 0;
            left: -1px;
            width: 2px;
            height: 2.2rem;
            background: var(--wb-green);
            content: "";
        }

        .wb-rail-title {
            margin: .05rem 0 .9rem;
            color: var(--wb-white);
            font-size: .76rem;
            font-weight: 760;
        }

        .wb-rail-eyebrow {
            margin: .9rem 0 .42rem;
            color: var(--wb-green);
            font-size: .61rem;
            font-weight: 780;
            letter-spacing: .11em;
            text-transform: uppercase;
        }

        .wb-rail-item {
            margin: 0 0 .42rem;
            padding: .42rem .5rem;
            background: var(--wb-surface);
            border: 1px solid var(--wb-border);
            border-radius: 5px;
        }

        .wb-rail-label {
            margin-bottom: .16rem;
            color: var(--wb-muted);
            font-size: .58rem;
            font-weight: 700;
            letter-spacing: .06em;
            text-transform: uppercase;
        }

        .wb-rail-value {
            overflow-wrap: anywhere;
            color: var(--wb-body);
            font-size: .7rem;
            font-weight: 620;
            line-height: 1.35;
        }

        .st-key-wb-context-rail [data-testid="stButton"] button {
            min-height: 2rem;
            padding: .3rem .5rem;
            color: var(--wb-muted);
            background: transparent;
            border-color: var(--wb-border);
            text-align: left;
            font-size: .69rem;
        }

        .st-key-wb-context-rail [data-testid="stButton"] button:hover {
            color: var(--wb-white);
            background: var(--wb-hover);
            border-color: var(--wb-green);
        }

        .st-key-wb-login-card {
            max-width: 34rem;
            margin: 0 auto;
            padding: .35rem;
            background: var(--wb-surface);
            border: 1px solid var(--wb-border-strong);
            border-radius: 8px;
        }

        .login-brand {
            margin: .5rem 0 1.25rem;
            text-align: center;
        }

        .login-mark {
            display: grid;
            place-items: center;
            width: 3rem;
            height: 3rem;
            margin: 0 auto .8rem;
            color: var(--wb-green);
            background: var(--wb-surface);
            border: 1px solid var(--wb-green);
            border-radius: 6px;
            font-size: 1.05rem;
            font-weight: 850;
        }

        .login-kicker {
            color: var(--wb-green);
            font-size: .65rem;
            font-weight: 780;
            letter-spacing: .14em;
        }

        .login-brand h1 {
            margin: .45rem 0 .3rem;
            color: var(--wb-white);
            font-size: clamp(1.8rem, 4vw, 2.6rem);
            font-weight: 740;
            letter-spacing: -.05em;
        }

        .login-brand p {
            color: var(--wb-muted);
            font-size: .92rem;
        }

        .login-demo-hint {
            padding: .75rem .85rem;
            color: var(--wb-muted);
            background: var(--wb-surface);
            border: 1px solid var(--wb-border);
            border-radius: 5px;
            font-size: .75rem;
            line-height: 1.7;
        }

        .login-demo-hint code {
            color: var(--wb-body);
            background: var(--wb-surface-raised);
        }

        @media (max-width: 1100px) {
            [data-testid="stMain"] .block-container {
                padding-right: 1.25rem;
                padding-left: 1.25rem;
            }

            .st-key-wb-topbar {
                margin-right: -1.25rem;
                margin-left: -1.25rem;
                padding-right: 1.25rem;
                padding-left: 1.25rem;
            }
        }

        @media (max-width: 850px) {
            .st-key-wb-main-layout [data-testid="stHorizontalBlock"] {
                display: grid !important;
                grid-template-columns: minmax(0, 1fr) !important;
                gap: .65rem !important;
            }

            .st-key-wb-main-layout [data-testid="stColumn"] {
                width: auto !important;
                min-width: 0 !important;
            }

            .st-key-wb-context-rail {
                position: static;
                margin-top: 1rem;
            }

            [data-testid="stMain"] .st-key-wb-topbar [data-testid="stHorizontalBlock"] {
                display: flex !important;
                flex-direction: row !important;
                flex-wrap: nowrap !important;
            }

            [data-testid="stMain"] .st-key-wb-topbar [data-testid="stHorizontalBlock"] {
                gap: .3rem !important;
            }

            [data-testid="stMain"] .st-key-wb-topbar [data-testid="stHorizontalBlock"] > [data-testid="stColumn"]:nth-child(1) {
                flex: 0 0 2.4rem !important;
                width: 2.4rem !important;
            }

            [data-testid="stMain"] .st-key-wb-topbar [data-testid="stHorizontalBlock"] > [data-testid="stColumn"]:nth-child(2) {
                flex: 1 1 7rem !important;
                width: auto !important;
                min-width: 7rem !important;
            }

            [data-testid="stMain"] .st-key-wb-topbar [data-testid="stHorizontalBlock"] > [data-testid="stColumn"]:nth-child(3) {
                flex: 0 0 4.5rem !important;
                width: 4.5rem !important;
            }

            [data-testid="stMain"] .st-key-wb-topbar [data-testid="stHorizontalBlock"] > [data-testid="stColumn"]:nth-child(4) {
                flex: 0 0 4.5rem !important;
                width: 4.5rem !important;
            }

            [data-testid="stMain"] .st-key-wb-topbar [data-testid="stHorizontalBlock"] > [data-testid="stColumn"]:nth-child(5) {
                flex: 0 0 3.5rem !important;
                width: 3.5rem !important;
            }

            .st-key-wb-topbar .wb-top-brand-name {
                display: none;
            }

            .st-key-wb-topbar .wb-top-user {
                min-width: 0;
                max-width: 4.5rem;
                padding: .25rem .35rem;
            }

            .st-key-wb-topbar .wb-top-user-name {
                overflow: hidden;
                text-overflow: ellipsis;
                white-space: nowrap;
            }

            .st-key-wb-topbar [data-testid="stButton"] button {
                padding-right: .25rem;
                padding-left: .25rem;
                font-size: .64rem;
            }
        }

        @media (max-width: 560px) {
            [data-testid="stMain"] .block-container {
                padding: .55rem .8rem 2.5rem;
            }

            .st-key-wb-topbar {
                margin-right: -.8rem;
                margin-left: -.8rem;
                padding: .5rem .8rem;
            }

            .st-key-wb-topbar .wb-top-brand-name {
                display: none;
            }

            .wb-section-title {
                font-size: 1.6rem;
            }

            .wb-enclave-strip {
                flex-wrap: wrap;
            }
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


def apply_login_theme() -> None:
    st.markdown(
        """
        <style>
        [data-testid="stSidebar"] {
            display: none !important;
        }
        [data-testid="stMain"] .block-container {
            max-width: 74rem;
            min-height: 92vh;
            padding-top: 5vh;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


def render_sidebar_brand() -> None:
    st.sidebar.markdown(
        """
        <div class="wb-brand">
            <div class="wb-brand-mark">S/</div>
            <div>
                <div class="wb-sidebar-brand-name">Sovereign AI Workbench</div>
                <div class="wb-sidebar-brand-meta">SIH26117 · Local control plane</div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_sidebar_profile(user: Dict) -> None:
    st.sidebar.markdown(
        f"""
        <div class="wb-sidebar-profile">
            <div class="wb-sidebar-profile-name">{escape(user["full_name"])}</div>
            <div class="wb-sidebar-profile-email">{escape(user["email"])}</div>
            <span class="wb-sidebar-profile-role">{escape(user["role"])}</span>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_runtime_pill(runtime_online: bool, simulation_mode: bool, model_count: int) -> None:
    if simulation_mode:
        label = "Simulation mode"
        state_class = ""
    elif runtime_online:
        label = f"Live Ollama · {model_count} models"
        state_class = ""
    else:
        label = "Ollama offline"
        state_class = "offline"
    st.sidebar.markdown(
        f'<div class="wb-runtime-pill {state_class}">{escape(label)}</div>',
        unsafe_allow_html=True,
    )


def render_section_header(kicker: str, title: str, description: str) -> None:
    if st.session_state.get("simulation_mode", False):
        enclave_status = "Simulation mode · zero cloud egress"
    elif st.session_state.get("runtime_online", False):
        enclave_status = "Local inference online · zero cloud egress"
    else:
        enclave_status = "Local enclave · Ollama offline"
    st.markdown(
        f"""
        <div class="wb-section-head">
            <div class="wb-section-kicker">{escape(kicker)}</div>
            <h1 class="wb-section-title">{escape(title)}</h1>
            <p class="wb-section-copy">{escape(description)}</p>
        </div>
        <div class="wb-enclave-strip" role="status" aria-label="Local enclave status">
            <span class="wb-enclave-dot"></span>
            <span>{escape(enclave_status)}</span>
        </div>
        <hr class="wb-divider">
        """,
        unsafe_allow_html=True,
    )


def render_context_rail(
    runtime_label: str,
    runtime_online: bool,
    reasoning_model: str,
    vision_model: str,
    endpoint: str,
    indexed_documents: int,
    quick_links: List[str],
    hardware: Dict,
    security_score: int,
) -> Optional[str]:
    with st.container(key="wb-context-rail"):
        st.markdown('<div class="wb-rail-title">Runtime &amp; Quick Nav</div>', unsafe_allow_html=True)
        runtime_value = "Connected" if runtime_online else "Unavailable"
        values = (
            ("Runtime", f"{runtime_label} · {runtime_value}"),
            ("Reasoning model", reasoning_model),
            ("Vision model", vision_model),
            ("Endpoint", endpoint),
            ("Indexed docs", str(indexed_documents)),
            ("Hardware", f"CPU {hardware['cpu_percent']:.1f}% · RAM {hardware['ram_used_gb']:.1f}/{hardware['ram_total_gb']:.1f} GB"),
            ("Security score", f"{security_score}/100"),
            ("Egress", "ZERO-CLOUD-EGRESS"),
        )
        for label, value in values:
            st.markdown(
                f"""
                <div class="wb-rail-item">
                    <div class="wb-rail-label">{escape(label)}</div>
                    <div class="wb-rail-value">{escape(value)}</div>
                </div>
                """,
                unsafe_allow_html=True,
            )
        st.markdown('<div class="wb-rail-eyebrow">Quick Jump</div>', unsafe_allow_html=True)
        for index, workspace in enumerate(quick_links):
            if st.button(
                workspace,
                key=f"wb_context_jump_{index}_{workspace.lower().replace(' ', '_')}",
                use_container_width=True,
            ):
                return workspace
    return None


def render_info_panel(title: str, description: str, items: List[Dict[str, str]]) -> None:
    st.markdown(
        f"""
        <div class="wb-section-head">
            <div class="wb-section-kicker">Workbench / Reference</div>
            <h1 class="wb-section-title">{escape(title)}</h1>
            <p class="wb-section-copy">{escape(description)}</p>
        </div>
        <hr class="wb-divider">
        """,
        unsafe_allow_html=True,
    )
    for item in items:
        with st.container(border=True):
            st.markdown(f"**{item['title']}**")
            st.caption(item["description"])
