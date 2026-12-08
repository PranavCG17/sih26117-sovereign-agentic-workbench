import base64
import hashlib
import hmac
import html
import json
import os
import secrets
import time
from datetime import datetime, timedelta, timezone
from io import BytesIO
from pathlib import Path
from typing import Any, Dict, Iterator, Optional
from urllib.parse import urlparse

from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, Response, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from PIL import Image, ImageOps, UnidentifiedImageError

import auth
import core_engine
import local_store
from document_utils import DocumentProcessingError, prepare_document
from sovereign_rag_sandbox import (
    SAMPLE_SOVEREIGN_SOP_CORPUS,
    _score_chunks,
    validate_python_source,
    validate_read_only_sql,
)


ROOT = Path(__file__).resolve().parent
FRONTEND_DIST = ROOT / "frontend" / "dist"
SESSION_COOKIE = "sovereign_session"
SESSION_TTL_SECONDS = 60 * 60 * 12
SESSION_SECRET = os.getenv("SESSION_SECRET") or os.getenv("SECRET_KEY")
if SESSION_SECRET:
    SESSION_SECRET_BYTES = SESSION_SECRET.encode("utf-8")
else:
    SESSION_SECRET_BYTES = secrets.token_bytes(32)

app = FastAPI(title="Sovereign AI Workbench API", version="1.0.0")


class RegisterBody(BaseModel):
    email: str
    full_name: str
    password: str


class AdminUserBody(RegisterBody):
    role: str = "Analyst"


class ConversationBody(BaseModel):
    title: str = "New conversation"


class AgentBody(BaseModel):
    prompt: str
    model: str = "qwen2.5-coder:7b"
    simulation_mode: Optional[bool] = None


class RagBody(BaseModel):
    query: str
    model: str = "qwen2.5-coder:7b"
    simulation_mode: Optional[bool] = None


class ValidateBody(BaseModel):
    kind: str
    source: str


class GuardrailBody(BaseModel):
    policy: Dict[str, bool]


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode("ascii").rstrip("=")


def _issue_session(user: Dict[str, Any]) -> str:
    payload = {
        "sub": int(user["id"]),
        "iat": int(time.time()),
        "exp": int(time.time()) + SESSION_TTL_SECONDS,
        "nonce": secrets.token_hex(8),
    }
    encoded = _b64url(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    signature = hmac.new(SESSION_SECRET_BYTES, encoded.encode("ascii"), hashlib.sha256).digest()
    return f"{encoded}.{_b64url(signature)}"


def _decode_session(token: str) -> Optional[int]:
    try:
        encoded, supplied_signature = token.split(".", 1)
        expected = _b64url(
            hmac.new(SESSION_SECRET_BYTES, encoded.encode("ascii"), hashlib.sha256).digest()
        )
        if not hmac.compare_digest(supplied_signature, expected):
            return None
        payload_data = base64.urlsafe_b64decode(encoded + "=" * (-len(encoded) % 4))
        payload = json.loads(payload_data)
        if int(payload.get("exp", 0)) <= int(time.time()):
            return None
        return int(payload["sub"])
    except (ValueError, TypeError, KeyError, json.JSONDecodeError):
        return None


def _public_user(user: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "id": user["id"],
        "email": user["email"],
        "full_name": user.get("full_name") or user.get("display_name") or "",
        "role": user["role"],
    }


def get_current_user(request: Request) -> Dict[str, Any]:
    token = request.cookies.get(SESSION_COOKIE)
    user_id = _decode_session(token) if token else None
    user = local_store.get_user_by_id(user_id) if user_id else None
    if not user:
        raise HTTPException(status_code=401, detail="Sign in to continue.")
    return _public_user(user)


def require_roles(*roles: str):
    def dependency(user: Dict[str, Any] = Depends(get_current_user)) -> Dict[str, Any]:
        if user["role"] not in roles:
            raise HTTPException(status_code=403, detail="Your account cannot access this resource.")
        return user
    return dependency


def _set_session_cookie(response: Response, user: Dict[str, Any]) -> None:
    response.set_cookie(
        SESSION_COOKIE,
        _issue_session(user),
        max_age=SESSION_TTL_SECONDS,
        httponly=True,
        secure=os.getenv("COOKIE_SECURE", "").lower() in {"1", "true", "yes"}
        or _deployment_mode() == "cloud_showcase",
        samesite="lax",
        path="/",
    )


def _deployment_mode() -> str:
    return core_engine.get_deployment_mode()


def _cloud_live_configured() -> bool:
    config = core_engine.get_cloud_config()
    return all(
        config.get(name)
        for name in ("OPEN_WEIGHT_API_BASE", "OPEN_WEIGHT_API_KEY", "OPEN_WEIGHT_MODEL")
    )


def _model_runtime(simulation_requested: Optional[bool], ollama_online: bool) -> bool:
    live_api = _deployment_mode() == "cloud_showcase" and _cloud_live_configured()
    if simulation_requested is True:
        return True
    if _deployment_mode() == "cloud_showcase" and not live_api:
        return True
    if not ollama_online and not live_api:
        return True
    return bool(simulation_requested) if simulation_requested is not None else False


def _ollama_url() -> str:
    url = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")
    try:
        parsed = urlparse(url)
        allowed_hosts = {
            "localhost",
            "127.0.0.1",
            "::1",
            "ollama-sovereign",
            "host.docker.internal",
        }
        valid = (
            parsed.scheme == "http"
            and parsed.hostname is not None
            and parsed.hostname.lower().rstrip(".") in allowed_hosts
            and parsed.username is None
            and parsed.password is None
            and not parsed.query
            and not parsed.fragment
        )
    except ValueError:
        valid = False
    if not valid:
        raise HTTPException(status_code=503, detail="Configured Ollama URL is not allowed in on-premise mode.")
    return url


def _encode_sse(event: str, data: Dict[str, Any]) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


def _extract_image_upload(data: bytes) -> tuple[str, bytes]:
    try:
        with Image.open(BytesIO(data)) as source:
            image = ImageOps.exif_transpose(source).convert("RGB")
            output = BytesIO()
            image.save(output, format="PNG")
            return base64.b64encode(output.getvalue()).decode("ascii"), output.getvalue()
    except (UnidentifiedImageError, OSError) as exc:
        raise HTTPException(status_code=400, detail="The uploaded image could not be opened.") from exc


def _admin_scope(user: Dict[str, Any]) -> bool:
    return user["role"] == "Admin"


@app.on_event("startup")
def startup() -> None:
    local_store.initialize_storage()
    auth.initialize_auth()


@app.get("/api/v1/auth/me")
def auth_me(user: Dict[str, Any] = Depends(get_current_user)) -> Dict[str, Any]:
    return {"user": user}


@app.post("/api/v1/auth/login")
def auth_login(body: Dict[str, str], response: Response) -> Dict[str, Any]:
    email = str(body.get("email", ""))
    password = str(body.get("password", ""))
    user = auth.authenticate_user(email, password)
    if not user:
        local_store.log_event(
            "login_failed",
            username=local_store.normalize_email(email) or "unknown",
            role="Unauthenticated",
            email=local_store.normalize_email(email),
        )
        raise HTTPException(status_code=401, detail="Sign-in failed. Check your email and password.")
    local_store.log_event("login_success", actor=user)
    _set_session_cookie(response, user)
    return {"user": user}


@app.post("/api/v1/auth/register", status_code=201)
def auth_register(body: RegisterBody, response: Response) -> Dict[str, Any]:
    try:
        user = auth.create_local_user(
            str(body.email),
            body.full_name,
            body.password,
            role="Analyst",
        )
        authenticated = auth.authenticate_user(str(body.email), body.password)
        if authenticated is None:
            raise RuntimeError("The new account was created but could not be signed in.")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    local_store.log_event("account_registered", actor=authenticated)
    local_store.log_event("login_success", actor=authenticated)
    _set_session_cookie(response, authenticated)
    return {"user": authenticated}


@app.post("/api/v1/auth/logout")
def auth_logout(response: Response, user: Dict[str, Any] = Depends(get_current_user)) -> Dict[str, bool]:
    local_store.log_event("logout", actor=user)
    response.delete_cookie(SESSION_COOKIE, path="/", httponly=True, samesite="lax")
    return {"ok": True}


@app.get("/api/v1/system/status")
def system_status() -> Dict[str, Any]:
    base_url = _ollama_url()
    online, models = core_engine.check_ollama_health(base_url)
    mode = _deployment_mode()
    live_cloud = mode == "cloud_showcase" and _cloud_live_configured()
    telemetry = core_engine.get_hardware_telemetry()
    return {
        "deployment_mode": mode,
        "ollama_online": online,
        "cloud_api_configured": live_cloud,
        "simulation_mode": _model_runtime(None, online),
        "models": models,
        "model": core_engine.get_cloud_config().get("OPEN_WEIGHT_MODEL") if live_cloud else None,
        "hardware": telemetry,
        "zero_egress": mode == "on_premise",
        "security_score": 100,
    }


@app.get("/api/v1/conversations")
def conversations_list(user: Dict[str, Any] = Depends(get_current_user)) -> Dict[str, Any]:
    conversations = local_store.list_conversations(user["id"])
    return {
        "conversations": [
            {**item, "messages": local_store.get_messages(item["id"], user["id"])}
            for item in conversations
        ]
    }


@app.post("/api/v1/conversations", status_code=201)
def conversations_create(
    body: ConversationBody,
    user: Dict[str, Any] = Depends(get_current_user),
) -> Dict[str, str]:
    conversation_id = local_store.create_conversation(user["id"], body.title)
    local_store.log_event("chat_created", actor=user)
    return {"id": conversation_id, "title": body.title}


@app.delete("/api/v1/conversations/{conversation_id}")
def conversations_delete(
    conversation_id: str,
    user: Dict[str, Any] = Depends(get_current_user),
) -> Dict[str, bool]:
    if not local_store.delete_conversation(conversation_id, user["id"]):
        raise HTTPException(status_code=404, detail="Conversation not found.")
    local_store.log_event("chat_deleted", actor=user, details={"conversation_id": conversation_id})
    return {"ok": True}


@app.post("/api/v1/chat/stream")
def chat_stream(
    prompt: str = Form(...),
    conversation_id: Optional[str] = Form(None),
    model: Optional[str] = Form(None),
    simulation_mode: Optional[bool] = Form(None),
    attachment: Optional[UploadFile] = File(None),
    user: Dict[str, Any] = Depends(get_current_user),
) -> StreamingResponse:
    user_record = local_store.get_user_by_id(user["id"])
    if user_record is None:
        raise HTTPException(status_code=401, detail="Sign in to continue.")
    if conversation_id and not local_store.conversation_exists(conversation_id, user["id"]):
        raise HTTPException(status_code=404, detail="Conversation not found.")
    active_id = conversation_id or local_store.create_conversation(user["id"])
    full_prompt = prompt.strip()
    image_b64 = ""
    attachment_kind = ""
    if attachment:
        data = attachment.file.read(20 * 1024 * 1024 + 1)
        if len(data) > 20 * 1024 * 1024:
            raise HTTPException(status_code=413, detail="Attachments must be 20 MB or smaller.")
        suffix = Path(attachment.filename or "").suffix.lower()
        if suffix in {".png", ".jpg", ".jpeg", ".webp"}:
            image_b64, _ = _extract_image_upload(data)
            attachment_kind = "image"
        else:
            try:
                extracted = core_engine.sanitize_sovereign_input(
                    __import__("document_utils").extract_document_text(attachment.filename or "upload.txt", data)
                )[0]
            except DocumentProcessingError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc
            full_prompt += f"\n\nAttachment content:\n{extracted[:30000]}"
            attachment_kind = "document"

    verdict = core_engine.evaluate_prompt_security(full_prompt)
    clean_prompt, pii_counts = core_engine.sanitize_sovereign_input(full_prompt)
    if verdict["blocked"]:
        local_store.log_event(
            "security_threat_blocked",
            actor=user,
            details={"source": "chat_api", "score": verdict["score"], "risk": verdict["risk"], "indicators": verdict["indicators"]},
        )
        raise HTTPException(status_code=422, detail={"message": "High-risk prompt blocked.", "security": verdict})
    local_store.save_message(
        active_id,
        "user",
        clean_prompt + (f"\n\n_Attachment: {Path(attachment.filename or '').name}_" if attachment else ""),
        title=clean_prompt.splitlines()[0][:80] or "New conversation",
    )
    if pii_counts:
        local_store.log_event("pii_redaction", actor=user, details={"source": "chat_api", "counts": pii_counts})
    local_store.log_event(
        "chat_query",
        actor=user,
        details={"conversation_id": active_id, "model": model or "default", "attachment_type": attachment_kind or "none", "redaction_count": sum(pii_counts.values())},
    )
    ollama_url = _ollama_url()
    ollama_online, _ = core_engine.check_ollama_health(ollama_url)
    simulation = _model_runtime(simulation_mode, ollama_online)
    selected_model = model or os.getenv("OPEN_WEIGHT_MODEL") or "qwen2.5-coder:7b"
    previous_messages = local_store.get_messages(active_id, user["id"])
    context = "\n\n".join(f"{message['role'].upper()}: {message['content']}" for message in previous_messages[-8:])
    telemetry: Dict[str, float] = {}

    def events() -> Iterator[str]:
        yield _encode_sse("meta", {
            "conversation_id": active_id,
            "security": verdict,
            "pii_redactions": pii_counts,
            "exif_stripped": attachment_kind == "image",
            "attachment_kind": attachment_kind or None,
        })
        chunks = []
        try:
            for token in core_engine.stream_open_weight_model(
                model_name=selected_model,
                prompt=context,
                system_prompt="You are the Sovereign AI Workbench assistant. Respect local policy and cite supplied sources.",
                image_b64=image_b64,
                base_url=ollama_url,
                simulation_mode=simulation,
                redact_pii=False,
                telemetry=telemetry,
            ):
                chunks.append(token)
                yield _encode_sse("token", {"text": token})
            answer = "".join(chunks)
            local_store.save_message(active_id, "assistant", answer)
            yield _encode_sse("done", {
                "conversation_id": active_id,
                "latency_seconds": telemetry.get("elapsed_seconds"),
                "token_count": telemetry.get("token_count"),
                "tokens_per_second": telemetry.get("tokens_per_second"),
                "model": selected_model,
                "mode": "simulation" if simulation else "live",
            })
        except core_engine.ModelRequestError as exc:
            local_store.log_event("chat_request_failed", actor=user, details={"model": selected_model, "reason": str(exc)})
            yield _encode_sse("error", {"message": str(exc)})

    return StreamingResponse(
        events(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no", "Connection": "keep-alive"},
    )


def _report_html(title: str, stages: list[Dict[str, Any]], redactions: Dict[str, int]) -> str:
    rows = "".join(
        f"<tr><td>{html.escape(item['name'])}</td><td>{item['latency_ms']} ms</td><td>{html.escape(item['output'])}</td></tr>"
        for item in stages
    )
    return (
        "<!doctype html><html><head><meta charset='utf-8'><title>Compliance Report</title>"
        "<style>body{font:15px Arial;background:#07090d;color:#e8edf2;padding:40px}"
        "h1{color:#76b900}table{width:100%;border-collapse:collapse}td,th{padding:12px;border:1px solid #29313a;text-align:left}"
        "@media print{body{background:white;color:#111}}</style></head><body>"
        f"<h1>{html.escape(title)}</h1><p>Generated locally · {datetime.now(timezone.utc).isoformat()}</p>"
        "<h2>Pipeline stages</h2><table><thead><tr><th>Stage</th><th>Latency</th><th>Outcome</th></tr></thead>"
        f"<tbody>{rows}</tbody></table><h2>PII redactions</h2><pre>{html.escape(json.dumps(redactions, indent=2))}</pre>"
        "</body></html>"
    )


@app.post("/api/v1/agents/run")
def agents_run(body: AgentBody, user: Dict[str, Any] = Depends(get_current_user)) -> Dict[str, Any]:
    verdict = core_engine.evaluate_prompt_security(body.prompt)
    if verdict["blocked"]:
        local_store.log_event("security_threat_blocked", actor=user, details={"source": "agents_api", "score": verdict["score"], "indicators": verdict["indicators"]})
        raise HTTPException(status_code=422, detail={"message": "High-risk prompt blocked.", "security": verdict})
    clean_prompt, redactions = core_engine.sanitize_sovereign_input(body.prompt)
    chunks = local_store.list_document_chunks(user["id"], is_admin=_admin_scope(user))
    ranked = _score_chunks(clean_prompt, chunks)[:3]
    context = "\n".join(f"[S{index}] {item['content'][:900]}" for index, (_, item) in enumerate(ranked, 1))
    stages = []
    ollama_url = _ollama_url()
    online, _ = core_engine.check_ollama_health(ollama_url)
    simulation = _model_runtime(body.simulation_mode, online)
    stage_prompts = (
        ("Planner", f"Create a concise plan for: {clean_prompt}"),
        ("Knowledge RAG", f"Use only this local evidence:\n{context}\n\nTask: {clean_prompt}"),
        ("Code Synthesis", f"Produce a safe, concise synthesis. Never execute code.\n{clean_prompt}"),
        ("Compliance Critic", f"Review this work for safety, privacy and policy gaps:\n{clean_prompt}"),
    )
    for name, stage_prompt in stage_prompts:
        start = time.perf_counter()
        result = core_engine.invoke_open_weight_model(
            model_name=body.model,
            prompt=stage_prompt,
            base_url=ollama_url,
            simulation_mode=simulation,
        )
        stages.append({
            "name": name,
            "latency_ms": result["latency_ms"] or int((time.perf_counter() - start) * 1000),
            "output": result["response"],
        })
    local_store.log_event("agent_mission", actor=user, details={"risk": verdict["risk"], "redactions": redactions})
    markdown = "# Executive Compliance Report\n\n" + "\n\n".join(
        f"## {stage['name']} · {stage['latency_ms']} ms\n\n{stage['output']}" for stage in stages
    )
    return {
        "stages": stages,
        "security": verdict,
        "pii_redactions": redactions,
        "sources": [{"citation": f"[S{i}]", "filename": item.get("filename"), "content": item["content"]} for i, (_, item) in enumerate(ranked, 1)],
        "reports": {
            "json": json.dumps({"stages": stages, "security": verdict, "pii_redactions": redactions}, indent=2),
            "markdown": markdown,
            "html": _report_html("Sovereign Executive Compliance Report", stages, redactions),
        },
    }


@app.get("/api/v1/vision/sample")
def vision_sample(user: Dict[str, Any] = Depends(get_current_user)) -> Response:
    image = core_engine.generate_sample_schematic_image()
    output = BytesIO()
    image.save(output, format="PNG")
    return Response(content=output.getvalue(), media_type="image/png")


@app.post("/api/v1/vision/analyze")
def vision_analyze(
    prompt: str = Form("Inspect this industrial image for anomalies."),
    model: Optional[str] = Form(None),
    simulation_mode: Optional[bool] = Form(None),
    image: UploadFile = File(...),
    user: Dict[str, Any] = Depends(get_current_user),
) -> Dict[str, Any]:
    data = image.file.read(20 * 1024 * 1024 + 1)
    if len(data) > 20 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="Images must be 20 MB or smaller.")
    encoded, stripped = _extract_image_upload(data)
    verdict = core_engine.evaluate_prompt_security(prompt)
    if verdict["blocked"]:
        local_store.log_event("security_threat_blocked", actor=user, details={"source": "vision_api", "score": verdict["score"], "indicators": verdict["indicators"]})
        raise HTTPException(status_code=422, detail={"message": "High-risk prompt blocked.", "security": verdict})
    clean_prompt, redactions = core_engine.sanitize_sovereign_input(prompt)
    base_url = _ollama_url()
    online, _ = core_engine.check_ollama_health(base_url)
    result = core_engine.invoke_open_weight_model(
        model_name=model or "llama3.2-vision:11b",
        prompt=clean_prompt,
        image_b64=encoded,
        base_url=base_url,
        simulation_mode=_model_runtime(simulation_mode, online),
    )
    local_store.log_event("vision_analysis", actor=user, details={"model": result["model"], "exif_stripped": True})
    return {
        "report": result["response"],
        "model": result["model"],
        "mode": result["mode"],
        "security": verdict,
        "pii_redactions": redactions,
        "exif_stripped": True,
        "preview": base64.b64encode(stripped).decode("ascii"),
    }


@app.get("/api/v1/documents")
def documents_list(user: Dict[str, Any] = Depends(get_current_user)) -> Dict[str, Any]:
    is_admin = _admin_scope(user)
    documents = local_store.list_documents(user["id"], is_admin=is_admin)
    chunks = local_store.list_document_chunks(user["id"], is_admin=is_admin)
    counts: Dict[str, int] = {}
    for chunk in chunks:
        counts[chunk["document_id"]] = counts.get(chunk["document_id"], 0) + 1
    return {"documents": [{**doc, "content": None, "chunk_count": counts.get(doc["id"], 0)} for doc in documents]}


@app.post("/api/v1/documents", status_code=201)
def documents_upload(
    files: list[UploadFile] = File(...),
    user: Dict[str, Any] = Depends(get_current_user),
) -> Dict[str, Any]:
    indexed = []
    for file in files:
        data = file.file.read(20 * 1024 * 1024 + 1)
        try:
            content, file_hash, size = prepare_document(file.filename or "upload.txt", data)
        except DocumentProcessingError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        content, redactions = core_engine.sanitize_sovereign_input(content)
        added = local_store.add_document(
            user["id"],
            Path(file.filename or "upload.txt").name,
            file.content_type or "text/plain",
            file_hash,
            content,
            size,
        )
        if added:
            indexed.append({"filename": file.filename, "size_bytes": size, "pii_redactions": redactions})
            local_store.log_event("file_upload", actor=user, details={"source": "frontend", "filename": Path(file.filename or "").name, "size_bytes": size})
    return {"indexed": indexed}


@app.delete("/api/v1/documents/{document_id}")
def documents_delete(
    document_id: str,
    user: Dict[str, Any] = Depends(get_current_user),
) -> Dict[str, bool]:
    if not local_store.delete_document(document_id, user["id"], is_admin=_admin_scope(user)):
        raise HTTPException(status_code=404, detail="Document not found.")
    local_store.log_event("document_deleted", actor=user, details={"document_id": document_id})
    return {"ok": True}


@app.post("/api/v1/rag/query")
def rag_query(body: RagBody, user: Dict[str, Any] = Depends(get_current_user)) -> Dict[str, Any]:
    verdict = core_engine.evaluate_prompt_security(body.query)
    if verdict["blocked"]:
        local_store.log_event("security_threat_blocked", actor=user, details={"source": "rag_api", "score": verdict["score"], "indicators": verdict["indicators"]})
        raise HTTPException(status_code=422, detail={"message": "High-risk query blocked.", "security": verdict})
    clean_query, redactions = core_engine.sanitize_sovereign_input(body.query)
    chunks = local_store.list_document_chunks(user["id"], is_admin=_admin_scope(user))
    ranked = _score_chunks(clean_query, chunks)[:5]
    sources = [
        {"citation": f"[S{index}]", "filename": item.get("filename"), "content": item["content"], "score": round(score, 4)}
        for index, (score, item) in enumerate(ranked, 1)
    ]
    evidence = "\n\n".join(f"{source['citation']} ({source['filename']}): {source['content']}" for source in sources)
    base_url = _ollama_url()
    online, _ = core_engine.check_ollama_health(base_url)
    result = core_engine.invoke_open_weight_model(
        model_name=body.model,
        prompt=f"Answer from local evidence and cite [S#]. If no evidence matches, say so.\n\nQuestion: {clean_query}\n\nEvidence:\n{evidence}",
        base_url=base_url,
        simulation_mode=_model_runtime(body.simulation_mode, online),
    )
    local_store.log_event("rag_query", actor=user, details={"source_count": len(sources), "risk": verdict["risk"]})
    return {"answer": result["response"], "sources": sources, "security": verdict, "pii_redactions": redactions}


@app.post("/api/v1/rag/sample-corpus")
def rag_sample_corpus(user: Dict[str, Any] = Depends(get_current_user)) -> Dict[str, Any]:
    added = []
    for filename, content in SAMPLE_SOVEREIGN_SOP_CORPUS:
        clean, redactions = core_engine.sanitize_sovereign_input(content)
        digest = hashlib.sha256(content.encode("utf-8")).hexdigest()
        if local_store.add_document(user["id"], filename, "text/markdown", digest, clean, len(content.encode("utf-8"))):
            added.append(filename)
            local_store.log_event("file_upload", actor=user, details={"source": "sample_sop_corpus", "filename": filename, "redactions": redactions})
    return {"added": added}


@app.post("/api/v1/sandbox/validate")
def sandbox_validate(body: ValidateBody, user: Dict[str, Any] = Depends(get_current_user)) -> Dict[str, Any]:
    if body.kind == "python":
        valid, message = validate_python_source(body.source)
    elif body.kind == "sql":
        valid, message = validate_read_only_sql(body.source)
    else:
        raise HTTPException(status_code=400, detail="kind must be python or sql.")
    return {"valid": valid, "message": message}


@app.get("/api/v1/admin/audit")
def admin_audit(
    limit: int = 500,
    user: Dict[str, Any] = Depends(require_roles("Admin", "Auditor")),
) -> Dict[str, Any]:
    events = local_store.list_audit_events(limit=max(1, min(limit, 5000)))
    return {"events": events}


@app.post("/api/v1/admin/audit/verify")
def admin_audit_verify(
    user: Dict[str, Any] = Depends(require_roles("Admin", "Auditor")),
) -> Dict[str, Any]:
    result = local_store.verify_audit_ledger()
    local_store.log_event("audit_ledger_verified", actor=user, details=result)
    return result


@app.get("/api/v1/admin/users")
def admin_users(user: Dict[str, Any] = Depends(require_roles("Admin"))) -> Dict[str, Any]:
    return {"users": local_store.list_users()}


@app.post("/api/v1/admin/users", status_code=201)
def admin_user_create(
    body: AdminUserBody,
    user: Dict[str, Any] = Depends(require_roles("Admin")),
) -> Dict[str, Any]:
    try:
        role = body.role
        created = auth.create_local_user(body.email, body.full_name, body.password, role=role, acting_user=user)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    local_store.log_event("account_created", actor=user, details={"user_id": created["id"], "role": role})
    return {"user": _public_user(created)}


@app.delete("/api/v1/admin/users/{user_id}")
def admin_user_delete(
    user_id: int,
    user: Dict[str, Any] = Depends(require_roles("Admin")),
) -> Dict[str, bool]:
    try:
        auth.remove_local_user(user_id, user)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"ok": True}


@app.get("/api/v1/admin/guardrails")
def admin_guardrails(user: Dict[str, Any] = Depends(require_roles("Admin"))) -> Dict[str, Any]:
    return {"policy": local_store.get_guardrail_policy()}


@app.put("/api/v1/admin/guardrails")
def admin_guardrails_update(
    body: GuardrailBody,
    user: Dict[str, Any] = Depends(require_roles("Admin")),
) -> Dict[str, Any]:
    try:
        local_store.set_guardrail_policy(body.policy)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    local_store.log_event("guardrail_policy_updated", actor=user, details=body.policy)
    return {"policy": local_store.get_guardrail_policy()}


if FRONTEND_DIST.is_dir():
    assets = FRONTEND_DIST / "assets"
    if assets.is_dir():
        app.mount("/assets", StaticFiles(directory=assets), name="assets")


@app.get("/", include_in_schema=False)
@app.get("/{full_path:path}", include_in_schema=False)
def frontend_fallback(full_path: str = "") -> Response:
    if full_path.startswith("api/"):
        raise HTTPException(status_code=404, detail="API route not found.")
    index = FRONTEND_DIST / "index.html"
    if not index.is_file():
        return JSONResponse(
            status_code=503,
            content={"detail": "Frontend bundle is missing. Build frontend/ with npm run build."},
        )
    return FileResponse(index)
