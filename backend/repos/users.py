from __future__ import annotations

import json
import re
import secrets
import sqlite3
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from ..auth import generate_session_token, hash_password, hash_session_token, verify_password

CURRENT_LEGAL_VERSION = "1.0"


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(dt: datetime) -> str:
    return dt.isoformat()


class UsersRepoMixin:
    # ---------- Users & Sessions ----------

    def create_user(self, username: str, password: str) -> dict[str, Any]:
        clean_username = username.strip()
        user_id = uuid.uuid4().hex
        now = _iso(_utc_now())
        pw_hash = hash_password(password)
        with self._connect() as conn:
            try:
                conn.execute(
                    """
                    INSERT INTO users (id, username, password_hash, created_at)
                    VALUES (?, ?, ?, ?)
                    """,
                    (user_id, clean_username, pw_hash, now),
                )
            except sqlite3.IntegrityError as exc:
                raise ValueError("Пользователь с таким именем уже существует") from exc
        return {
            "id": user_id,
            "username": clean_username,
            "avatar_url": "",
            "legal_accepted_version": "",
            "legal_accepted_at": "",
            "needs_legal_consent": True,
            "created_at": now,
        }

    def ensure_user(self, username: str, password: str) -> None:
        if not username or not password:
            return
        with self._connect() as conn:
            row = conn.execute(
                "SELECT id FROM users WHERE username = ?",
                (username.strip(),),
            ).fetchone()
            if row:
                return
        self.create_user(username, password)

    def authenticate_user(self, username: str, password: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT id, username, password_hash, avatar_url, legal_accepted_version, legal_accepted_at, created_at FROM users WHERE username = ?",
                (username.strip(),),
            ).fetchone()
            if not row:
                return None
            if not verify_password(password, row["password_hash"]):
                return None
            acc_ver = (row["legal_accepted_version"] or "").strip()
            return {
                "id": row["id"],
                "username": row["username"],
                "avatar_url": row["avatar_url"] or "",
                "legal_accepted_version": acc_ver,
                "legal_accepted_at": row["legal_accepted_at"] or "",
                "needs_legal_consent": acc_ver != CURRENT_LEGAL_VERSION,
                "created_at": row["created_at"],
            }

    def create_session(self, user_id: str, ttl_hours: int = 168) -> str:
        raw_token = generate_session_token()
        token_hash = hash_session_token(raw_token)
        now = _utc_now()
        expires = now + timedelta(hours=ttl_hours)
        with self._connect() as conn:
            conn.execute("DELETE FROM sessions WHERE expires_at < ?", (_iso(now),))
            conn.execute(
                """
                INSERT INTO sessions (token_hash, user_id, created_at, expires_at)
                VALUES (?, ?, ?, ?)
                """,
                (token_hash, user_id, _iso(now), _iso(expires)),
            )
        return raw_token

    def get_user_by_session(self, raw_token: str) -> dict[str, Any] | None:
        if not raw_token:
            return None
        token_hash = hash_session_token(raw_token)
        now_iso = _iso(_utc_now())
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT u.id, u.username, u.avatar_url, u.legal_accepted_version, u.legal_accepted_at, u.created_at, s.expires_at
                FROM sessions s
                JOIN users u ON u.id = s.user_id
                WHERE s.token_hash = ?
                """,
                (token_hash,),
            ).fetchone()
            if not row:
                return None
            if row["expires_at"] < now_iso:
                conn.execute("DELETE FROM sessions WHERE token_hash = ?", (token_hash,))
                return None
            acc_ver = (row["legal_accepted_version"] or "").strip()
            return {
                "id": row["id"],
                "username": row["username"],
                "avatar_url": row["avatar_url"] or "",
                "legal_accepted_version": acc_ver,
                "legal_accepted_at": row["legal_accepted_at"] or "",
                "needs_legal_consent": acc_ver != CURRENT_LEGAL_VERSION,
                "created_at": row["created_at"],
            }

    def accept_legal_consent(
        self, user_id: str, version: str = CURRENT_LEGAL_VERSION
    ) -> dict[str, Any] | None:
        now = _iso(_utc_now())
        ver = (version or CURRENT_LEGAL_VERSION).strip()[:32]
        with self._connect() as conn:
            conn.execute(
                "UPDATE users SET legal_accepted_version = ?, legal_accepted_at = ? WHERE id = ?",
                (ver, now, user_id),
            )
            row = conn.execute(
                "SELECT id, username, avatar_url, legal_accepted_version, legal_accepted_at, created_at FROM users WHERE id = ?",
                (user_id,),
            ).fetchone()
            if not row:
                return None
            acc_ver = (row["legal_accepted_version"] or "").strip()
            return {
                "id": row["id"],
                "username": row["username"],
                "avatar_url": row["avatar_url"] or "",
                "legal_accepted_version": acc_ver,
                "legal_accepted_at": row["legal_accepted_at"] or "",
                "needs_legal_consent": acc_ver != CURRENT_LEGAL_VERSION,
                "created_at": row["created_at"],
            }

    def delete_session(self, raw_token: str) -> None:
        if not raw_token:
            return
        with self._connect() as conn:
            conn.execute(
                "DELETE FROM sessions WHERE token_hash = ?",
                (hash_session_token(raw_token),),
            )


    # ---------- Model Profiles & App State ----------

    def get_model_profiles(self) -> dict[str, str]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT model_key, launch_args FROM model_profiles"
            ).fetchall()
            return {row["model_key"]: row["launch_args"] for row in rows}

    def set_model_profile(self, model_key: str, launch_args: str) -> None:
        now = _iso(_utc_now())
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO model_profiles (model_key, launch_args, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(model_key) DO UPDATE SET
                    launch_args = excluded.launch_args,
                    updated_at = excluded.updated_at
                """,
                (model_key.strip(), launch_args.strip(), now),
            )

    def get_app_state(self, key: str, default: str = "") -> str:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT value FROM app_state WHERE key = ?",
                (key,),
            ).fetchone()
            return str(row["value"]) if row else default

    def set_app_state(self, key: str, value: str) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO app_state (key, value)
                VALUES (?, ?)
                ON CONFLICT(key) DO UPDATE SET value = excluded.value
                """,
                (key, value),
            )

    def get_user_preferred_model(self, user_id: str) -> str:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT preferred_model FROM user_preferences WHERE user_id = ?",
                (user_id,),
            ).fetchone()
            return str(row["preferred_model"]) if row else ""

    def set_user_preferred_model(self, user_id: str, model_key: str) -> None:
        now = _iso(_utc_now())
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO user_preferences (user_id, preferred_model, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(user_id) DO UPDATE SET
                    preferred_model = excluded.preferred_model,
                    updated_at = excluded.updated_at
                """,
                (user_id, model_key.strip(), now),
            )

    def get_user_global_system_prompt(self, user_id: str) -> str:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT global_system_prompt FROM user_preferences WHERE user_id = ?",
                (user_id,),
            ).fetchone()
            return str(row["global_system_prompt"]) if row and row["global_system_prompt"] else ""

    def set_user_global_system_prompt(self, user_id: str, prompt: str) -> str:
        now = _iso(_utc_now())
        clean_prompt = (prompt or "").strip()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO user_preferences (user_id, preferred_model, global_system_prompt, updated_at)
                VALUES (?, '', ?, ?)
                ON CONFLICT(user_id) DO UPDATE SET
                    global_system_prompt = excluded.global_system_prompt,
                    updated_at = excluded.updated_at
                """,
                (user_id, clean_prompt, now),
            )
        return clean_prompt

    # ---------- User API Preferences & Personal Secrets (v4.6.0) ----------

    @staticmethod
    def _mask_secret_key(key: str) -> str:
        clean = (key or "").strip()
        if not clean:
            return ""
        if len(clean) >= 10:
            return f"{clean[:4]}••••{clean[-4:]}"
        return "••••"

    def get_user_gemini_prefs(self, user_id: str) -> dict[str, Any]:
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT gemini_api_mode, gemini_api_service, gemini_enabled, gemini_auto_switch,
                       gemini_model, gemini_personal_proxy, gemini_selected_secret_id
                FROM user_preferences
                WHERE user_id = ?
                """,
                (user_id,),
            ).fetchone()
        if not row:
            return {
                "api_mode": "server",
                "api_service": "gemini",
                "enabled": True,
                "auto_switch": True,
                "model": "",
                "personal_proxy": "",
                "selected_secret_id": "",
            }
        mode = str(row["gemini_api_mode"] or "server").strip().lower()
        if mode not in ("server", "personal"):
            mode = "server"
        svc = str(row["gemini_api_service"] or "gemini").strip().lower() or "gemini"
        return {
            "api_mode": mode,
            "api_service": svc,
            "enabled": bool(row["gemini_enabled"]) if row["gemini_enabled"] is not None else True,
            "auto_switch": bool(row["gemini_auto_switch"]) if row["gemini_auto_switch"] is not None else True,
            "model": str(row["gemini_model"] or "").strip(),
            "personal_proxy": str(row["gemini_personal_proxy"] or "").strip(),
            "selected_secret_id": str(row["gemini_selected_secret_id"] or "").strip(),
        }

    def update_user_gemini_prefs(
        self,
        user_id: str,
        *,
        api_mode: str | None = None,
        api_service: str | None = None,
        enabled: bool | None = None,
        auto_switch: bool | None = None,
        model: str | None = None,
        personal_proxy: str | None = None,
        selected_secret_id: str | None = None,
    ) -> dict[str, Any]:
        cur = self.get_user_gemini_prefs(user_id)
        if api_mode is not None:
            clean_mode = str(api_mode).strip().lower()
            if clean_mode not in ("server", "personal"):
                raise ValueError("Режим API должен быть 'server' или 'personal'.")
            cur["api_mode"] = clean_mode
        if api_service is not None:
            clean_svc = str(api_service).strip().lower()
            if clean_svc:
                cur["api_service"] = clean_svc
        if enabled is not None:
            cur["enabled"] = bool(enabled)
        if auto_switch is not None:
            cur["auto_switch"] = bool(auto_switch)
        if model is not None:
            cur["model"] = str(model).strip()
        if personal_proxy is not None:
            cur["personal_proxy"] = str(personal_proxy).strip()
        if selected_secret_id is not None:
            cur["selected_secret_id"] = str(selected_secret_id).strip()

        now = _iso(_utc_now())
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO user_preferences (
                    user_id, preferred_model, global_system_prompt,
                    gemini_api_mode, gemini_api_service, gemini_enabled, gemini_auto_switch,
                    gemini_model, gemini_personal_proxy, gemini_selected_secret_id,
                    updated_at
                )
                VALUES (?, '', '', ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(user_id) DO UPDATE SET
                    gemini_api_mode = excluded.gemini_api_mode,
                    gemini_api_service = excluded.gemini_api_service,
                    gemini_enabled = excluded.gemini_enabled,
                    gemini_auto_switch = excluded.gemini_auto_switch,
                    gemini_model = excluded.gemini_model,
                    gemini_personal_proxy = excluded.gemini_personal_proxy,
                    gemini_selected_secret_id = excluded.gemini_selected_secret_id,
                    updated_at = excluded.updated_at
                """,
                (
                    user_id,
                    cur["api_mode"],
                    cur["api_service"],
                    1 if cur["enabled"] else 0,
                    1 if cur["auto_switch"] else 0,
                    cur["model"],
                    cur["personal_proxy"],
                    cur["selected_secret_id"],
                    now,
                ),
            )
        return cur

    def list_user_api_secrets(
        self,
        user_id: str,
        *,
        service: str | None = None,
        include_raw: bool = False,
    ) -> list[dict[str, Any]]:
        with self._connect() as conn:
            if service:
                rows = conn.execute(
                    """
                    SELECT id, user_id, service, label, api_key, is_active, created_at, updated_at
                    FROM user_api_secrets
                    WHERE user_id = ? AND service = ?
                    ORDER BY is_active DESC, created_at DESC
                    """,
                    (user_id, service.strip().lower()),
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT id, user_id, service, label, api_key, is_active, created_at, updated_at
                    FROM user_api_secrets
                    WHERE user_id = ?
                    ORDER BY service ASC, is_active DESC, created_at DESC
                    """,
                    (user_id,),
                ).fetchall()
        out: list[dict[str, Any]] = []
        for r in rows:
            raw_key = str(r["api_key"] or "")
            item: dict[str, Any] = {
                "id": r["id"],
                "service": r["service"],
                "label": r["label"] or "",
                "api_key_masked": self._mask_secret_key(raw_key),
                "is_active": bool(r["is_active"]),
                "created_at": r["created_at"],
                "updated_at": r["updated_at"],
            }
            if include_raw:
                item["api_key"] = raw_key
            out.append(item)
        return out

    def add_user_api_secret(
        self,
        user_id: str,
        *,
        service: str,
        api_key: str,
        label: str = "",
        make_active: bool = True,
    ) -> dict[str, Any]:
        clean_service = (service or "gemini").strip().lower()
        clean_key = (api_key or "").strip()
        clean_label = (label or "").strip()[:80]
        if not clean_key:
            raise ValueError("API-ключ не может быть пустым.")
        secret_id = uuid.uuid4().hex
        now = _iso(_utc_now())
        with self._connect() as conn:
            existing_count = conn.execute(
                "SELECT COUNT(*) AS c FROM user_api_secrets WHERE user_id = ? AND service = ?",
                (user_id, clean_service),
            ).fetchone()["c"]
            should_activate = bool(make_active or existing_count == 0)
            if should_activate:
                conn.execute(
                    "UPDATE user_api_secrets SET is_active = 0 WHERE user_id = ? AND service = ?",
                    (user_id, clean_service),
                )
            conn.execute(
                """
                INSERT INTO user_api_secrets (id, user_id, service, label, api_key, is_active, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    secret_id,
                    user_id,
                    clean_service,
                    clean_label,
                    clean_key,
                    1 if should_activate else 0,
                    now,
                    now,
                ),
            )
        if should_activate and clean_service == self.get_user_gemini_prefs(user_id).get("api_service", "gemini"):
            self.update_user_gemini_prefs(user_id, selected_secret_id=secret_id)
        return {
            "id": secret_id,
            "service": clean_service,
            "label": clean_label,
            "api_key_masked": self._mask_secret_key(clean_key),
            "is_active": should_activate,
            "created_at": now,
            "updated_at": now,
        }

    def set_active_user_api_secret(self, user_id: str, secret_id: str) -> dict[str, Any] | None:
        now = _iso(_utc_now())
        with self._connect() as conn:
            row = conn.execute(
                "SELECT id, service, label, api_key, created_at FROM user_api_secrets WHERE id = ? AND user_id = ?",
                (secret_id, user_id),
            ).fetchone()
            if not row:
                return None
            svc = row["service"]
            conn.execute(
                "UPDATE user_api_secrets SET is_active = 0 WHERE user_id = ? AND service = ?",
                (user_id, svc),
            )
            conn.execute(
                "UPDATE user_api_secrets SET is_active = 1, updated_at = ? WHERE id = ? AND user_id = ?",
                (now, secret_id, user_id),
            )
        if svc == self.get_user_gemini_prefs(user_id).get("api_service", "gemini"):
            self.update_user_gemini_prefs(user_id, selected_secret_id=secret_id)
        return {
            "id": row["id"],
            "service": svc,
            "label": row["label"] or "",
            "api_key_masked": self._mask_secret_key(str(row["api_key"] or "")),
            "is_active": True,
            "created_at": row["created_at"],
            "updated_at": now,
        }

    def delete_user_api_secret(self, user_id: str, secret_id: str) -> bool:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT id, service, is_active FROM user_api_secrets WHERE id = ? AND user_id = ?",
                (secret_id, user_id),
            ).fetchone()
            if not row:
                return False
            svc = row["service"]
            was_active = bool(row["is_active"])
            conn.execute(
                "DELETE FROM user_api_secrets WHERE id = ? AND user_id = ?",
                (secret_id, user_id),
            )
            new_active_id = ""
            if was_active:
                nxt = conn.execute(
                    """
                    SELECT id FROM user_api_secrets
                    WHERE user_id = ? AND service = ?
                    ORDER BY created_at DESC LIMIT 1
                    """,
                    (user_id, svc),
                ).fetchone()
                if nxt:
                    new_active_id = nxt["id"]
                    conn.execute(
                        "UPDATE user_api_secrets SET is_active = 1 WHERE id = ?",
                        (new_active_id,),
                    )
        prefs = self.get_user_gemini_prefs(user_id)
        if svc == prefs.get("api_service", "gemini"):
            if prefs.get("selected_secret_id") == secret_id or was_active:
                self.update_user_gemini_prefs(user_id, selected_secret_id=new_active_id)
        return True

    def get_active_user_api_secret(
        self,
        user_id: str,
        *,
        service: str = "gemini",
        secret_id: str = "",
    ) -> dict[str, Any] | None:
        clean_service = (service or "gemini").strip().lower()
        with self._connect() as conn:
            row = None
            if secret_id:
                row = conn.execute(
                    """
                    SELECT id, service, label, api_key, is_active, created_at, updated_at
                    FROM user_api_secrets
                    WHERE id = ? AND user_id = ? AND service = ?
                    """,
                    (secret_id, user_id, clean_service),
                ).fetchone()
            if not row:
                row = conn.execute(
                    """
                    SELECT id, service, label, api_key, is_active, created_at, updated_at
                    FROM user_api_secrets
                    WHERE user_id = ? AND service = ?
                    ORDER BY is_active DESC, created_at DESC
                    LIMIT 1
                    """,
                    (user_id, clean_service),
                ).fetchone()
        if not row:
            return None
        raw_key = str(row["api_key"] or "")
        return {
            "id": row["id"],
            "service": row["service"],
            "label": row["label"] or "",
            "api_key": raw_key,
            "api_key_masked": self._mask_secret_key(raw_key),
            "is_active": bool(row["is_active"]),
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }

    def update_user_profile(
        self,
        user_id: str,
        *,
        username: str | None = None,
        avatar_url: str | None = None,
    ) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT id, username, avatar_url, created_at FROM users WHERE id = ?",
                (user_id,),
            ).fetchone()
            if not row:
                return None
            new_username = username.strip() if username is not None else row["username"]
            new_avatar = avatar_url if avatar_url is not None else (row["avatar_url"] or "")
            try:
                conn.execute(
                    "UPDATE users SET username = ?, avatar_url = ? WHERE id = ?",
                    (new_username, new_avatar, user_id),
                )
            except sqlite3.IntegrityError as exc:
                raise ValueError("Пользователь с таким именем уже существует") from exc
            return {
                "id": row["id"],
                "username": new_username,
                "avatar_url": new_avatar,
                "created_at": row["created_at"],
            }

    def change_user_password(
        self,
        user_id: str,
        current_password: str,
        new_password: str,
    ) -> bool:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT password_hash FROM users WHERE id = ?",
                (user_id,),
            ).fetchone()
            if not row or not verify_password(current_password, row["password_hash"]):
                return False
            new_hash = hash_password(new_password)
            conn.execute(
                "UPDATE users SET password_hash = ? WHERE id = ?",
                (new_hash, user_id),
            )
            return True

    def get_user_by_email(self, email: str) -> dict[str, Any] | None:
        clean = email.strip().lower()
        with self._connect() as conn:
            row = conn.execute(
                "SELECT id, username, avatar_url, created_at FROM users WHERE username = ?",
                (clean,),
            ).fetchone()
            if not row:
                return None
            return {
                "id": row["id"],
                "username": row["username"],
                "avatar_url": row["avatar_url"] or "",
                "created_at": row["created_at"],
            }

    def set_user_password(self, user_id: str, new_password: str) -> bool:
        new_hash = hash_password(new_password)
        with self._connect() as conn:
            cur = conn.execute(
                "UPDATE users SET password_hash = ? WHERE id = ?",
                (new_hash, user_id),
            )
            return cur.rowcount > 0

    def update_user_email(self, user_id: str, new_email: str) -> dict[str, Any] | None:
        clean = new_email.strip().lower()
        with self._connect() as conn:
            row = conn.execute(
                "SELECT id, username, avatar_url, created_at FROM users WHERE id = ?",
                (user_id,),
            ).fetchone()
            if not row:
                return None
            try:
                conn.execute(
                    "UPDATE users SET username = ? WHERE id = ?",
                    (clean, user_id),
                )
            except sqlite3.IntegrityError as exc:
                raise ValueError("Эта электронная почта уже используется другим аккаунтом.") from exc
            return {
                "id": row["id"],
                "username": clean,
                "avatar_url": row["avatar_url"] or "",
                "created_at": row["created_at"],
            }

    def create_email_code(
        self,
        email: str,
        purpose: str,
        *,
        ttl_minutes: int = 10,
        user_id: str = "",
        cooldown_seconds: int = 45,
    ) -> str:
        clean_email = email.strip().lower()
        now = _utc_now()
        now_iso = _iso(now)
        expires_iso = _iso(now + timedelta(minutes=ttl_minutes))

        with self._connect() as conn:
            conn.execute("DELETE FROM email_codes WHERE expires_at < ?", (now_iso,))
            last_row = conn.execute(
                """
                SELECT created_at FROM email_codes
                WHERE email = ? AND purpose = ?
                ORDER BY created_at DESC LIMIT 1
                """,
                (clean_email, purpose),
            ).fetchone()
            if last_row:
                try:
                    last_dt = datetime.fromisoformat(last_row["created_at"])
                    elapsed = (now - last_dt).total_seconds()
                    if elapsed < cooldown_seconds:
                        wait_s = max(1, int(cooldown_seconds - elapsed))
                        raise ValueError(
                            f"Код уже отправлен. Повторная отправка доступна через {wait_s} сек."
                        )
                except ValueError as exc:
                    if "Код уже отправлен" in str(exc):
                        raise

            conn.execute(
                "DELETE FROM email_codes WHERE email = ? AND purpose = ?",
                (clean_email, purpose),
            )
            code = f"{secrets.randbelow(1000000):06d}"
            code_hash = hash_session_token(code)
            conn.execute(
                """
                INSERT INTO email_codes (id, email, purpose, code_hash, user_id, attempts, created_at, expires_at)
                VALUES (?, ?, ?, ?, ?, 0, ?, ?)
                """,
                (uuid.uuid4().hex, clean_email, purpose, code_hash, user_id, now_iso, expires_iso),
            )
            return code

    def verify_email_code(
        self,
        email: str,
        purpose: str,
        code: str,
        *,
        user_id: str = "",
        consume: bool = True,
        max_attempts: int = 5,
    ) -> tuple[bool, str]:
        clean_email = email.strip().lower()
        clean_code = "".join(ch for ch in (code or "") if ch.isdigit())
        if len(clean_code) != 6:
            return False, "Код подтверждения должен состоять из 6 цифр."

        now_iso = _iso(_utc_now())
        with self._connect() as conn:
            conn.execute("DELETE FROM email_codes WHERE expires_at < ?", (now_iso,))
            row = conn.execute(
                """
                SELECT id, code_hash, user_id, attempts, expires_at
                FROM email_codes
                WHERE email = ? AND purpose = ?
                ORDER BY created_at DESC LIMIT 1
                """,
                (clean_email, purpose),
            ).fetchone()
            if not row:
                return False, "Код не найден или истёк. Запросите новый код."
            if user_id and row["user_id"] and row["user_id"] != user_id:
                return False, "Код не соответствует текущему аккаунту."
            if row["expires_at"] < now_iso:
                conn.execute("DELETE FROM email_codes WHERE id = ?", (row["id"],))
                return False, "Срок действия кода истёк. Запросите новый код."

            expected_hash = hash_session_token(clean_code)
            if expected_hash != row["code_hash"]:
                next_attempts = int(row["attempts"] or 0) + 1
                if next_attempts >= max_attempts:
                    conn.execute("DELETE FROM email_codes WHERE id = ?", (row["id"],))
                    return False, "Превышено число попыток. Запросите новый код."
                conn.execute(
                    "UPDATE email_codes SET attempts = ? WHERE id = ?",
                    (next_attempts, row["id"]),
                )
                return False, "Неверный код подтверждения."

            if consume:
                conn.execute("DELETE FROM email_codes WHERE id = ?", (row["id"],))
            return True, ""

    def delete_email_code(self, email: str, purpose: str) -> None:
        with self._connect() as conn:
            conn.execute(
                "DELETE FROM email_codes WHERE email = ? AND purpose = ?",
                (email.strip().lower(), purpose),
            )
