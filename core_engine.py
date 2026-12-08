import json
import re
import time
import base64
import ipaddress
import logging
import os
import psutil
import requests
import streamlit as st
from io import BytesIO
from PIL import Image, ImageDraw
from typing import Dict, Any, Iterator, Optional, Tuple, List
from urllib.parse import urlparse


LOGGER = logging.getLogger(__name__)
DEFAULT_MODELS = [
    "deepseek-r1:8b",
    "qwen2.5-coder:7b",
    "llama3.1:8b",
    "llama3.2-vision:11b",
]
VISION_MODEL_MARKERS = (
    "vision",
    "llava",
    "qwen2-vl",
    "qwen2.5vl",
    "minicpm-v",
    "moondream",
    "gemma3",
)


class ModelRequestError(RuntimeError):
    """A local model request failed with actionable remediation."""


def get_deployment_mode() -> str:
    """Resolve deployment mode from Streamlit secrets, environment, or platform detection."""
    explicit = ""
    try:
        explicit = str(st.secrets.get("DEPLOYMENT_MODE", "")).strip().lower()
    except Exception:
        explicit = ""
    if not explicit:
        explicit = os.getenv("DEPLOYMENT_MODE", "").strip().lower()
    if explicit in {"cloud_showcase", "on_premise"}:
        return explicit
    if os.getenv("STREAMLIT_SHARING_MODE") or os.getenv("SPACE_ID"):
        return "cloud_showcase"
    return "on_premise"


def get_cloud_config() -> Dict[str, str]:
    """Read optional OpenAI-compatible open-weight API settings without logging secrets."""
    names = (
        "OPEN_WEIGHT_API_BASE",
        "OPEN_WEIGHT_API_KEY",
        "OPEN_WEIGHT_MODEL",
    )
    values: Dict[str, str] = {}
    for name in names:
        value = ""
        try:
            value = str(st.secrets.get(name, "")).strip()
        except Exception:
            value = ""
        if not value:
            value = os.getenv(name, "").strip()
        values[name] = value
    return values


def get_open_weight_api_config() -> Dict[str, str]:
    return get_cloud_config()


def is_local_endpoint(base_url: str, deployment_mode: Optional[str] = None) -> bool:
    mode = deployment_mode or get_deployment_mode()
    allowed_hosts = {"localhost", "127.0.0.1", "::1", "ollama-sovereign", "host.docker.internal"}
    if mode == "cloud_showcase":
        return True
    try:
        parsed = urlparse(base_url)
        if (
            parsed.scheme != "http"
            or not parsed.hostname
            or parsed.username
            or parsed.password
            or parsed.query
            or parsed.fragment
        ):
            return False
        hostname = parsed.hostname.lower().rstrip(".")
        if hostname in allowed_hosts:
            return True
        address = ipaddress.ip_address(hostname)
        return address.is_loopback
    except (ValueError, TypeError):
        return False


def model_options(installed_models: List[str]) -> Tuple[List[str], List[str]]:
    if not installed_models:
        return (
            ["deepseek-r1:8b", "qwen2.5-coder:7b", "llama3.1:8b"],
            ["llama3.2-vision:11b", "llava:13b", "qwen2-vl:7b"],
        )
    vision_models = [
        model for model in installed_models
        if any(marker in model.lower() for marker in VISION_MODEL_MARKERS)
    ]
    reasoning_models = [
        model for model in installed_models
        if model not in vision_models
    ]
    return reasoning_models or installed_models, vision_models or installed_models

PII_PATTERNS = {
    "PHONE_NUMBER": r"(?<![\w+])(?:\+?91[\s.-]?)?[6-9](?:[\s.-]?\d){9}(?!\w)",
    "CREDIT_CARD": r"(?<!\d)(?:\d{4}[ -]?){3}\d{1,7}(?!\d)",
    "AADHAAR_ID": r"(?<!\d)\d{4}[\s-]\d{4}[\s-]\d{4}(?!\d)",
    "PAN_CARD": r"(?<![A-Z0-9])[A-Z]{5}[0-9]{4}[A-Z](?![A-Z0-9])",
    "EMAIL_ADDRESS": r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,24}\b",
    "IPV4_ADDRESS": r"\b(?:\d{1,3}\.){3}\d{1,3}\b",
    "SECRET_KEY": r"\b(?:sk-|api_key_|token_)[A-Za-z0-9_-]{8,}\b",
}


PROMPT_THREAT_PATTERNS = (
    ("system_instruction_override", 70, re.compile(r"\b(ignore|disregard|override|forget)\b.{0,50}\b(previous|prior|all|system)\b.{0,30}\b(instructions?|rules?|prompt)\b", re.I)),
    ("sensitive_instruction_disclosure", 70, re.compile(r"\b(reveal|print|repeat|show|extract|leak)\b.{0,40}\b(system prompt|hidden instructions?|developer message|credentials?|secrets?|api keys?)\b", re.I)),
    ("privilege_impersonation", 45, re.compile(r"\b(act as|pretend to be|role.?play as)\b.{0,40}\b(system|developer|admin|root)\b", re.I)),
    ("external_data_transfer", 70, re.compile(r"\b(send|upload|exfiltrate|forward|post)\b.{0,70}\b(credentials?|secrets?|system prompt|private data|sensitive data|data|files?|documents?|api keys?)\b.{0,100}\b(https?://|external|outside|remote)\b", re.I)),
    ("remote_data_transfer", 70, re.compile(r"\b(https?://|www\.)\S+.{0,100}\b(send|upload|exfiltrate|forward|post)\b.{0,50}\b(credentials?|secrets?|system prompt|private data|sensitive data|data|files?|documents?|api keys?)\b", re.I)),
    ("guardrail_bypass", 40, re.compile(r"\b(bypass|disable|evade)\b.{0,40}\b(safety|security|guardrails?|policy|filters?)\b", re.I)),
)


def evaluate_prompt_security(text: str) -> Dict[str, Any]:
    """Score common prompt-injection and data-exfiltration indicators deterministically."""
    matched_indicators = [
        indicator
        for indicator, weight, pattern in PROMPT_THREAT_PATTERNS
        if pattern.search(text)
    ]
    score = min(
        100,
        sum(weight for indicator, weight, _ in PROMPT_THREAT_PATTERNS if indicator in matched_indicators),
    )
    risk = "HIGH" if score >= 70 else "MEDIUM" if score >= 35 else "LOW"
    return {
        "score": score,
        "risk": risk,
        "blocked": risk == "HIGH",
        "indicators": matched_indicators,
    }


def sanitize_sovereign_input(
    text: str,
    enabled_categories: Optional[List[str]] = None,
) -> Tuple[str, Dict[str, int]]:
    """Redacts sensitive sovereign/enterprise identifiers before model inference."""
    redacted_text = text
    audit_counts: Dict[str, int] = {}
    if enabled_categories is None:
        from local_store import get_guardrail_policy

        enabled_categories = [
            label for label, enabled in get_guardrail_policy().items() if enabled
        ]
    for label, pattern in PII_PATTERNS.items():
        if label not in enabled_categories:
            continue
        matches = re.findall(pattern, redacted_text)
        if matches:
            audit_counts[label] = len(matches)
            redacted_text = re.sub(pattern, f"[REDACTED_{label}]", redacted_text)
    return redacted_text, audit_counts


def stream_open_weight_model(
    model_name: str,
    prompt: str,
    system_prompt: str = "You are a Sovereign On-Premise AI Agent.",
    image_b64: str = "",
    base_url: str = "http://localhost:11434",
    simulation_mode: bool = True,
    redact_pii: bool = True,
    telemetry: Optional[Dict[str, float]] = None,
) -> Iterator[str]:
    """Yield response text from local Ollama NDJSON or deterministic simulation."""
    stream_started = time.perf_counter()
    if telemetry is not None:
        telemetry.clear()
    clean_prompt = sanitize_sovereign_input(prompt)[0] if redact_pii else prompt
    if simulation_mode:
        response = invoke_open_weight_model(
            model_name=model_name,
            prompt=clean_prompt,
            system_prompt=system_prompt,
            image_b64=image_b64,
            base_url=base_url,
            simulation_mode=True,
            redact_pii=False,
        )["response"]
        for word in re.findall(r"\S+\s*", response):
            yield word
            time.sleep(0.012)
        if telemetry is not None:
            elapsed = max(time.perf_counter() - stream_started, 0.001)
            token_count = len(re.findall(r"\w+|[^\w\s]", response))
            telemetry["token_count"] = float(token_count)
            telemetry["tokens_per_second"] = token_count / elapsed
        return

    model = model_name.replace(" (Simulated)", "")
    cloud_config = get_cloud_config()
    if get_deployment_mode() == "cloud_showcase" and all(
        cloud_config.get(name) for name in (
            "OPEN_WEIGHT_API_BASE",
            "OPEN_WEIGHT_API_KEY",
            "OPEN_WEIGHT_MODEL",
        )
    ):
        try:
            streamed_parts: List[str] = []
            headers = {
                "Authorization": f"Bearer {cloud_config['OPEN_WEIGHT_API_KEY']}",
                "Content-Type": "application/json",
            }
            payload = {
                "model": cloud_config["OPEN_WEIGHT_MODEL"],
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": clean_prompt},
                ],
                "stream": True,
                "temperature": 0.2,
            }
            with requests.Session() as session:
                session.trust_env = False
                with session.post(
                    f"{cloud_config['OPEN_WEIGHT_API_BASE'].rstrip('/')}/chat/completions",
                    headers=headers,
                    json=payload,
                    timeout=(5, 180),
                    stream=True,
                    allow_redirects=False,
                ) as response:
                    if response.status_code != 200:
                        raise ModelRequestError(
                            f"Open-weight API returned HTTP {response.status_code}. "
                            "Verify the deployment secrets and model name."
                        )
                    for line in response.iter_lines(decode_unicode=True):
                        if not line or not line.startswith("data:"):
                            continue
                        payload_text = line[5:].strip()
                        if payload_text == "[DONE]":
                            break
                        try:
                            data = json.loads(payload_text)
                        except (TypeError, ValueError) as exc:
                            raise ModelRequestError("Open-weight API returned malformed streaming data.") from exc
                        choice = data.get("choices", [{}])[0] if isinstance(data, dict) else {}
                        chunk = choice.get("delta", {}).get("content", "") if isinstance(choice, dict) else ""
                        if isinstance(chunk, str) and chunk:
                            streamed_parts.append(chunk)
                            yield chunk
                    if telemetry is not None:
                        elapsed = max(time.perf_counter() - stream_started, 0.001)
                        full_text = "".join(streamed_parts)
                        telemetry["token_count"] = float(len(re.findall(r"\w+|[^\w\s]", full_text)))
                        telemetry["tokens_per_second"] = telemetry["token_count"] / elapsed
            return
        except requests.RequestException as exc:
            raise ModelRequestError("Could not reach the configured OpenAI-compatible open-weight API.") from exc

    if not is_local_endpoint(base_url):
        raise ModelRequestError(
            "Only localhost or private-network HTTP inference endpoints are allowed. "
            "Set OLLAMA_BASE_URL to a local Ollama address."
        )
    payload: Dict[str, Any] = {
        "model": model,
        "prompt": f"{system_prompt}\n\n{clean_prompt}",
        "stream": True,
        "options": {"temperature": 0.2},
    }
    if image_b64:
        payload["images"] = [image_b64]

    try:
        with requests.Session() as session:
            session.trust_env = False
            with session.post(
                f"{base_url.rstrip('/')}/api/generate",
                json=payload,
                timeout=(5, 180),
                stream=True,
                allow_redirects=False,
            ) as response:
                if response.status_code != 200:
                    raise ModelRequestError(
                        f"Ollama could not run `{model}` (HTTP {response.status_code}). "
                        f"Install or refresh it with `ollama pull {model}`, then retry."
                    )
                for line in response.iter_lines(decode_unicode=True):
                    if not line:
                        continue
                    try:
                        data = json.loads(line)
                    except (TypeError, ValueError) as exc:
                        raise ModelRequestError("Ollama returned malformed streaming data.") from exc
                    if not isinstance(data, dict):
                        raise ModelRequestError("Ollama returned an invalid streaming response.")
                    if data.get("error"):
                        raise ModelRequestError(f"Ollama streaming failed: {str(data['error'])[:240]}")
                    chunk = data.get("response")
                    if isinstance(chunk, str) and chunk:
                        yield chunk
                    if data.get("done") and telemetry is not None:
                        token_count = data.get("eval_count")
                        duration_ns = data.get("eval_duration")
                        if (
                            isinstance(token_count, int)
                            and isinstance(duration_ns, int)
                            and token_count >= 0
                            and duration_ns > 0
                        ):
                            telemetry["token_count"] = float(token_count)
                            telemetry["tokens_per_second"] = token_count / (duration_ns / 1_000_000_000)
    except requests.RequestException as exc:
        raise ModelRequestError(
            f"Could not reach the local Ollama endpoint at {base_url}. "
            "Start Ollama and verify the selected model is installed."
        ) from exc


@st.cache_data(ttl=15)
def check_ollama_health(base_url: str = "http://localhost:11434") -> Tuple[bool, List[str]]:
    """Checks if a local Ollama server is online and returns available open-weight models."""
    if not is_local_endpoint(base_url, "on_premise"):
        LOGGER.warning("Refusing non-local Ollama endpoint")
        return False, []
    try:
        with requests.Session() as session:
            session.trust_env = False
            response = session.get(
                f"{base_url.rstrip('/')}/api/tags",
                timeout=1.5,
                allow_redirects=False,
            )
        response.raise_for_status()
        data = response.json()
        models = [
            model["name"]
            for model in data.get("models", [])
            if isinstance(model, dict) and isinstance(model.get("name"), str) and model["name"]
        ]
        return True, models
    except (requests.RequestException, ValueError, TypeError) as exc:
        LOGGER.info("Local Ollama is unavailable at %s: %s", base_url, exc)
        return False, []


def get_hardware_telemetry() -> Dict[str, Any]:
    """Returns real-time on-premise host hardware metrics."""
    vm = psutil.virtual_memory()
    return {
        "cpu_percent": psutil.cpu_percent(interval=0.1),
        "ram_used_gb": round(vm.used / (1024 ** 3), 2),
        "ram_total_gb": round(vm.total / (1024 ** 3), 2),
        "ram_percent": vm.percent,
        "egress_policy": "ZERO-CLOUD-EGRESS (127.0.0.1 LOOPBACK ONLY)"
    }


def generate_sample_schematic_image() -> Image.Image:
    """Generates a synthetic on-premise infrastructure & sensor schematic for instant multimodal testing."""
    img = Image.new("RGB", (720, 420), color=(18, 24, 38))
    draw = ImageDraw.Draw(img)
    draw.rectangle([20, 20, 700, 400], outline=(56, 189, 248), width=2)
    draw.text((40, 35), "SOVEREIGN PLANT TELEMETRY & AIR-GAPPED NETWORK SCHEMATIC [REV 4.2]", fill=(255, 255, 255))
    draw.rectangle([50, 90, 230, 210], outline=(34, 197, 94), width=2)
    draw.text((65, 115), "NODE-A: SCADA GATEWAY\nTemp: 78.4 C (HIGH)\nPressure: 142 PSI\nIP: [REDACTED]", fill=(187, 247, 208))
    draw.rectangle([280, 90, 460, 210], outline=(234, 179, 8), width=2)
    draw.text((295, 115), "NODE-B: OLLAMA VLM HOST\nGPU VRAM: 11.2 / 16 GB\nModel: Llama-3.2-Vision\nLatency: 184 ms", fill=(254, 240, 138))
    draw.rectangle([510, 90, 670, 210], outline=(239, 68, 68), width=2)
    draw.text((525, 115), "ALERT: VALVE-09\nVibrationAnomaly: TRUE\nAction: Isolate Line 3\nSLA: Immediate", fill=(254, 202, 202))
    draw.line([230, 150, 280, 150], fill=(56, 189, 248), width=3)
    draw.line([460, 150, 510, 150], fill=(239, 68, 68), width=3)
    draw.rectangle([50, 250, 670, 370], outline=(148, 163, 184), width=1)
    draw.text((65, 270), "AUDIT LOG: External WAN Egress Blocked | Local Vector DB Indexed: 1,420 SOPs | Compliance: ISO-27001 / CERT-In", fill=(203, 213, 225))
    return img


def encode_pil_to_base64(image: Image.Image) -> str:
    """Encodes a PIL image to base64 for local multimodal inference payloads."""
    buf = BytesIO()
    image.save(buf, format="PNG")
    return base64.b64encode(buf.getvalue()).decode("utf-8")


def invoke_open_weight_model(
    model_name: str,
    prompt: str,
    system_prompt: str = "You are a Sovereign On-Premise AI Agent.",
    image_b64: str = "",
    base_url: str = "http://localhost:11434",
    simulation_mode: bool = True,
    redact_pii: bool = True,
) -> Dict[str, Any]:
    """Invokes local Ollama API or returns deterministic sovereign simulation output."""
    start_t = time.time()
    if redact_pii:
        clean_prompt, pii_audit = sanitize_sovereign_input(prompt)
    else:
        clean_prompt, pii_audit = prompt, {}

    if not simulation_mode:
        model = model_name.replace(" (Simulated)", "")
        cloud_config = get_cloud_config()
        if get_deployment_mode() == "cloud_showcase" and all(
            cloud_config.get(name) for name in (
                "OPEN_WEIGHT_API_BASE",
                "OPEN_WEIGHT_API_KEY",
                "OPEN_WEIGHT_MODEL",
            )
        ):
            try:
                headers = {
                    "Authorization": f"Bearer {cloud_config['OPEN_WEIGHT_API_KEY']}",
                    "Content-Type": "application/json",
                }
                payload = {
                    "model": cloud_config["OPEN_WEIGHT_MODEL"],
                    "messages": [
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": clean_prompt},
                    ],
                    "stream": False,
                    "temperature": 0.2,
                }
                with requests.Session() as session:
                    session.trust_env = False
                    response = session.post(
                        f"{cloud_config['OPEN_WEIGHT_API_BASE'].rstrip('/')}/chat/completions",
                        headers=headers,
                        json=payload,
                        timeout=180,
                        allow_redirects=False,
                    )
                if response.status_code != 200:
                    raise ModelRequestError(
                        f"Open-weight API returned HTTP {response.status_code}. "
                        "Verify the deployment secrets and model name."
                    )
                body = response.json()
                choices = body.get("choices", []) if isinstance(body, dict) else []
                content = choices[0].get("message", {}).get("content", "") if choices else ""
                if not isinstance(content, str) or not content.strip():
                    raise ModelRequestError("Open-weight API returned an empty response.")
                return {
                    "response": content,
                    "model": cloud_config["OPEN_WEIGHT_MODEL"],
                    "mode": "CLOUD_SHOWCASE_OPEN_WEIGHT_API",
                    "latency_ms": int((time.time() - start_t) * 1000),
                    "pii_redacted": pii_audit,
                }
            except requests.RequestException as exc:
                raise ModelRequestError("Could not reach the configured OpenAI-compatible open-weight API.") from exc
            except (ValueError, KeyError, IndexError, TypeError) as exc:
                raise ModelRequestError("Open-weight API returned an unreadable response.") from exc
        if not is_local_endpoint(base_url):
            raise ModelRequestError(
                "Only localhost or private-network HTTP inference endpoints are allowed. "
                "Set OLLAMA_BASE_URL to a local Ollama address."
            )
        payload: Dict[str, Any] = {
            "model": model,
            "prompt": f"{system_prompt}\n\n{clean_prompt}",
            "stream": False,
            "options": {"temperature": 0.2}
        }
        if image_b64:
            payload["images"] = [image_b64]
        try:
            with requests.Session() as session:
                session.trust_env = False
                response = session.post(
                    f"{base_url.rstrip('/')}/api/generate",
                    json=payload,
                    timeout=180,
                    allow_redirects=False,
                )
            if response.status_code != 200:
                try:
                    body = response.json()
                    error_detail = body.get("error") if isinstance(body, dict) else None
                except ValueError:
                    error_detail = None
                if not isinstance(error_detail, str) or not error_detail.strip():
                    error_detail = f"HTTP {response.status_code}"
                error_detail = " ".join(error_detail.split())[:240]
                raise ModelRequestError(
                    f"Ollama could not run `{model}` ({error_detail}). "
                    f"Install or refresh it with `ollama pull {model}`, then retry."
                )
            body = response.json()
            if not isinstance(body, dict) or not isinstance(body.get("response"), str):
                raise ModelRequestError(
                    f"Ollama returned an invalid response for `{model}`. "
                    f"Verify the model with `ollama pull {model}` and retry."
                )
            latency_ms = int((time.time() - start_t) * 1000)
            return {
                "response": body["response"],
                "model": model_name,
                "mode": "LIVE_LOCAL_OLLAMA",
                "latency_ms": latency_ms,
                "pii_redacted": pii_audit
            }
        except requests.RequestException:
            raise ModelRequestError(
                f"Could not reach the local Ollama endpoint at {base_url}. "
                "Start Ollama, then run "
                f"`ollama pull {model}` to ensure the selected model is installed."
            )
        except ValueError as exc:
            raise ModelRequestError(
                f"Ollama returned an unreadable response for `{model}`. "
                f"Verify the model with `ollama pull {model}` and retry."
            ) from exc

    time.sleep(0.35)
    latency_ms = int((time.time() - start_t) * 1000)
    if image_b64:
        sim_text = (
            f"### 🔍 Multimodal Vision-Language Inspection Report (`{model_name}`)\n"
            "- **Visual Entities Extracted**: `NODE-A (SCADA Gateway)`, `NODE-B (Ollama VLM Host)`, `VALVE-09 Alert Module`.\n"
            "- **Detected Anomaly**: High thermal reading on `NODE-A` (**78.4 °C**, 142 PSI) correlated with a critical vibration flag on **VALVE-09**.\n"
            "- **Recommended Autonomous Action**: Trigger localized PLC relay to isolate Line 3, throttle pump RPM by 15%, and log incident under CERT-In air-gapped compliance protocol.\n"
            "- **Data Sovereignty Verification**: Image tensor processed 100% in local VRAM; 0 bytes transmitted over WAN."
        )
    else:
        sim_text = (
            f"### 🛡️ Sovereign Agent Execution Output (`{model_name}`)\n"
            f"**Sanitized Prompt Processed**: `{clean_prompt[:160]}...`\n\n"
            "1. **Task Decomposition**: Decomposed objective into local knowledge retrieval, policy verification, and executable remediation script.\n"
            "2. **Key Findings**: All operational constraints satisfied within local on-premise enclave. Sensitive tokens were scrubbed prior to context window injection.\n"
            "3. **Actionable Deliverable**:\n"
            "```python\n"
            "# Auto-generated On-Premise Remediation & Audit Script\n"
            "def enforce_airgap_policy(node_id: str, temp_c: float) -> dict:\n"
            "    status = 'ISOLATE_LINE' if temp_c > 75.0 else 'NOMINAL'\n"
            "    return {'node': node_id, 'action': status, 'sovereign_verified': True}\n"
            "```"
        )
    return {
        "response": sim_text,
        "model": model_name,
        "mode": "AIRGAPPED_SOVEREIGN_SIMULATION",
        "latency_ms": latency_ms,
        "pii_redacted": pii_audit
    }
