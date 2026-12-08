import ast
import hashlib
import html
import math
import mimetypes
import re
import sqlite3
from collections import Counter
from typing import Dict, List, Tuple

import pandas as pd
import streamlit as st

from core_engine import (
    ModelRequestError,
    evaluate_prompt_security,
    invoke_open_weight_model,
    sanitize_sovereign_input,
)
from document_utils import DocumentProcessingError, prepare_document
from local_store import (
    add_document,
    count_documents,
    delete_document,
    list_document_chunks,
    list_documents,
    log_event,
)
from ui_theme import render_section_header


VAULT_FILE_TYPES = ["pdf", "txt", "md", "csv"]


def compute_cosine_similarity(query: str, text: str) -> float:
    tokenize = lambda value: re.findall(r"\w+", value.lower())
    query_counts = Counter(tokenize(query))
    text_counts = Counter(tokenize(text))
    common = set(query_counts) & set(text_counts)
    numerator = sum(query_counts[token] * text_counts[token] for token in common)
    query_norm = sum(value * value for value in query_counts.values())
    text_norm = sum(value * value for value in text_counts.values())
    denominator = math.sqrt(query_norm) * math.sqrt(text_norm)
    return round(numerator / denominator, 4) if denominator else 0.0


def _score_chunks(query: str, chunks: List[Dict]) -> List[Tuple[float, Dict]]:
    terms = re.findall(r"\w+", query.lower())
    if not terms or not chunks:
        return []
    tokenized = [re.findall(r"\w+", chunk["content"].lower()) for chunk in chunks]
    document_frequency = Counter(
        term for document_terms in tokenized for term in set(document_terms)
    )
    average_length = sum(map(len, tokenized)) / len(tokenized) or 1.0
    query_terms = Counter(terms)
    ranked = []
    for chunk, document_terms in zip(chunks, tokenized):
        counts = Counter(document_terms)
        score = 0.0
        for term, query_frequency in query_terms.items():
            frequency = counts[term]
            if not frequency:
                continue
            doc_frequency = document_frequency[term]
            inverse_frequency = math.log(
                1 + (len(chunks) - doc_frequency + 0.5) / (doc_frequency + 0.5)
            )
            normalized_frequency = (
                frequency * 2.5
                / (frequency + 1.5 * (0.25 + 0.75 * len(document_terms) / average_length))
            )
            score += inverse_frequency * normalized_frequency * (1 + math.log(query_frequency))
        if score > 0:
            ranked.append((score, chunk))
    return sorted(ranked, key=lambda item: item[0], reverse=True)


def _highlighted_excerpt(content: str, query: str, limit: int = 550) -> str:
    terms = list(dict.fromkeys(re.findall(r"\w+", query)))
    if not terms:
        return html.escape(content[:limit])
    pattern = re.compile("|".join(re.escape(term) for term in sorted(terms, key=len, reverse=True)), re.I)
    first_match = pattern.search(content)
    start = max(0, first_match.start() - 150) if first_match else 0
    excerpt = content[start:start + limit]
    highlighted = pattern.sub(
        lambda match: f"<mark>{html.escape(match.group(0))}</mark>",
        html.escape(excerpt),
    )
    return ("… " if start else "") + highlighted + (" …" if start + limit < len(content) else "")


SAMPLE_SOVEREIGN_SOP_CORPUS = (
    (
        "SOP-01 Incident Response.md",
        "Sovereign Operations SOP 01: Incident response. On detecting a critical anomaly, "
        "the operator records timestamp, asset identifier, evidence source, and severity in the "
        "local incident register. Isolate affected equipment only after confirming the safe "
        "state with the responsible control-room operator. Preserve original evidence and record "
        "each action in the local audit ledger. Never send operational data to an external service.",
    ),
    (
        "SOP-02 Data Handling.md",
        "Sovereign Operations SOP 02: Sensitive data handling. Apply the configured local redaction "
        "policy before model inference. Restrict indexed documents to authorized owners and retain "
        "the source filename, checksum, and upload time. Do not copy credentials, national IDs, "
        "or confidential records to external URLs. Verify the audit ledger after a security incident.",
    ),
    (
        "SOP-03 Change Control.md",
        "Sovereign Operations SOP 03: Change control. Require a reviewed plan, documented rollback "
        "steps, and an accountable approver before production changes. Validate scripts without "
        "executing untrusted code. Record the change request, test outcome, and approval in the "
        "on-premise change register. Confirm local backups before applying a schema migration.",
    ),
)


def _load_sample_corpus(user: Dict) -> None:
    for filename, content in SAMPLE_SOVEREIGN_SOP_CORPUS:
        file_hash = hashlib.sha256(content.encode("utf-8")).hexdigest()
        added = add_document(
            owner_id=user["id"],
            filename=filename,
            content_type="text/markdown",
            file_hash=file_hash,
            content=content,
            size_bytes=len(content.encode("utf-8")),
        )
        if added:
            log_event(
                "file_upload",
                actor=user,
                details={"source": "sample_sop_corpus", "filename": filename},
            )
    st.toast("Sample sovereign SOP corpus loaded locally.", icon="📚")


def validate_python_source(source: str) -> Tuple[bool, str]:
    try:
        tree = ast.parse(source, mode="exec")
    except SyntaxError as exc:
        return False, f"Syntax error on line {exc.lineno}: {exc.msg}"
    forbidden_calls = {"eval", "exec", "compile", "open", "input"}
    forbidden_modules = {"os", "subprocess", "socket", "requests", "sys"}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            if any(alias.name.split(".", 1)[0] in forbidden_modules for alias in node.names):
                return False, "Dangerous Python imports are not allowed."
        if isinstance(node, ast.ImportFrom):
            if (node.module or "").split(".", 1)[0] in forbidden_modules:
                return False, "Dangerous Python imports are not allowed."
        if isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name) and node.func.id in forbidden_calls:
                return False, f"Dangerous Python call `{node.func.id}` is not allowed."
            if isinstance(node.func, ast.Attribute) and node.func.attr in {"system", "popen", "run"}:
                return False, "Dangerous process execution is not allowed."
    return True, "Python syntax is valid. Code was parsed only and was not executed."


def validate_read_only_sql(statement: str) -> Tuple[bool, str]:
    cleaned = statement.strip()
    if not cleaned:
        return False, "Enter a SQL query to validate."
    if not re.match(r"^(SELECT|WITH)\b", cleaned, flags=re.IGNORECASE):
        return False, "Only read-only SELECT or WITH queries are accepted."

    connection = sqlite3.connect(":memory:")
    try:
        connection.execute(
            "CREATE TABLE documents (doc_id TEXT, title TEXT, filename TEXT, content TEXT, uploaded_at TEXT)"
        )
        connection.execute("PRAGMA query_only = ON")
        connection.set_progress_handler(lambda: 1, 100000)
        connection.execute("EXPLAIN QUERY PLAN " + cleaned).fetchall()
        return True, "Read-only SQL syntax is valid against the local documents schema. It was not executed."
    except sqlite3.Error as exc:
        return False, f"SQL validation failed: {exc}"
    finally:
        connection.close()


def _index_uploaded_files(uploaded_files: list, user: Dict) -> None:
    for uploaded in uploaded_files:
        try:
            data = uploaded.getvalue()
            content, file_hash, size_bytes = prepare_document(uploaded.name, data)
            clean_content, pii_counts = sanitize_sovereign_input(content)
            added = add_document(
                owner_id=user["id"],
                filename=uploaded.name,
                content_type=mimetypes.guess_type(uploaded.name)[0] or "application/octet-stream",
                file_hash=file_hash,
                content=clean_content,
                size_bytes=size_bytes,
            )
            if added:
                log_event(
                    "file_upload",
                    actor=user,
                    details={
                        "source": "knowledge_vault",
                        "filename": uploaded.name,
                        "size_bytes": size_bytes,
                        "redaction_count": sum(pii_counts.values()),
                    },
                )
                st.toast(f"Indexed {uploaded.name} locally.", icon="📄")
                if pii_counts:
                    log_event(
                        "pii_redaction",
                        actor=user,
                        details={"source": "knowledge_vault", "counts": pii_counts},
                    )
            else:
                st.info(f"`{uploaded.name}` is already indexed for your account.")
        except DocumentProcessingError as exc:
            st.error(f"{uploaded.name}: {exc}")


def _render_document_list(user: Dict) -> List[Dict]:
    documents = list_documents(user["id"], is_admin=user["role"] == "Admin")
    if not documents:
        st.info("Your vault is empty. Add a PDF, TXT, Markdown, or CSV file to begin.")
        return documents

    frame = pd.DataFrame(
        [
            {
                "Document": item["filename"],
                "Type": item["content_type"],
                "Size": f"{item['size_bytes'] / 1024:.1f} KB",
                "Indexed (UTC)": item["uploaded_at"],
                **(
                    {"Owner": f"{item['owner_name']} · {item['owner_email']}"}
                    if user["role"] == "Admin"
                    else {}
                ),
            }
            for item in documents
        ]
    )
    st.dataframe(frame, width="stretch", hide_index=True)

    for item in documents:
        left, right = st.columns([5, 1])
        left.caption(f"{item['filename']} · {item['size_bytes']:,} bytes")
        if right.button("Delete", key=f"delete_doc_{item['id']}"):
            if delete_document(item["id"], user["id"], is_admin=user["role"] == "Admin"):
                log_event(
                    "document_deleted",
                    actor=user,
                    details={"document_id": item["id"], "filename": item["filename"]},
                )
                st.success(f"Deleted `{item['filename']}`.")
                st.rerun()
    return documents


def _render_rag_query(documents: List[Dict], user: Dict, base_url: str, llm_model: str, simulation_mode: bool) -> None:
    with st.container(border=True):
        st.subheader("Ask the knowledge vault")
        with st.form("knowledge_query_form"):
            query = st.text_input("Question", placeholder="What does the local policy say about …")
            ask = st.form_submit_button("Search & answer", type="primary")
        if not ask:
            return
        if not documents:
            st.warning("Index at least one local document before asking a question.")
            return

        verdict = evaluate_prompt_security(query)
        if verdict["blocked"]:
            log_event(
                "security_threat_blocked",
                actor=user,
                details={
                    "source": "knowledge_vault",
                    "score": verdict["score"],
                    "risk": verdict["risk"],
                    "indicators": verdict["indicators"],
                },
            )
            st.toast("High-risk query blocked by the security firewall.", icon="🛡️")
            st.error("This query was blocked before retrieval or model inference.")
            return

        clean_query, pii_counts = sanitize_sovereign_input(query)
        chunks = list_document_chunks(
            user["id"],
            is_admin=user["role"] == "Admin",
        )
        sources = _score_chunks(clean_query, chunks)[:4]
        if not sources:
            st.info("No matching passages were found in the indexed documents.")
            log_event("rag_query", actor=user, details={"source_count": 0})
            if pii_counts:
                log_event("pii_redaction", actor=user, details={"source": "rag", "counts": pii_counts})
            return

        context_parts = []
        for index, (_, item) in enumerate(sources, start=1):
            safe_filename, filename_counts = sanitize_sovereign_input(item["filename"])
            for label, count in filename_counts.items():
                pii_counts[label] = pii_counts.get(label, 0) + count
            context_parts.append(
                f"[S{index}] {safe_filename} · chunk {item['chunk_index'] + 1}\n{item['content']}"
            )
        prompt = (
            f"Question: {clean_query}\n\n"
            "Answer using only the supplied local sources. Cite factual statements with [S1], [S2], etc. "
            "If the sources do not contain the answer, say so.\n\n"
            + "\n\n".join(context_parts)
        )

        try:
            with st.spinner(f"Searching locally and consulting {llm_model}…"):
                result = invoke_open_weight_model(
                    model_name=llm_model,
                    prompt=prompt,
                    system_prompt="You are a grounded local RAG assistant. Cite the supplied source labels.",
                    base_url=base_url,
                    simulation_mode=simulation_mode,
                    redact_pii=False,
                )
            st.markdown(result["response"])
            if pii_counts:
                st.caption(f"Privacy shield applied · {pii_counts}")
            with st.expander("Retrieved source passages", expanded=True):
                for index, (score, item) in enumerate(sources, start=1):
                    st.markdown(f"**[S{index}]** · relevance {score:.3f}")
                    st.caption(item["filename"])
                    st.markdown(
                        _highlighted_excerpt(item["content"], clean_query),
                        unsafe_allow_html=True,
                    )
            log_event(
                "rag_query",
                actor=user,
                details={
                    "source_count": len(sources),
                    "document_ids": list(dict.fromkeys(item["document_id"] for _, item in sources)),
                    "chunk_ids": [item["id"] for _, item in sources],
                    "model": llm_model,
                    "redaction_count": sum(pii_counts.values()),
                },
            )
            if pii_counts:
                log_event("pii_redaction", actor=user, details={"source": "rag", "counts": pii_counts})
        except ModelRequestError as exc:
            log_event("rag_query_failed", actor=user, details={"model": llm_model})
            st.error(str(exc))


def _render_sandbox(documents: List[Dict], user: Dict) -> None:
    with st.expander("Safe code & SQL validation"):
        python_tab, sql_tab = st.tabs(["Python syntax", "Read-only SQL"])
        with python_tab:
            with st.form("python_syntax_form"):
                python_source = st.text_area(
                    "Python code",
                    value="def summarize(records):\n    return len(records)",
                    height=140,
                )
                validate_python = st.form_submit_button("Validate syntax")
            if validate_python:
                valid, message = validate_python_source(python_source)
                (st.success if valid else st.error)(message)
                log_event(
                    "sandbox_validation",
                    actor=user,
                    details={"language": "python", "valid": valid},
                )
        with sql_tab:
            with st.form("sql_validation_form"):
                sql_source = st.text_area(
                    "Read-only query",
                    value="SELECT filename, length(content) AS characters FROM documents LIMIT 20;",
                    height=120,
                )
                validate_sql = st.form_submit_button("Validate query")
            if validate_sql:
                valid, message = validate_read_only_sql(sql_source)
                (st.success if valid else st.error)(message)
                log_event(
                    "sandbox_validation",
                    actor=user,
                    details={"language": "sql", "valid": valid},
                )


def render_sovereign_rag_sandbox(
    user: Dict,
    base_url: str,
    llm_model: str,
    simulation_mode: bool,
) -> None:
    render_section_header(
        "Workspaces / Trusted knowledge",
        "Knowledge Vault & RAG",
        "Index local documents, ask source-grounded questions, and validate code without executing untrusted programs.",
    )

    with st.container(border=True):
        st.subheader("Add documents to your vault")
        uploaded_files = st.file_uploader(
            "Choose PDF, TXT, Markdown, or CSV files",
            type=VAULT_FILE_TYPES,
            accept_multiple_files=True,
            key="vault_uploads",
        )
        if st.button("Sanitize & index selected files", type="primary"):
            if uploaded_files:
                _index_uploaded_files(uploaded_files, user)
            else:
                st.warning("Choose at least one file to index.")
        if st.button("Load Sample Sovereign SOP Corpus"):
            _load_sample_corpus(user)

    documents = _render_document_list(user)
    _render_rag_query(documents, user, base_url, llm_model, simulation_mode)
    _render_sandbox(documents, user)
