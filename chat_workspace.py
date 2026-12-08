import base64
from io import BytesIO
from pathlib import Path
import time
from typing import Dict, Optional, Tuple

import streamlit as st
from PIL import Image, ImageOps, UnidentifiedImageError

from core_engine import (
    ModelRequestError,
    evaluate_prompt_security,
    sanitize_sovereign_input,
    stream_open_weight_model,
)
from document_utils import DocumentProcessingError, extract_document_text
from local_store import (
    conversation_exists,
    create_conversation,
    delete_conversation,
    get_messages,
    list_conversations,
    log_event,
    save_message,
)
from ui_theme import render_section_header


CHAT_UPLOAD_TYPES = ["txt", "pdf", "csv", "md", "png", "jpg", "jpeg", "webp"]
IMAGE_TYPES = {".png", ".jpg", ".jpeg", ".webp"}
MAX_CHAT_ATTACHMENT_BYTES = 20 * 1024 * 1024


def _format_conversation(conversation_id: str, conversations: list) -> str:
    for conversation in conversations:
        if conversation["id"] == conversation_id:
            return conversation["title"]
    return "Conversation"


def _extract_attachment(uploaded_file) -> Tuple[str, Optional[str], str]:
    if uploaded_file is None:
        return "", None, ""
    data = uploaded_file.getvalue()
    if len(data) > MAX_CHAT_ATTACHMENT_BYTES:
        raise DocumentProcessingError("Attachments must be 20 MB or smaller.")

    extension = Path(uploaded_file.name).suffix.lower()
    if extension not in IMAGE_TYPES:
        text = extract_document_text(uploaded_file.name, data)
        return text, None, "document"

    try:
        with Image.open(BytesIO(data)) as source:
            image = ImageOps.exif_transpose(source).convert("RGB")
            output = BytesIO()
            image.save(output, format="PNG")
    except (UnidentifiedImageError, OSError) as exc:
        raise DocumentProcessingError("That image could not be opened.") from exc
    encoded = base64.b64encode(output.getvalue()).decode("ascii")
    return "", encoded, "image"


def _message_context(messages: list) -> str:
    history = messages[-8:]
    parts = []
    for item in history:
        content = item["content"]
        if len(content) > 6000:
            content = content[:6000] + "\n[Earlier content truncated for context size.]"
        parts.append(f"{item['role'].upper()}: {content}")
    return "\n\n".join(parts)


def render_sovereign_chat(
    user: Dict,
    base_url: str,
    llm_model: str,
    vlm_model: str,
    simulation_mode: bool,
) -> None:
    render_section_header(
        "Workspaces / Private assistant",
        "Sovereign Chat",
        "A persistent, local-only conversation space. Prompts are scrubbed before model inference when the privacy shield is enabled.",
    )
    error_notice = st.session_state.pop("chat_error_notice", None)
    if error_notice:
        st.error(error_notice)

    conversations = list_conversations(user["id"])
    conversation_ids = [item["id"] for item in conversations]
    active_id = st.session_state.get("active_chat_id")
    if active_id not in conversation_ids or not conversation_exists(active_id, user["id"]):
        if conversations:
            active_id = conversations[0]["id"]
        else:
            active_id = create_conversation(user["id"])
            log_event("chat_created", actor=user)
        st.session_state["active_chat_id"] = active_id

    top_left, top_right = st.columns([3, 1])
    with top_left:
        active_id = st.selectbox(
            "Conversation history",
            [item["id"] for item in conversations] or [active_id],
            index=(
                [item["id"] for item in conversations].index(active_id)
                if active_id in conversation_ids
                else 0
            ),
            format_func=lambda value: _format_conversation(value, conversations),
            key="chat_selector",
        )
        st.session_state["active_chat_id"] = active_id
    with top_right:
        if st.button("New chat", type="primary", use_container_width=True):
            new_id = create_conversation(user["id"])
            st.session_state["active_chat_id"] = new_id
            st.session_state.pop("chat_selector", None)
            log_event("chat_created", actor=user)
            st.rerun()

    delete_col, privacy_col = st.columns([1, 2])
    with delete_col:
        if st.button("Delete conversation", help="Permanently remove this conversation and its messages."):
            if delete_conversation(active_id, user["id"]):
                log_event("chat_deleted", actor=user, details={"conversation_id": active_id})
                st.session_state.pop("active_chat_id", None)
                st.session_state.pop("chat_selector", None)
                st.rerun()
    with privacy_col:
        redact_pii = st.toggle(
            "Redact PII before inference",
            value=True,
            key="chat_redact_pii",
            help="Masks Aadhaar IDs, PANs, phone numbers, emails, IP addresses, and secret-like tokens before inference.",
        )

    messages = get_messages(active_id, user["id"])
    for message in messages:
        with st.chat_message(message["role"]):
            st.markdown(message["content"])

    attachment_nonce = st.session_state.setdefault("chat_attachment_nonce", 0)
    attachment = st.file_uploader(
        "Optional local attachment",
        type=CHAT_UPLOAD_TYPES,
        key=f"chat_attachment_{attachment_nonce}",
        help="TXT, PDF, CSV, MD, PNG, JPG or WEBP · maximum 20 MB",
    )
    if attachment and Path(attachment.name).suffix.lower() in IMAGE_TYPES and redact_pii:
        st.caption(
            "The privacy shield scrubs text; image pixels are sent to the local vision model unchanged. Redact visible identifiers first."
        )
    prompt = st.chat_input("Ask your local assistant…")
    if not prompt:
        return

    try:
        attachment_text, image_b64, attachment_kind = _extract_attachment(attachment)
    except DocumentProcessingError as exc:
        st.error(str(exc))
        return

    safe_attachment_name = Path(attachment.name).name if attachment else ""
    filename_counts = {}
    if attachment and redact_pii:
        safe_attachment_name, filename_counts = sanitize_sovereign_input(safe_attachment_name)

    full_prompt = prompt.strip()
    if attachment_text:
        full_prompt += f"\n\nAttachment content ({safe_attachment_name}):\n{attachment_text[:30000]}"
    if redact_pii:
        clean_prompt, pii_counts = sanitize_sovereign_input(full_prompt)
    else:
        clean_prompt, pii_counts = full_prompt, {}

    security_verdict = evaluate_prompt_security(full_prompt)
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
                "source": "chat",
                "score": security_verdict["score"],
                "risk": security_verdict["risk"],
                "indicators": security_verdict["indicators"],
            },
        )
        st.toast("High-risk prompt blocked by the security firewall.", icon="🛡️")
        st.error("This prompt was blocked. Remove instruction overrides or data-exfiltration requests and try again.")
        if attachment:
            st.session_state["chat_attachment_nonce"] = attachment_nonce + 1
        return

    for label, count in filename_counts.items():
        pii_counts[label] = pii_counts.get(label, 0) + count
    attachment_note = f"\n\n_Attachment: {safe_attachment_name}_" if attachment else ""
    displayed_user_message = clean_prompt + attachment_note
    save_message(
        active_id,
        "user",
        displayed_user_message,
        title=clean_prompt.splitlines()[0][:80] or "New conversation",
    )
    with st.chat_message("user"):
        st.markdown(displayed_user_message)
        if pii_counts:
            st.caption("Privacy shield · scrubbed " + ", ".join(
                f"{count} {label.replace('_', ' ').lower()}" for label, count in pii_counts.items()
            ))
        if attachment and attachment_kind == "image":
            st.caption(f"Image attached: {safe_attachment_name} · EXIF metadata stripped")

    model = vlm_model if image_b64 else llm_model
    context = _message_context(get_messages(active_id, user["id"]))
    log_event(
        "chat_query",
        actor=user,
        details={
            "conversation_id": active_id,
            "model": model,
            "attachment_type": attachment_kind or "none",
            "redaction_count": sum(pii_counts.values()),
        },
    )
    if pii_counts:
        log_event(
            "pii_redaction",
            actor=user,
            details={"source": "chat", "counts": pii_counts},
        )
    if attachment:
        log_event(
            "file_upload",
            actor=user,
            details={
                "source": "chat",
                "filename": Path(attachment.name).name,
                "kind": attachment_kind,
                "size_bytes": attachment.size,
            },
        )
    try:
        with st.chat_message("assistant"):
            started_at = time.perf_counter()
            stream_telemetry: Dict[str, float] = {}
            with st.spinner(f"Consulting {model} locally…"):
                response = st.write_stream(
                    stream_open_weight_model(
                        model_name=model,
                        prompt=context,
                        system_prompt=(
                            "You are the Sovereign AI Workbench local assistant. "
                            "Answer clearly, cite supplied local context where relevant, and never claim network access."
                        ),
                        image_b64=image_b64 or "",
                        base_url=base_url,
                        simulation_mode=simulation_mode,
                        redact_pii=False,
                        telemetry=stream_telemetry,
                    )
                )
            elapsed = max(time.perf_counter() - started_at, 0.001)
            tokens = stream_telemetry.get(
                "token_count",
                float(len(str(response).split())),
            )
            rate = stream_telemetry.get("tokens_per_second", tokens / elapsed)
            rate_label = (
                f"{rate:.1f} tokens/s"
                if "tokens_per_second" in stream_telemetry
                else f"~{rate:.1f} tokens/s (estimated)"
            )
            st.caption(
                f"Latency {elapsed * 1000:.0f} ms · {rate_label} · local stream"
            )
            if pii_counts:
                st.caption("PII redaction applied before the request was sent.")
        save_message(active_id, "assistant", str(response))
        if attachment:
            st.session_state["chat_attachment_nonce"] = attachment_nonce + 1
            st.rerun()
    except ModelRequestError as exc:
        log_event(
            "chat_request_failed",
            actor=user,
            details={"model": model, "reason": str(exc)},
        )
        if attachment:
            st.session_state["chat_error_notice"] = str(exc)
            st.session_state["chat_attachment_nonce"] = attachment_nonce + 1
            st.rerun()
        st.error(str(exc))
