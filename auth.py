import hashlib
import hmac
import re
import secrets
import sqlite3
from datetime import datetime, timezone
from typing import Any, Dict, Optional, Tuple

import streamlit as st

from local_store import (
    delete_user as delete_stored_user,
    get_user_by_email,
    get_user_by_id,
    initialize_storage,
    insert_user,
    log_event,
    normalize_email,
    record_failed_login,
    reset_failed_logins,
    update_last_login,
)


PASSWORD_ITERATIONS = 310_000
DEFAULT_ACCOUNTS = (
    ("Sovereign Administrator", "admin@sovereign.local", "Admin@123456", "Admin"),
    ("Workbench Analyst", "analyst@sovereign.local", "Analyst@123", "Analyst"),
)
EMAIL_PATTERN = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")


def _public_user(user: Dict[str, Any]) -> Dict[str, Any]:
    full_name = user.get("full_name") or user.get("display_name") or ""
    return {
        "id": user["id"],
        "username": user.get("username") or user["email"],
        "full_name": full_name,
        "display_name": full_name,
        "email": normalize_email(user["email"]),
        "role": user["role"],
    }


def hash_password(password: str, salt: Optional[bytes] = None) -> Tuple[str, str]:
    salt_bytes = salt or secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt_bytes,
        PASSWORD_ITERATIONS,
    )
    return digest.hex(), salt_bytes.hex()


def verify_password(password: str, password_hash: str, salt_hex: str, iterations: int) -> bool:
    digest = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        bytes.fromhex(salt_hex),
        iterations,
    )
    return hmac.compare_digest(digest.hex(), password_hash)


def password_policy_feedback(password: str) -> Dict[str, bool]:
    return {
        "At least 10 characters": len(password) >= 10,
        "An uppercase letter": bool(re.search(r"[A-Z]", password)),
        "A lowercase letter": bool(re.search(r"[a-z]", password)),
        "A number": bool(re.search(r"\d", password)),
        "A special character": bool(re.search(r"[^A-Za-z0-9]", password)),
    }


def initialize_auth() -> None:
    initialize_storage()
    for full_name, email, password, role in DEFAULT_ACCOUNTS:
        normalized_email = normalize_email(email)
        if get_user_by_email(normalized_email) is None:
            password_hash, salt = hash_password(password)
            try:
                insert_user(
                    username=normalized_email,
                    display_name=full_name,
                    email=normalized_email,
                    password_hash=password_hash,
                    salt=salt,
                    iterations=PASSWORD_ITERATIONS,
                    role=role,
                )
            except sqlite3.IntegrityError:
                if get_user_by_email(normalized_email) is None:
                    raise


def is_valid_email(email: str) -> bool:
    return bool(EMAIL_PATTERN.fullmatch(normalize_email(email)))


def authenticate_user(email: str, password: str) -> Optional[Dict[str, Any]]:
    normalized_email = normalize_email(email)
    if not is_valid_email(normalized_email):
        return None
    user = get_user_by_email(normalized_email)
    if not user:
        return None
    locked_until = user.get("locked_until")
    if locked_until:
        try:
            if datetime.fromisoformat(locked_until) > datetime.now(timezone.utc):
                return None
        except (ValueError, TypeError):
            return None
    try:
        valid = verify_password(password, user["password_hash"], user["salt"], user["iterations"])
    except (ValueError, TypeError):
        return None
    if not valid:
        record_failed_login(user["id"])
        return None
    reset_failed_logins(user["id"])
    update_last_login(user["id"])
    updated_user = get_user_by_id(user["id"])
    if updated_user is None:
        raise RuntimeError("The account authenticated but could not be read back.")
    return _public_user(updated_user)


def create_local_user(
    email: str,
    full_name: str,
    password: str,
    role: str = "Analyst",
    acting_user: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    email = normalize_email(email)
    full_name = full_name.strip()
    if not full_name or len(full_name) > 80:
        raise ValueError("Enter a full name between 1 and 80 characters.")
    if not is_valid_email(email):
        raise ValueError("Enter a valid email address, such as you@example.com.")
    unmet_requirements = [
        requirement for requirement, passed in password_policy_feedback(password).items() if not passed
    ]
    if unmet_requirements:
        raise ValueError("Password requirements not met: " + ", ".join(unmet_requirements) + ".")
    if role not in {"Admin", "Auditor", "Analyst"}:
        raise ValueError("Choose a valid local role.")
    if role != "Analyst" and (acting_user is None or acting_user.get("role") != "Admin"):
        raise ValueError("Only an administrator can create Auditor or Admin accounts.")
    password_hash, salt = hash_password(password)
    try:
        user_id = insert_user(
            username=email,
            display_name=full_name,
            email=email,
            password_hash=password_hash,
            salt=salt,
            iterations=PASSWORD_ITERATIONS,
            role=role,
        )
    except sqlite3.IntegrityError as exc:
        if get_user_by_email(email) is not None:
            raise ValueError("An account with that email address is already registered.") from exc
        raise
    user = get_user_by_id(user_id)
    if user is None:
        raise RuntimeError("The account was created but could not be read back.")
    return user


def remove_local_user(user_id: int, acting_user: Dict[str, Any]) -> None:
    if acting_user.get("role") != "Admin":
        raise ValueError("Only an administrator can manage local accounts.")
    delete_stored_user(user_id, acting_user["id"])


def render_login_screen() -> None:
    left, center, right = st.columns([1, 1.3, 1])
    with center:
        with st.container(border=True, key="wb-login-card"):
            st.markdown(
                """
                <div class="login-brand">
                    <div class="login-mark">S/</div>
                    <div class="login-kicker">SIH26117 · PRIVATE BY DESIGN</div>
                    <h1>Sovereign AI Workbench</h1>
                    <p>Air-Gapped On-Premise Control Plane</p>
                </div>
                """,
                unsafe_allow_html=True,
            )
            st.subheader("Sign in to your enclave")
            sign_in_tab, register_tab = st.tabs(["Sign in", "Register account"])

            with sign_in_tab:
                with st.form("login_form", clear_on_submit=True):
                    email = st.text_input(
                        "Email address",
                        placeholder="you@example.com",
                        autocomplete="email",
                    )
                    password = st.text_input("Password", type="password", autocomplete="current-password")
                    submitted = st.form_submit_button("Sign In", type="primary", use_container_width=True)
                if submitted:
                    user = authenticate_user(email, password)
                    if user:
                        st.session_state["auth_user"] = user
                        st.session_state["workspace_nav"] = "Home Dashboard"
                        log_event("login_success", actor=user)
                        st.toast("Signed in to your local workbench.", icon="✅")
                        st.rerun()
                    log_event(
                        "login_failed",
                        username=normalize_email(email) or "unknown",
                        role="Unauthenticated",
                        email=normalize_email(email),
                    )
                    st.error("Sign-in failed. Check your email address and password.")

            with register_tab:
                full_name = st.text_input("Full name", key="register_full_name")
                new_email = st.text_input(
                    "Email address",
                    placeholder="you@example.com",
                    autocomplete="email",
                    key="register_email",
                )
                new_password = st.text_input(
                    "Password",
                    type="password",
                    key="register_password",
                )
                feedback = password_policy_feedback(new_password)
                st.caption(
                    "Password policy · "
                    + " · ".join(
                        f"{'✓' if passed else '○'} {requirement}"
                        for requirement, passed in feedback.items()
                    )
                )
                confirm_password = st.text_input(
                    "Confirm password",
                    type="password",
                    key="register_confirm_password",
                )
                registered = st.button(
                    "Create analyst account",
                    type="primary",
                    use_container_width=True,
                    key="register_submit",
                )
                if registered:
                    if new_password != confirm_password:
                        st.error("The passwords do not match.")
                    else:
                        try:
                            user = create_local_user(
                                new_email,
                                full_name,
                                new_password,
                                role="Analyst",
                            )
                            user = authenticate_user(new_email, new_password)
                            if user is None:
                                raise RuntimeError("The new account was created but could not be signed in.")
                            log_event("account_registered", actor=user)
                            log_event("login_success", actor=user)
                            st.session_state["auth_user"] = _public_user(user)
                            st.session_state["workspace_nav"] = "Home Dashboard"
                            st.toast("Account created and signed in.", icon="✅")
                            st.rerun()
                        except ValueError as exc:
                            st.error(str(exc))

            st.caption("Local accounts only · Passwords are salted and hashed on this device.")
            st.markdown(
                '<div class="login-demo-hint">'
                "Seeded admin · <code>admin@sovereign.local</code> / <code>Admin@123456</code>"
                "</div>",
                unsafe_allow_html=True,
            )


def current_user() -> Optional[Dict[str, Any]]:
    user = st.session_state.get("auth_user")
    if not user:
        return None
    stored_user = get_user_by_id(user["id"])
    if stored_user is None:
        _clear_private_session_state()
        return None
    current = _public_user(stored_user)
    st.session_state["auth_user"] = current
    return current


def sign_out(user: Dict[str, Any]) -> None:
    log_event("logout", actor=user)
    _clear_private_session_state()
    st.rerun()


def _clear_private_session_state() -> None:
    for key in (
        "auth_user",
        "active_chat_id",
        "chat_selector",
        "chat_attachment_nonce",
        "last_logged_workspace",
        "chat_attachment",
        "chat_redact_pii",
        "vault_uploads",
        "vision_upload",
        "vision_sample_loaded",
        "vision_result",
        "vision_result_asset",
        "sih_agent_trace",
        "audit_search",
    ):
        st.session_state.pop(key, None)
