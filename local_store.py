import json
import hashlib
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, Generator, List, Optional, Tuple


DB_PATH = Path(__file__).resolve().parent / "storage" / "workbench.db"
AUDIT_GENESIS_HASH = "0" * 64
DEFAULT_GUARDRAIL_POLICY = {
    "AADHAAR_ID": True,
    "PAN_CARD": True,
    "EMAIL_ADDRESS": True,
    "PHONE_NUMBER": True,
    "IPV4_ADDRESS": True,
    "SECRET_KEY": True,
    "CREDIT_CARD": True,
}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _chunk_document(
    content: str,
    chunk_size: int = 600,
    overlap: int = 120,
) -> List[Tuple[int, str, int]]:
    chunks: List[Tuple[int, str, int]] = []
    start = 0
    while start < len(content):
        end = min(start + chunk_size, len(content))
        text = content[start:end].strip()
        if text:
            chunks.append((len(chunks), text, len(text.split())))
        if end == len(content):
            break
        start = end - overlap
    return chunks


def _audit_digest(prev_hash: str, actor: str, action: str, details_json: str, created_at: str) -> str:
    payload = f"{prev_hash}{actor}{action}{details_json}{created_at}"
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


@contextmanager
def db_connection() -> Generator[sqlite3.Connection, None, None]:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(str(DB_PATH), timeout=15)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("PRAGMA busy_timeout = 15000")
    try:
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def initialize_storage() -> None:
    with db_connection() as connection:
        connection.execute("PRAGMA journal_mode = WAL")
        connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT NOT NULL UNIQUE COLLATE NOCASE,
                display_name TEXT NOT NULL,
                full_name TEXT NOT NULL,
                email TEXT NOT NULL,
                password_hash TEXT NOT NULL,
                salt TEXT NOT NULL,
                iterations INTEGER NOT NULL,
                role TEXT NOT NULL DEFAULT 'Analyst',
                created_at TEXT NOT NULL,
                last_login_at TEXT,
                failed_attempts INTEGER NOT NULL DEFAULT 0,
                locked_until TEXT
            );

            CREATE TABLE IF NOT EXISTS conversations (
                id TEXT PRIMARY KEY,
                owner_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                title TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                conversation_id TEXT NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
                role TEXT NOT NULL CHECK (role IN ('user', 'assistant')),
                content TEXT NOT NULL,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS documents (
                id TEXT PRIMARY KEY,
                owner_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                filename TEXT NOT NULL,
                content_type TEXT NOT NULL,
                file_hash TEXT NOT NULL,
                content TEXT NOT NULL,
                size_bytes INTEGER NOT NULL,
                uploaded_at TEXT NOT NULL,
                UNIQUE(owner_id, file_hash)
            );

            CREATE TABLE IF NOT EXISTS audit_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                actor_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
                username TEXT NOT NULL,
                role TEXT NOT NULL,
                action TEXT NOT NULL,
                details_json TEXT NOT NULL,
                created_at TEXT NOT NULL,
                prev_hash TEXT,
                event_hash TEXT
            );

            CREATE TABLE IF NOT EXISTS document_chunks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                document_id TEXT NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
                chunk_index INTEGER NOT NULL,
                content TEXT NOT NULL,
                token_count INTEGER NOT NULL,
                UNIQUE(document_id, chunk_index)
            );

            CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_conversations_owner_updated
                ON conversations(owner_id, updated_at DESC);
            CREATE INDEX IF NOT EXISTS idx_messages_conversation
                ON messages(conversation_id, id);
            CREATE INDEX IF NOT EXISTS idx_documents_owner_uploaded
                ON documents(owner_id, uploaded_at DESC);
            CREATE INDEX IF NOT EXISTS idx_audit_created
                ON audit_events(created_at DESC);
            CREATE INDEX IF NOT EXISTS idx_audit_action
                ON audit_events(action);
            """
        )
        user_columns = {
            row["name"] for row in connection.execute("PRAGMA table_info(users)").fetchall()
        }
        for column, definition in (
            ("full_name", "TEXT NOT NULL DEFAULT ''"),
            ("email", "TEXT NOT NULL DEFAULT ''"),
            ("last_login_at", "TEXT"),
            ("failed_attempts", "INTEGER NOT NULL DEFAULT 0"),
            ("locked_until", "TEXT"),
        ):
            if column not in user_columns:
                connection.execute(f"ALTER TABLE users ADD COLUMN {column} {definition}")

        user_rows = connection.execute(
            "SELECT id, username, display_name, full_name, email FROM users ORDER BY id"
        ).fetchall()
        seeded_emails = {
            "admin": "admin@sovereign.local",
            "analyst": "analyst@sovereign.local",
        }
        seen_emails: set[str] = set()
        for row in user_rows:
            username = (row["username"] or "").strip()
            email = (row["email"] or "").strip().lower()
            if not email:
                email = seeded_emails.get(
                    username.lower(),
                    f"{username.lower()}@sovereign.local",
                )
            if email in seen_emails:
                email = f"legacy-{row['id']}@sovereign.local"
                while email in seen_emails:
                    email = f"legacy-{row['id']}-{len(seen_emails)}@sovereign.local"
            seen_emails.add(email)
            full_name = (row["full_name"] or "").strip()
            if not full_name:
                full_name = (row["display_name"] or username or f"User {row['id']}").strip()
            if (
                row["email"] != email
                or row["full_name"] != full_name
                or row["display_name"] != full_name
            ):
                connection.execute(
                    "UPDATE users SET email = ?, full_name = ?, display_name = ? WHERE id = ?",
                    (email, full_name, full_name, row["id"]),
                )
        connection.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_users_email_lower ON users(lower(email))"
        )
        connection.execute(
            "UPDATE users SET role = CASE lower(role) "
            "WHEN 'admin' THEN 'Admin' WHEN 'auditor' THEN 'Auditor' ELSE 'Analyst' END"
        )

        audit_columns = {
            row["name"] for row in connection.execute("PRAGMA table_info(audit_events)").fetchall()
        }
        for column in ("email", "full_name", "prev_hash", "event_hash"):
            if column not in audit_columns:
                connection.execute(f"ALTER TABLE audit_events ADD COLUMN {column} TEXT")
        connection.execute(
            """
            UPDATE audit_events
            SET email = COALESCE(
                    (SELECT email FROM users WHERE users.id = audit_events.actor_id),
                    (SELECT email FROM users WHERE lower(users.username) = lower(audit_events.username) LIMIT 1),
                    email
                ),
                full_name = COALESCE(
                    (SELECT full_name FROM users WHERE users.id = audit_events.actor_id),
                    (SELECT full_name FROM users WHERE lower(users.username) = lower(audit_events.username) LIMIT 1),
                    full_name
                )
            WHERE email IS NULL OR full_name IS NULL
            """
        )
        previous_hash = AUDIT_GENESIS_HASH
        events = connection.execute(
            "SELECT id, username, action, details_json, created_at, prev_hash, event_hash "
            "FROM audit_events ORDER BY id"
        ).fetchall()
        for event in events:
            event_hash = event["event_hash"]
            if not event_hash:
                event_hash = _audit_digest(
                    previous_hash,
                    event["username"],
                    event["action"],
                    event["details_json"],
                    event["created_at"],
                )
                connection.execute(
                    "UPDATE audit_events SET prev_hash = ?, event_hash = ? WHERE id = ?",
                    (previous_hash, event_hash, event["id"]),
                )
            previous_hash = event_hash

        for key, value in DEFAULT_GUARDRAIL_POLICY.items():
            connection.execute(
                "INSERT OR IGNORE INTO settings (key, value, updated_at) VALUES (?, ?, ?)",
                (f"guardrail.{key}", json.dumps(value), _now()),
            )

        existing_chunk_documents = {
            row["document_id"]
            for row in connection.execute("SELECT DISTINCT document_id FROM document_chunks")
        }
        documents = connection.execute(
            "SELECT id, content FROM documents ORDER BY uploaded_at, id"
        ).fetchall()
        for document in documents:
            if document["id"] in existing_chunk_documents:
                continue
            connection.executemany(
                "INSERT INTO document_chunks (document_id, chunk_index, content, token_count) "
                "VALUES (?, ?, ?, ?)",
                [
                    (document["id"], chunk_index, chunk, token_count)
                    for chunk_index, chunk, token_count in _chunk_document(document["content"])
                ],
            )


def get_user_by_username(username: str) -> Optional[Dict[str, Any]]:
    with db_connection() as connection:
        row = connection.execute(
            "SELECT id, username, display_name, full_name, email, password_hash, salt, iterations, "
            "role, created_at, last_login_at, failed_attempts, locked_until "
            "FROM users WHERE username = ?",
            (username.strip().lower(),),
        ).fetchone()
    return dict(row) if row else None


def normalize_email(email: str) -> str:
    return email.strip().lower()


def get_user_by_email(email: str) -> Optional[Dict[str, Any]]:
    with db_connection() as connection:
        row = connection.execute(
            "SELECT id, username, display_name, full_name, email, password_hash, salt, iterations, "
            "role, created_at, last_login_at, failed_attempts, locked_until "
            "FROM users WHERE lower(email) = ?",
            (normalize_email(email),),
        ).fetchone()
    return dict(row) if row else None


def get_user_by_id(user_id: int) -> Optional[Dict[str, Any]]:
    with db_connection() as connection:
        row = connection.execute(
            "SELECT id, username, display_name, full_name, email, role, created_at, last_login_at "
            "FROM users WHERE id = ?",
            (user_id,),
        ).fetchone()
    return dict(row) if row else None


def update_last_login(user_id: int) -> None:
    with db_connection() as connection:
        connection.execute(
            "UPDATE users SET last_login_at = ? WHERE id = ?",
            (_now(), user_id),
        )


def record_failed_login(user_id: int) -> bool:
    locked_now = False
    with db_connection() as connection:
        connection.execute("BEGIN IMMEDIATE")
        row = connection.execute(
            "SELECT failed_attempts, locked_until FROM users WHERE id = ?", (user_id,)
        ).fetchone()
        if row is None:
            return False
        if row["locked_until"] and row["locked_until"] > _now():
            return False
        attempts = int(row["failed_attempts"] or 0) + 1
        locked_until = None
        if attempts >= 5:
            locked_until = (
                datetime.now(timezone.utc) + timedelta(minutes=15)
            ).isoformat(timespec="seconds")
            attempts = 0
            locked_now = True
        connection.execute(
            "UPDATE users SET failed_attempts = ?, locked_until = ? WHERE id = ?",
            (attempts, locked_until, user_id),
        )
    if locked_now:
        log_event(
            "account_locked",
            username=None,
            role="System",
            details={"user_id": user_id, "duration_minutes": 15},
        )
    return locked_now


def reset_failed_logins(user_id: int) -> None:
    with db_connection() as connection:
        connection.execute(
            "UPDATE users SET failed_attempts = 0, locked_until = NULL WHERE id = ?",
            (user_id,),
        )


def insert_user(
    username: str,
    display_name: str,
    email: str,
    password_hash: str,
    salt: str,
    iterations: int,
    role: str,
) -> int:
    normalized_email = normalize_email(email)
    full_name = display_name.strip()
    normalized_username = username.strip().lower()
    with db_connection() as connection:
        cursor = connection.execute(
            "INSERT INTO users "
            "(username, display_name, full_name, email, password_hash, salt, iterations, role, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                normalized_username,
                full_name,
                full_name,
                normalized_email,
                password_hash,
                salt,
                iterations,
                role,
                _now(),
            ),
        )
        if cursor.lastrowid is None:
            raise RuntimeError("The user was inserted but SQLite returned no row ID.")
        return cursor.lastrowid


def list_users() -> List[Dict[str, Any]]:
    with db_connection() as connection:
        rows = connection.execute(
            "SELECT id, full_name, email, role, created_at, last_login_at "
            "FROM users ORDER BY lower(full_name), lower(email)"
        ).fetchall()
    return [dict(row) for row in rows]


def delete_user(user_id: int, acting_user_id: int) -> None:
    with db_connection() as connection:
        connection.execute("BEGIN IMMEDIATE")
        target = connection.execute("SELECT id, role FROM users WHERE id = ?", (user_id,)).fetchone()
        if target is None:
            raise ValueError("That user no longer exists.")
        if user_id == acting_user_id:
            raise ValueError("You cannot remove your own active account.")
        if target["role"] == "Admin":
            admin_count = connection.execute(
                "SELECT COUNT(*) FROM users WHERE role = 'Admin'"
            ).fetchone()[0]
            if admin_count <= 1:
                raise ValueError("The last administrator account cannot be removed.")
        connection.execute("DELETE FROM users WHERE id = ?", (user_id,))


def log_event(
    action: str,
    actor: Optional[Dict[str, Any]] = None,
    details: Optional[Dict[str, Any]] = None,
    username: Optional[str] = None,
    role: Optional[str] = None,
    email: Optional[str] = None,
    full_name: Optional[str] = None,
) -> None:
    actor_id = actor.get("id") if actor else None
    event_username = str((actor.get("username") if actor else None) or username or "system")
    event_role = str((actor.get("role") if actor else None) or role or "System")
    event_email = normalize_email(actor.get("email") or "") if actor else normalize_email(email or "")
    event_full_name = actor.get("full_name") if actor else full_name
    payload = json.dumps(details or {}, ensure_ascii=True, sort_keys=True)
    created_at = _now()
    with db_connection() as connection:
        connection.execute("BEGIN IMMEDIATE")
        previous = connection.execute(
            "SELECT event_hash FROM audit_events ORDER BY id DESC LIMIT 1"
        ).fetchone()
        previous_hash = previous["event_hash"] if previous and previous["event_hash"] else AUDIT_GENESIS_HASH
        event_hash = _audit_digest(
            previous_hash,
            event_username,
            action,
            payload,
            created_at,
        )
        connection.execute(
            "INSERT INTO audit_events "
            "(actor_id, username, email, full_name, role, action, details_json, created_at, prev_hash, event_hash) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                actor_id,
                event_username,
                event_email or None,
                event_full_name,
                event_role,
                action,
                payload,
                created_at,
                previous_hash,
                event_hash,
            ),
        )


def count_documents(user_id: int, is_admin: bool = False) -> int:
    query = "SELECT COUNT(*) FROM documents"
    parameters: tuple = ()
    if not is_admin:
        query += " WHERE owner_id = ?"
        parameters = (user_id,)
    with db_connection() as connection:
        return int(connection.execute(query, parameters).fetchone()[0])


def add_document(
    owner_id: int,
    filename: str,
    content_type: str,
    file_hash: str,
    content: str,
    size_bytes: int,
) -> bool:
    with db_connection() as connection:
        cursor = connection.execute(
            "INSERT OR IGNORE INTO documents "
            "(id, owner_id, filename, content_type, file_hash, content, size_bytes, uploaded_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                str(uuid.uuid4()),
                owner_id,
                filename,
                content_type,
                file_hash,
                content,
                size_bytes,
                _now(),
            ),
        )
        if cursor.rowcount != 1:
            return False
        document_id = connection.execute(
            "SELECT id FROM documents WHERE owner_id = ? AND file_hash = ?",
            (owner_id, file_hash),
        ).fetchone()["id"]
        connection.executemany(
            "INSERT OR IGNORE INTO document_chunks "
            "(document_id, chunk_index, content, token_count) VALUES (?, ?, ?, ?)",
            [
                (document_id, chunk_index, chunk, token_count)
                for chunk_index, chunk, token_count in _chunk_document(content)
            ],
        )
        return True


def list_documents(user_id: int, is_admin: bool = False) -> List[Dict[str, Any]]:
    query = (
        "SELECT d.id, d.owner_id, d.filename, d.content_type, d.file_hash, d.content, "
        "d.size_bytes, d.uploaded_at, u.username AS owner_username, "
        "u.full_name AS owner_name, u.email AS owner_email "
        "FROM documents d JOIN users u ON u.id = d.owner_id"
    )
    parameters: tuple = ()
    if not is_admin:
        query += " WHERE d.owner_id = ?"
        parameters = (user_id,)
    query += " ORDER BY d.uploaded_at DESC"
    with db_connection() as connection:
        rows = connection.execute(query, parameters).fetchall()
    return [dict(row) for row in rows]


def list_document_chunks(user_id: int, is_admin: bool = False) -> List[Dict[str, Any]]:
    query = (
        "SELECT c.id, c.document_id, c.chunk_index, c.content, c.token_count, "
        "d.filename, d.owner_id FROM document_chunks c "
        "JOIN documents d ON d.id = c.document_id"
    )
    parameters: tuple = ()
    if not is_admin:
        query += " WHERE d.owner_id = ?"
        parameters = (user_id,)
    query += " ORDER BY d.uploaded_at DESC, c.chunk_index"
    with db_connection() as connection:
        rows = connection.execute(query, parameters).fetchall()
    return [dict(row) for row in rows]


def delete_document(document_id: str, user_id: int, is_admin: bool = False) -> bool:
    query = "DELETE FROM documents WHERE id = ?"
    parameters: tuple = (document_id,)
    if not is_admin:
        query += " AND owner_id = ?"
        parameters = (document_id, user_id)
    with db_connection() as connection:
        cursor = connection.execute(query, parameters)
        return cursor.rowcount == 1


def create_conversation(owner_id: int, title: str = "New conversation") -> str:
    conversation_id = str(uuid.uuid4())
    now = _now()
    with db_connection() as connection:
        connection.execute(
            "INSERT INTO conversations (id, owner_id, title, created_at, updated_at) VALUES (?, ?, ?, ?, ?)",
            (conversation_id, owner_id, title[:100], now, now),
        )
    return conversation_id


def list_conversations(owner_id: int) -> List[Dict[str, Any]]:
    with db_connection() as connection:
        rows = connection.execute(
            "SELECT id, title, created_at, updated_at FROM conversations "
            "WHERE owner_id = ? ORDER BY updated_at DESC",
            (owner_id,),
        ).fetchall()
    return [dict(row) for row in rows]


def conversation_exists(conversation_id: str, owner_id: int) -> bool:
    with db_connection() as connection:
        row = connection.execute(
            "SELECT 1 FROM conversations WHERE id = ? AND owner_id = ?",
            (conversation_id, owner_id),
        ).fetchone()
    return row is not None


def save_message(conversation_id: str, role: str, content: str, title: Optional[str] = None) -> None:
    now = _now()
    with db_connection() as connection:
        connection.execute(
            "INSERT INTO messages (conversation_id, role, content, created_at) VALUES (?, ?, ?, ?)",
            (conversation_id, role, content, now),
        )
        if title:
            connection.execute(
                "UPDATE conversations SET title = ?, updated_at = ? WHERE id = ?",
                (title[:100], now, conversation_id),
            )
        else:
            connection.execute(
                "UPDATE conversations SET updated_at = ? WHERE id = ?",
                (now, conversation_id),
            )


def get_messages(conversation_id: str, owner_id: int) -> List[Dict[str, Any]]:
    with db_connection() as connection:
        rows = connection.execute(
            "SELECT m.id, m.role, m.content, m.created_at FROM messages m "
            "JOIN conversations c ON c.id = m.conversation_id "
            "WHERE m.conversation_id = ? AND c.owner_id = ? ORDER BY m.id",
            (conversation_id, owner_id),
        ).fetchall()
    return [dict(row) for row in rows]


def delete_conversation(conversation_id: str, owner_id: int) -> bool:
    with db_connection() as connection:
        cursor = connection.execute(
            "DELETE FROM conversations WHERE id = ? AND owner_id = ?",
            (conversation_id, owner_id),
        )
        return cursor.rowcount == 1


def count_audit_events(user_id: int, is_admin: bool = False) -> int:
    query = "SELECT COUNT(*) FROM audit_events"
    parameters: tuple = ()
    if not is_admin:
        query += " WHERE actor_id = ?"
        parameters = (user_id,)
    with db_connection() as connection:
        return int(connection.execute(query, parameters).fetchone()[0])


def list_audit_events(
    user_id: Optional[int] = None,
    limit: int = 5000,
) -> List[Dict[str, Any]]:
    query = (
        "SELECT id, username, email, full_name, role, action, details_json, created_at "
        "FROM audit_events"
    )
    parameters: tuple = ()
    if user_id is not None:
        query += " WHERE actor_id = ?"
        parameters = (user_id,)
    query += " ORDER BY id DESC LIMIT ?"
    parameters += (max(1, min(limit, 20000)),)
    with db_connection() as connection:
        rows = connection.execute(query, parameters).fetchall()
    return [dict(row) for row in rows]


def verify_audit_ledger() -> Dict[str, Any]:
    with db_connection() as connection:
        events = connection.execute(
            "SELECT id, username, action, details_json, created_at, prev_hash, event_hash "
            "FROM audit_events ORDER BY id"
        ).fetchall()
    previous_hash = AUDIT_GENESIS_HASH
    for event in events:
        expected_hash = _audit_digest(
            previous_hash,
            event["username"],
            event["action"],
            event["details_json"],
            event["created_at"],
        )
        if event["prev_hash"] != previous_hash or event["event_hash"] != expected_hash:
            return {"verified": False, "event_id": event["id"], "records_checked": len(events)}
        previous_hash = event["event_hash"]
    return {"verified": True, "event_id": None, "records_checked": len(events)}


def get_guardrail_policy() -> Dict[str, bool]:
    policy = dict(DEFAULT_GUARDRAIL_POLICY)
    try:
        with db_connection() as connection:
            rows = connection.execute(
                "SELECT key, value FROM settings WHERE key LIKE 'guardrail.%'"
            ).fetchall()
    except sqlite3.OperationalError as exc:
        if "no such table: settings" not in str(exc).lower():
            raise
        return policy
    for row in rows:
        category = row["key"].removeprefix("guardrail.")
        if category in policy:
            try:
                value = json.loads(row["value"])
            except (TypeError, ValueError):
                raise ValueError(f"Invalid stored guardrail setting for {category}.")
            if type(value) is not bool:
                raise ValueError(f"Invalid stored guardrail setting for {category}.")
            policy[category] = value
    return policy


def set_guardrail_policy(policy: Dict[str, bool]) -> None:
    if set(policy) != set(DEFAULT_GUARDRAIL_POLICY) or any(
        type(value) is not bool for value in policy.values()
    ):
        raise ValueError("Guardrail policy must define every supported category as a boolean.")
    with db_connection() as connection:
        for category, enabled in policy.items():
            connection.execute(
                "INSERT INTO settings (key, value, updated_at) VALUES (?, ?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at",
                (f"guardrail.{category}", json.dumps(enabled), _now()),
            )


def list_recent_events(user_id: Optional[int] = None, limit: int = 8) -> List[Dict[str, Any]]:
    return list_audit_events(user_id=user_id, limit=limit)
