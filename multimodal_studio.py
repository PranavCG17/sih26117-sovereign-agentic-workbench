from io import BytesIO
from pathlib import Path
from typing import Dict, Optional, Tuple

import streamlit as st
from PIL import Image, ImageOps, UnidentifiedImageError
from core_engine import (
    ModelRequestError,
    evaluate_prompt_security,
    generate_sample_schematic_image,
    encode_pil_to_base64,
    invoke_open_weight_model
)
from local_store import log_event
from ui_theme import render_section_header


MAX_IMAGE_BYTES = 20 * 1024 * 1024
IMAGE_TYPES = ["png", "jpg", "jpeg", "webp"]


def _read_uploaded_image(uploaded_file) -> Tuple[Optional[Image.Image], Optional[str]]:
    if uploaded_file is None:
        return None, None
    data = uploaded_file.getvalue()
    if len(data) > MAX_IMAGE_BYTES:
        return None, "Images must be 20 MB or smaller."
    try:
        with Image.open(BytesIO(data)) as image:
            return ImageOps.exif_transpose(image).convert("RGB"), None
    except (UnidentifiedImageError, OSError):
        return None, "That image could not be opened."


def render_multimodal_studio(
    base_url: str,
    vlm_model: str,
    simulation_mode: bool,
    user: Dict,
):
    render_section_header(
        "Workspaces / Visual intelligence",
        "Vision studio",
        "Inspect diagrams and documents with a local vision model, then review the findings and guardrail audit.",
    )

    col_left, col_right = st.columns([1, 1])

    with col_left:
        with st.container(border=True):
            st.subheader("Inspection asset")
            sample_col, upload_col = st.columns(2)
            if sample_col.button("Load Sample Industrial Inspection", type="secondary"):
                st.session_state["vision_sample_loaded"] = True
                st.session_state["vision_result"] = None
                st.session_state.pop("vision_upload", None)
            uploaded = upload_col.file_uploader(
                "Upload PNG / JPG / WEBP",
                type=IMAGE_TYPES,
                label_visibility="collapsed",
                key="vision_upload",
            )
            st.caption(
                "Images are processed locally. Text prompts are scrubbed; redact visible identifiers in image pixels before upload."
            )

            loaded_img = None
            asset_name = "Built-in industrial inspection"
            if uploaded is not None:
                st.session_state["vision_sample_loaded"] = False
                loaded_img, image_error = _read_uploaded_image(uploaded)
                asset_name = Path(uploaded.name).name
                if image_error:
                    st.error(image_error)
                elif loaded_img is not None:
                    st.caption("EXIF metadata stripped before local model inference.")
            elif st.session_state.get("vision_sample_loaded"):
                loaded_img = generate_sample_schematic_image()

            vlm_prompt = st.text_area(
                "Analysis instruction",
                value=(
                    "Inspect the industrial asset. Return a structured report with: executive finding, "
                    "OCR / extracted fields, engineering interpretation, defects or anomalies, confidence, "
                    "and recommended next steps. Do not invent measurements that are not visible."
                ),
                height=120,
            )

            run_vlm = st.button("Analyze asset locally", type="primary", use_container_width=True)

    with col_right:
        with st.container(border=True):
            st.subheader("Visual evidence & analysis")
            if loaded_img is not None:
                st.image(loaded_img, caption=asset_name, width="stretch")

            if run_vlm:
                if loaded_img is None:
                    st.warning("Load the sample inspection or upload an image to continue.")
                else:
                    verdict = evaluate_prompt_security(vlm_prompt)
                    if verdict["risk"] == "HIGH":
                        log_event(
                            "security_threat_blocked",
                            actor=user,
                            details={
                                "source": "vision",
                                "score": verdict["score"],
                                "risk": verdict["risk"],
                                "indicators": verdict["indicators"],
                            },
                        )
                        st.toast("High-risk vision instruction blocked.", icon="🛡️")
                        st.error("This instruction was blocked before vision inference.")
                        return
                    if uploaded is not None:
                        log_event(
                            "file_upload",
                            actor=user,
                            details={
                                "source": "vision",
                                "filename": asset_name,
                                "kind": "image",
                                "size_bytes": uploaded.size,
                            },
                        )
                    try:
                        with st.spinner(f"Running {vlm_model} on the local image…"):
                            result = invoke_open_weight_model(
                                model_name=vlm_model,
                                prompt=vlm_prompt,
                                system_prompt=(
                                    "You are a careful industrial inspection analyst. Separate direct visual "
                                    "observations from inferences. Use the requested structured report."
                                ),
                                image_b64=encode_pil_to_base64(loaded_img),
                                base_url=base_url,
                                simulation_mode=simulation_mode,
                            )
                        st.session_state["vision_result"] = result
                        st.session_state["vision_result_asset"] = asset_name
                        st.toast("Local vision security checks complete.", icon="🛡️")
                        log_event(
                            "vision_analysis",
                            actor=user,
                            details={
                                "model": vlm_model,
                                "asset": asset_name,
                                "mode": result["mode"],
                                "redaction_count": sum(result["pii_redacted"].values()),
                            },
                        )
                        if result["pii_redacted"]:
                            log_event(
                                "pii_redaction",
                                actor=user,
                                details={
                                    "source": "vision",
                                    "counts": result["pii_redacted"],
                                },
                            )
                    except ModelRequestError as exc:
                        log_event(
                            "vision_analysis_failed",
                            actor=user,
                            details={"model": vlm_model, "asset": asset_name},
                        )
                        st.error(str(exc))

            result = (
                st.session_state.get("vision_result")
                if st.session_state.get("vision_result_asset") == asset_name
                else None
            )
            if result:
                metric_a, metric_b, metric_c = st.columns(3)
                metric_a.metric("Mode", result["mode"])
                metric_b.metric("Latency", f"{result['latency_ms']} ms")
                metric_c.metric("PII items scrubbed", sum(result["pii_redacted"].values()))
                if result["pii_redacted"]:
                    st.caption(f"Prompt privacy shield · {result['pii_redacted']}")
                st.markdown(result["response"])
            else:
                st.info("Load an image to preview it here, then run a local inspection to generate the report.")
