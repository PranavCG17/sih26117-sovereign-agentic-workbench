# SIH26117: Sovereign On-Premise Agentic AI Workbench using Open-Weight Multimodal LLMs

## Enterprise Web Application

The primary production UI is a React + Vite + Tailwind frontend served from the
same FastAPI origin as the REST/SSE API. Build `frontend/`, then run:

```bash
python -m uvicorn api_server:app --host 127.0.0.1 --port 8000
```

Deployment instructions are in [DEPLOY.md](DEPLOY.md). The Streamlit UI remains
available for local workflows.

[![CI](.github/workflows/ci.yml/badge.svg)](.github/workflows/ci.yml)
![Python](https://img.shields.io/badge/Python-3.11+-76B900?style=flat)
![Streamlit](https://img.shields.io/badge/Streamlit-1.68.0-76B900?style=flat)
![Docker](https://img.shields.io/badge/Docker-Hardened-76B900?style=flat)
![SQLite](https://img.shields.io/badge/SQLite-Persistent-76B900?style=flat)

## 1. Problem Statement Alignment

This project addresses the SIH26117 challenge: building an air-gapped, zero-cloud-egress agentic AI workbench that runs entirely on-premise using open-weight multimodal and reasoning models. The solution emphasizes:

- Local-only inference using Ollama or vLLM endpoints
- Multi-agent orchestration for enterprise task execution
- Multimodal reasoning over industrial schematics and documents
- Local sovereign RAG over internal SOP and policy corpora
- Deterministic PII and secret redaction before inference
- Hardware and network sovereignty telemetry for auditability

## 2. System Overview

The platform is designed for sovereign deployment in defense, utility, industrial, and regulated enterprise environments where cloud egress is either forbidden or operationally unsafe. It supports both real local model execution and a fully simulated air-gapped workflow for zero-setup demonstration and CI verification.

## 3. Core Features

- Local model discovery and inference through Ollama's HTTP API
- Multimodal image + document analysis pipeline
- Multi-agent workflow orchestration with trace export
- Persistent, owner-scoped chat and knowledge vault backed by local SQLite
- Salted PBKDF2-HMAC-SHA256 login, 15-minute brute-force lockout, strong password policy, and Admin/Auditor/Analyst RBAC
- SHA-256 chained audit ledger with an integrity-verification workflow and configurable SQLite-backed redaction policy
- Deterministic prompt-injection and data-exfiltration risk scoring with automatic blocking of high-risk prompts
- Overlapping document chunks, lexical BM25 retrieval, highlighted excerpts, and source citations
- Streaming local Ollama responses with latency and throughput telemetry
- PII and secret scrubbing using deterministic redaction guardrails
- Six workspaces: Home, Chat, Agents, Vision, Knowledge Vault, and Security/Audit
- Safe Python syntax and read-only SQL validation; submitted code is never executed
- Dark, responsive Streamlit interface with local Ollama/simulation status

## 4. Repository Structure

```text
.
├── app.py
├── api_server.py
├── auth.py
├── agent_orchestrator.py
├── chat_workspace.py
├── core_engine.py
├── dashboard_workspace.py
├── document_utils.py
├── frontend/
│   ├── src/App.tsx
│   ├── package.json
│   └── vite.config.ts
├── docker-compose.yml
├── Dockerfile
├── DEPLOY.md
├── requirements-dev.txt
├── tests/
│   └── test_workbench.py
├── .github/workflows/ci.yml
├── .dockerignore
├── local_store.py
├── multimodal_studio.py
├── README.md
├── requirements.txt
├── security_workspace.py
├── SIH26117_MEGA_PROJECT_REPORT.md
├── sovereign_rag_sandbox.py
├── ui_theme.py
├── storage/                 # Created locally; SQLite database is ignored by Git
├── .gitignore
└── __pycache__/
```

## 5. Architecture

```mermaid
flowchart TD
    A[User / Operator] --> B[Streamlit Workbench UI]
    B --> C[Multi-Agent Orchestrator]
    B --> D[Multimodal Vision Studio]
    B --> E[Sovereign RAG Sandbox]

    C --> F[Planner Agent]
    C --> G[Local RAG & Tool Agent]
    C --> H[Code / SQL Synthesis Agent]
    C --> I[Compliance Critic]

    D --> J[Local Image / Document Input]
    J --> K[PII Redactor]
    K --> L[Local Open-Weight VLM]

    E --> M[Chunked Local SOP Corpus]
    M --> N[BM25 / TF-IDF Retrieval]
    N --> O[Air-Gapped Policy Output]

    F --> P[Local Host Telemetry]
    I --> Q[Zero-Egress Audit Log]
    P --> R[Hardware / Network Sovereignty Monitor]

    L --> S[Structured Decision Output]
    O --> S
    Q --> S
    S --> B
```

## 6. Technology Stack

- Python 3.11+
- Streamlit
- Pillow
- Pandas
- NumPy
- Requests
- psutil
- pypdf (PDF text extraction)
- Ollama local inference service
- Python's built-in `sqlite3` and `hashlib` for local storage and authentication

## 7. Local Setup (Real Open-Weight Models)

### 7.1 Install dependencies

```bash
python -m venv .venv
```

If PowerShell blocks activation, run `Set-ExecutionPolicy -ExecutionPolicy RemoteSigned -Scope CurrentUser -Force`, then activate the environment again.

Windows PowerShell:

```powershell
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

Linux/macOS:

```bash
source .venv/bin/activate
python -m pip install -r requirements.txt
```

### 7.2 Start local Ollama

```bash
ollama serve
```

Ollama desktop normally starts its local service automatically. The workbench checks `http://localhost:11434/api/tags` and lists models actually installed. The optional `OLLAMA_BASE_URL` environment variable sets the initial endpoint; the sidebar can override it for the current session. Inference is restricted to loopback HTTP endpoints to prevent network egress.

### 7.3 Pull the default open-weight models

```bash
ollama pull llama3.2-vision:11b
ollama pull deepseek-r1:8b
ollama pull qwen2.5-coder:7b
```

Install only the models needed for the workspaces you plan to use. The sidebar model pickers use installed models; if Ollama is offline, deterministic simulation is available. Streamlit usage statistics are disabled, and the per-file upload limit is 20 MB.

### 7.4 Launch and sign in

```bash
streamlit run app.py
```

Open the local URL printed by Streamlit, normally `http://localhost:8501`. On first run, `storage/workbench.db` is created and these demo accounts are seeded:

| Role | Username | Password |
|---|---|---|
| Admin | `admin@sovereign.local` | `Admin@123456` |
| Analyst | `analyst@sovereign.local` | `Analyst@123` |

Admins can create and remove local accounts in **Security, Audit & Users**. Replace/remove demo access before exposing the app to any other users; keep Streamlit bound to a trusted local interface.

Admins have full access, Auditors can review audit logs and compliance reports, and Analysts can use the standard workspaces. New accounts must use passwords of at least 10 characters with uppercase, lowercase, numeric, and special characters. Existing SQLite records are retained and migrated in place when the application starts.

## 8. Zero-Setup Air-Gapped Simulation Mode

If Ollama is unavailable on first run, the app defaults to simulation mode. The sidebar toggle can also switch between deterministic simulation and live local inference.

```bash
streamlit run app.py
```

The application still exposes all six workspaces with deterministic demo responses and no inference network calls.

## 8.1 Deployment Modes

- `on_premise` is the local and Docker default. Ollama endpoints are restricted to localhost, `127.0.0.1`, `::1`, `ollama-sovereign`, and `host.docker.internal`.
- `cloud_showcase` is selected automatically on Streamlit Community Cloud or Hugging Face Spaces, or with `DEPLOYMENT_MODE=cloud_showcase`.
- When no `OPEN_WEIGHT_*` secrets are configured, cloud visitors receive the same interactive deterministic simulation.
- Optional OpenAI-compatible API secrets enable live responses: `OPEN_WEIGHT_API_BASE`, `OPEN_WEIGHT_API_KEY`, and `OPEN_WEIGHT_MODEL`.

See [DEPLOY.md](DEPLOY.md) for Streamlit Community Cloud, Hugging Face Spaces Docker, Docker Compose, and secret configuration.

## 9. Docker Compose Deployment

### 9.1 Build and run

```bash
docker compose up --build -d
```

### 9.2 Access the dashboard

The app is available at:

```text
http://localhost:8501
```

The local Ollama endpoint is exposed at:

```text
http://localhost:11434
```

### 9.3 Stop services

```bash
docker compose down
```

## 10. Operational Notes

- The platform is intentionally designed for 100% local operation.
- Conversations, sanitized indexed text, users, and audit events are stored in the local `storage/workbench.db` SQLite file.
- Sensitive tokens and common identifiers in text inputs are scrubbed before inference when the privacy shield is enabled. Image pixels are not automatically OCR-redacted; inspect images and redact visible identifiers before sending them to a vision model.
- All simulated responses state that no network egress occurs.
- The app does not require external API keys or cloud services.
- The SQL validator only explains read-only queries against an in-memory schema; it never runs the submitted query against the workbench database.
- Telemetry supports host-level resource awareness for operational governance.

## 11. Example Mission Use Cases

- Industrial SCADA anomaly analysis
- Procurement compliance investigation
- Financial transaction triage
- Clinical case synthesis within local secure boundaries
- Internal SOP and compliance retrieval in air-gapped deployments

## 12. License and Context

This is a sovereign, on-premise reference implementation aligned with the SIH26117 challenge specification. It is intended for research, demonstration, academic evaluation, and secure internal deployment scenarios.

## 13. Verification Commands

Run the following from the project root to verify Python syntax:

```bash
python -c "import pathlib, py_compile; [py_compile.compile(str(path), doraise=True) for path in pathlib.Path('.').glob('*.py')]"
```

## 14. Quick Start Summary

```bash
python -m venv .venv
```

Activate the environment and install requirements using the platform-specific commands above, then launch:

```powershell
streamlit run app.py
```

For local model deployment:

```bash
ollama pull llama3.2-vision:11b
ollama pull deepseek-r1:8b
ollama pull qwen2.5-coder:7b
```

Sign in with `admin` / `Admin@123456` on first run, then select the installed local model from the sidebar.
