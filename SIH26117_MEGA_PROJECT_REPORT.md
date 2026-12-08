# SIH26117 Mega Project Report

## Executive Abstract

Sovereign AI deployments are increasingly important in sectors with regulated data handling, national security, critical infrastructure, and strict privacy obligations. Public cloud-based model access introduces unacceptable risks when sensitive or classified information is involved. This challenge proposes a sovereign on-premise alternative: a fully local, air-gapped, open-weight multimodal and reasoning agentic workbench.

The project implements a Streamlit-based workbench that allows operators to run open-weight models locally, orchestrate multi-agent workflows, inspect multimodal schematics, interact with internal SOPs via local vector-style retrieval, and enforce deterministic PII and secret redaction. The design is engineered for operation behind a 127.0.0.1-only or private VLAN boundary with zero-cloud-export policies. This reduces attack surface while preserving the utility of AI-assisted analysis for critical tasks.

## Motivation and Problem Context

Modern AI systems often depend on public cloud inference APIs that transmit prompts and files off-premise. Such architecture creates unacceptable exposure for sensitive data including national identifiers, health information, industrial telemetry, and enterprise secrets. In defense, healthcare, banking, and industrial plant operations, local governance, compliance, and traceability are essential.

The SIH26117 project proposes a self-contained sovereign AI platform that runs all inference locally and supports the following operational goals:

1. Zero external cloud egress
2. Multi-agent planning and execution
3. Multimodal understanding of schematics, documents, and sensor imagery
4. Local knowledge retrieval from internal policy standards
5. Automated redaction of PII and secret material before inference
6. Host-level telemetry and auditability

## Four-Layer System Architecture

### Layer 1: Hardware and Container Layer

This layer comprises the host operating system, compute hardware, local storage, and containerized services. In a protected deployment, the local host is either isolated or uses only internal VLAN traffic. The system includes a Docker Compose stack with a local Ollama service and a Streamlit-based workbench.

Key responsibilities:
- Host-level CPU and RAM telemetry
- Air-gap policy enforcement
- Local model serving via Ollama or vLLM
- Containerized workbench deployment

### Layer 2: Open-Weight Model Serving Layer

The model layer uses open-weight multimodal and reasoning models served locally. Examples include:
- `llama3.2-vision:11b`
- `qwen2.5-coder:7b`
- `deepseek-r1:8b`

These models provide inference capability for multimodal visual analysis, code generation, and reasoning tasks without cloud API dependency.

### Layer 3: Multi-Agent DAG and Local RAG Layer

This layer orchestrates multiple specialized agents for planning, retrieval, execution, and critique.

Core functions:
- planner decomposition into tasks and milestones
- local knowledge retrieval over SOP and policy corpora
- deterministic automation script synthesis
- compliance auditing and risk commentary

Chunked retrieval uses approximately 600-character overlapping chunks, BM25/TF-IDF lexical ranking, exact highlighted excerpts, and [S1]/[S2] source citations.

### Layer 4: Sovereign Guardrail and UI Layer

This layer includes:
- pre-inference PII scrubber
- secret detection for keys and tokens
- network egress telemetry and redaction audit logs
- Streamlit dashboard for operator interaction

The UI provides modules for multi-agent orchestration, multimodal reasoning, and RAG sandbox testing.
The workbench exposes six workspaces: Home Dashboard, Sovereign Chat, Agent Orchestration, Vision Studio, Knowledge Vault, and Security/Audit.

## Mathematical Formulation

### 1. Deterministic PII Redaction

Let a raw prompt be represented as a string $x$. A set of redaction patterns $P = \{p_1, p_2, ..., p_n\}$ is applied to generate a sanitized string $x'$. Each pattern is deterministic and produces a structured audit map:

$$
\text{sanitize}(x) = (x', A)
$$

where $A$ is a dictionary of redacted entity counts, for example:

$$
A = \{\text{AADHAAR\_ID}: c_1, \text{PAN\_CARD}: c_2, \text{SECRET\_KEY}: c_3\}
$$

This preserves operational utility while eliminating direct leakage of identifiers and secrets.

### 2. Chunked BM25/TF-IDF RAG Retrieval

Uploaded documents are split into overlapping chunks of approximately 600 characters with 120-character overlap. For query $q$ and chunk $d$, BM25 ranks matching terms using term frequency, inverse document frequency, and chunk length normalization. Matching excerpts are highlighted and returned as `[S1]`, `[S2]`, and subsequent citations.

### 3. Authentication and Audit Integrity

User passwords use PBKDF2-HMAC-SHA256 with 310,000 iterations and per-user salted hashes. Accounts use Admin, Auditor, or Analyst RBAC and lock for 15 minutes after five consecutive failed attempts. Audit events form a SHA-256 hash chain in which each event links to the preceding event hash.

### 4. Prompt Security

A deterministic prompt firewall scores jailbreak, instruction-hijacking, credential-extraction, and external exfiltration indicators. Scores are classified LOW, MEDIUM, or HIGH; HIGH-risk prompts are blocked and recorded as `security_threat_blocked`.

## Experimental Benchmarks

The following benchmark categories are representative of the system and align with the challenge statement.

### Latency

- Simulation mode: approximately 350-500 ms per inference step using deterministic local response generation
- Real Ollama mode: depends on hardware, model size, and local GPU/CPU throughput
- Multi-agent traces remain lightweight because each step is executed locally and logs metrics per stage

### VRAM Footprint

- 11B vision model footprint is feasible on systems with modern local GPU VRAM support
- On CPU-only environments, the app gracefully falls back to air-gapped simulation mode
- This supports secure deployment across heterogeneous, resource-constrained hardware

### Zero-Egress Verification

The design explicitly enforces zero external cloud calls. A local telemetry policy states:

- 127.0.0.1 loopback only
- No WAN egress on port 443
- Local inference endpoints only
- Redacted and audited outputs before model processing

This ensures the system preserves data sovereignty in regulated or classified environments.

## 10-Question SIH Jury & Viva Defense Cheat Sheet

### Q1. What is the primary innovation in this project?
Answer: A local, air-gapped, sovereign AI workbench using open-weight multimodal and reasoning models with PII-redaction guardrails and local governance telemetry.

### Q2. Why is cloud-based LLM inference risky for regulated sectors?
Answer: It may transmit sensitive data to external systems, creating compliance, privacy, and confidentiality risks.

### Q3. What is the role of the PII scrubber?
Answer: It redacts identifiers like Aadhaar, PAN, email, IP addresses, and keys before any model context is assembled.

### Q4. What are the key agent roles in the orchestration workflow?
Answer: Planner, local RAG knowledge agent, code/synthesis agent, and compliance critic.

### Q5. Why is the system suitable for industrial or defense use cases?
Answer: It supports local image analysis, telemetry interpretation, local SOP retrieval, and zero-externally-visible processing.

### Q6. What is zero-cloud-egress in this project?
Answer: The system enforces local-only execution and indicates no external outbound traffic, specifically via loopback and internal-only operational boundaries.

### Q7. What is the purpose of the RAG sandbox?
Answer: To retrieve relevant local SOPs, compare semantic similarity, and ensure policy alignment before autonomous action.

### Q8. How does the project handle multimodal inputs?
Answer: It accepts local images and schematic documents, encodes them for local inference, and analyzes them for anomalies and actionable insights.

### Q9. Why is the system resilient when local Ollama is unavailable?
Answer: It automatically switches to deterministic sovereign simulation mode so the platform still works for demos and constrained environments.

### Q10. What is the strongest project differentiator from a standard chatbot UI?
Answer: It aligns AI to governance, local sovereignty, traceability, multimodal operations, and zero-cloud data leakage concerns.

## Conclusion

SIH26117 demonstrates how an open-weight, sovereign AI platform can be built for high-risk, data-sensitive environments without relying on external cloud infrastructure. The project integrates multimodal intelligence, local retrieval, multi-agent orchestration, and pre-inference sanitization under a unified on-premise operating model. This aligns well with the goals of modern India-centric innovation and the necessary security postures for critical public-sector digital transformation.
