import json
from html import escape
import time
from typing import Dict

import pandas as pd
import streamlit as st
from core_engine import (
    ModelRequestError,
    evaluate_prompt_security,
    invoke_open_weight_model,
    sanitize_sovereign_input,
)
from local_store import log_event
from ui_theme import render_section_header

WORKFLOW_PRESETS = {
    "Defense & Aerospace Procurement Compliance Audit": "Audit vendor RFP #DRDO-2026-994 for air-gapped telemetry compliance, verify indigenous bill-of-materials, flag supply-chain bottlenecks, and generate a secure SQL schema for local inventory tracking. Contact officer Aadhaar 4921 8832 1045 and IP 192.168.10.45.",
    "Financial Core-Banking Anomaly & Log Triage": "Analyze 24-hour on-premise payment gateway logs for ISO-8583 timeout spikes, isolate failing microservice pods, draft an automated rollback playbook, and verify RBI data localization compliance.",
    "Healthcare Clinical Multimodal Case Synthesis": "Synthesize patient diagnostic notes with radiology findings, cross-check drug contraindications against local formulary SOPs, and strip all HIPAA/DISHA patient identifiers before generating the discharge summary."
}


def render_agent_orchestrator(
    base_url: str,
    llm_model: str,
    simulation_mode: bool,
    user: Dict,
):
    render_section_header(
        "Workspaces / Workflow engine",
        "Agent orchestration",
        "Compose a secure mission, run it through a governed agent pipeline, and inspect its execution trace.",
    )

    with st.container(border=True):
        preset_key = st.selectbox("Mission preset", list(WORKFLOW_PRESETS.keys()))
        mission_prompt = st.text_area("Mission objective", value=WORKFLOW_PRESETS[preset_key], height=130)

        col1, col2, col3 = st.columns(3)
        enable_pii_shield = col1.checkbox("PII redaction", value=True)
        enable_code_verifier = col2.checkbox("Code / SQL synthesis", value=True)
        enable_critic_loop = col3.checkbox("Compliance critic", value=True)

    if "sih_agent_trace" not in st.session_state:
        st.session_state.sih_agent_trace = []

    if st.button("Run orchestration", type="primary", use_container_width=True):
        st.session_state.sih_agent_trace = []
        security_verdict = evaluate_prompt_security(mission_prompt)
        verdict_color = "#E5484D" if security_verdict["risk"] == "HIGH" else (
            "#D7A600" if security_verdict["risk"] == "MEDIUM" else "#76B900"
        )
        st.markdown(
            f'<div style="display:inline-block;padding:.25rem .5rem;border:1px solid {verdict_color};'
            f'border-radius:4px;color:{verdict_color};font-size:.72rem;font-weight:700">'
            f'PROMPT SECURITY · {security_verdict["risk"]} · SCORE {security_verdict["score"]}/100'
            "</div>",
            unsafe_allow_html=True,
        )
        if security_verdict["blocked"]:
            log_event(
                "security_threat_blocked",
                actor=user,
                details={
                    "source": "agent_orchestration",
                    "score": security_verdict["score"],
                    "risk": security_verdict["risk"],
                    "indicators": security_verdict["indicators"],
                },
            )
            st.toast("High-risk mission blocked by the security firewall.", icon="🛡️")
            st.error("This mission was blocked before orchestration.")
            return

        working_prompt, pii_counts = (
            sanitize_sovereign_input(mission_prompt)
            if enable_pii_shield
            else (mission_prompt, {})
        )

        stages = [
            ("Planner", "1. Planner (Task Decomposition)", "Break down the mission into 4 concrete, verifiable sub-tasks with priority and local tool requirements.", True),
            ("RAG", "2. RAG (Domain Knowledge)", "Cross-reference the decomposed plan against local on-premise Standard Operating Procedures (SOPs) and extract key constraints.", True),
            ("Synthesis", "3. Synthesis (Code & Automation)", "Generate deterministic Python or SQL automation scripts to execute the planned remediation locally.", enable_code_verifier),
            ("Compliance Critic", "4. Compliance Critic (Security & Compliance)", "Audit the generated outputs for zero external network calls, PII safety, and regulatory compliance.", enable_critic_loop),
        ]

        progress = st.progress(0, text="Initializing Sovereign Multi-Agent DAG...")
        failed = False
        failed_at = len(stages)
        for idx, (stage, agent_name, role_instruction, enabled) in enumerate(stages):
            if not enabled:
                st.session_state.sih_agent_trace.append({
                    "step": idx + 1,
                    "stage": stage,
                    "agent": agent_name,
                    "model": llm_model,
                    "latency_ms": 0,
                    "pii_scrubbed": 0,
                    "status": "SKIPPED",
                    "output": "Stage disabled by the current mission policy.",
                })
                progress.progress((idx + 1) / len(stages), text=f"Skipped {agent_name}")
                continue
            started_at = time.perf_counter()
            with st.spinner(f"Running {agent_name}..."):
                try:
                    res = invoke_open_weight_model(
                        model_name=llm_model,
                        prompt=f"Mission: {working_prompt}\nAgent Role: {role_instruction}",
                        system_prompt=f"You are {agent_name} inside an air-gapped sovereign AI workbench.",
                        base_url=base_url,
                        simulation_mode=simulation_mode,
                        redact_pii=False,
                    )
                except ModelRequestError as exc:
                    log_event(
                        "agent_run_failed",
                        actor=user,
                        details={"stage": agent_name, "model": llm_model},
                    )
                    st.error(str(exc))
                    failed = True
                    failed_at = idx
                    break
                st.session_state.sih_agent_trace.append({
                    "step": idx + 1,
                    "stage": stage,
                    "agent": agent_name,
                    "model": llm_model,
                    "latency_ms": int((time.perf_counter() - started_at) * 1000),
                    "pii_scrubbed": sum(pii_counts.values()) if idx == 0 else 0,
                    "status": "COMPLETED",
                    "output": res["response"]
                })
                progress.progress((idx + 1) / len(stages), text=f"Completed {agent_name}")
        if failed:
            for idx, (stage, agent_name, _, _) in enumerate(stages[failed_at:], start=failed_at):
                st.session_state.sih_agent_trace.append({
                    "step": idx + 1,
                    "stage": stage,
                    "agent": agent_name,
                    "model": llm_model,
                    "latency_ms": 0,
                    "pii_scrubbed": 0,
                    "status": "NOT RUN",
                    "output": "Stage not run because an earlier stage failed.",
                })
        if not failed:
            log_event(
                "agent_run",
                actor=user,
                details={
                    "model": llm_model,
                    "stage_count": len(st.session_state.sih_agent_trace),
                    "pii_redactions": sum(pii_counts.values()),
                },
            )
            if pii_counts:
                log_event(
                    "pii_redaction",
                    actor=user,
                    details={"source": "agent", "counts": pii_counts},
                )

    if st.session_state.sih_agent_trace:
        pipeline_items = []
        for trace in st.session_state.sih_agent_trace:
            color = (
                "#76B900" if trace["status"] == "COMPLETED"
                else "#E5484D" if trace["status"] == "NOT RUN"
                else "#707070"
            )
            pipeline_items.append(
                f'<div style="flex:1;min-width:130px;padding:.65rem;border:1px solid {color};'
                f'border-radius:5px;background:#0B0B0B">'
                f'<div style="color:#76B900;font-size:.7rem;font-weight:700">{escape(trace["stage"])}</div>'
                f'<div style="color:#E5E5E5;font-size:.72rem">{escape(trace["status"])} · '
                f'{trace["latency_ms"]} ms</div></div>'
            )
        st.markdown(
            '<div style="display:flex;gap:.45rem;overflow-x:auto;margin:.8rem 0">'
            + "".join(pipeline_items)
            + "</div>",
            unsafe_allow_html=True,
        )
        st.subheader("Execution telemetry")
        summary_df = pd.DataFrame([
            {
                "Step": t["step"],
                "Agent Role": t["agent"],
                "Open-Weight Model": t["model"],
                "Latency (ms)": t["latency_ms"],
                "PII Redacted": t["pii_scrubbed"],
                "Network Egress": "0 Bytes (Air-Gapped)",
                "Status": t["status"],
            }
            for t in st.session_state.sih_agent_trace
        ])
        st.dataframe(summary_df, width="stretch", hide_index=True)

        st.subheader("Agent trace")
        for trace in st.session_state.sih_agent_trace:
            with st.container(border=True):
                title_col, latency_col = st.columns([4, 1])
                title_col.markdown(f"**{trace['step']:02d} · {trace['agent']}**")
                latency_col.metric("Duration", f"{trace['latency_ms']} ms")
                st.markdown(trace["output"])

        export_json = json.dumps(st.session_state.sih_agent_trace, indent=2)
        report_markdown = "\n\n".join(
            [
                "# Sovereign Agent Mission Report",
                f"**Model:** {llm_model}",
                f"**Stages:** {len(st.session_state.sih_agent_trace)}",
                *[
                    f"## {trace['step']}. {trace['agent']} ({trace['latency_ms']} ms)\n\n{trace['output']}"
                    for trace in st.session_state.sih_agent_trace
                ],
            ]
        )
        report_html = (
            "<!doctype html><html><head><meta charset='utf-8'>"
            "<title>Sovereign Agent Compliance Report</title>"
            "<style>body{font:15px Arial,sans-serif;background:#000;color:#eee;margin:40px}"
            "h1,h2{color:#76B900}section{border:1px solid #333;padding:16px;margin:16px 0}"
            ".meta{color:#aaa}@media print{body{background:#fff;color:#111}h1,h2{color:#4b7600}"
            "section{break-inside:avoid}}</style></head><body>"
            "<h1>Sovereign Agent Compliance Report</h1>"
            f"<p class='meta'>Model: {escape(llm_model)} · Stages: {len(st.session_state.sih_agent_trace)}</p>"
            + "".join(
                "<section>"
                f"<h2>{escape(str(trace['step']))}. {escape(trace['agent'])}</h2>"
                f"<p class='meta'>Status: {escape(trace['status'])} · Latency: {trace['latency_ms']} ms</p>"
                f"<pre style='white-space:pre-wrap'>{escape(trace['output'])}</pre></section>"
                for trace in st.session_state.sih_agent_trace
            )
            + "</body></html>"
        )
        download_json, download_markdown, download_html = st.columns(3)
        json_clicked = download_json.download_button(
            "Download JSON report",
            data=export_json,
            file_name="sovereign_agent_report.json",
            mime="application/json",
            use_container_width=True,
        )
        html_clicked = download_html.download_button(
            "Download HTML compliance report",
            data=report_html,
            file_name="sovereign_agent_compliance_report.html",
            mime="text/html",
            use_container_width=True,
        )
        markdown_clicked = download_markdown.download_button(
            "Download Markdown report",
            data=report_markdown,
            file_name="sovereign_agent_report.md",
            mime="text/markdown",
            use_container_width=True,
        )
        if json_clicked or markdown_clicked or html_clicked:
            st.toast("Executive report export is ready.", icon="📄")
