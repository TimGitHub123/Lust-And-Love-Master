from __future__ import annotations

import json
import re
import secrets
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Generator

from .repos import ChatsRepoMixin, StructuresRepoMixin, UsersRepoMixin, WorldGraphRepoMixin


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(dt: datetime) -> str:
    return dt.isoformat()


CURRENT_LEGAL_VERSION = "1.0"


class ChatDatabase(UsersRepoMixin, ChatsRepoMixin, WorldGraphRepoMixin, StructuresRepoMixin):
    def __init__(self, db_path: Path) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.init_db()

    @contextmanager
    def _connect(self) -> Generator[sqlite3.Connection, None, None]:
        conn = sqlite3.connect(self.db_path, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()

    def init_db(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS users (
                    id TEXT PRIMARY KEY,
                    username TEXT NOT NULL UNIQUE COLLATE NOCASE,
                    password_hash TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS sessions (
                    token_hash TEXT PRIMARY KEY,
                    user_id TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    expires_at TEXT NOT NULL,
                    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS chats (
                    id TEXT PRIMARY KEY,
                    user_id TEXT NOT NULL,
                    title TEXT NOT NULL,
                    system_prompt TEXT NOT NULL,
                    story_mode INTEGER NOT NULL DEFAULT 0,
                    world_setting TEXT NOT NULL DEFAULT '',
                    protagonist_profile TEXT NOT NULL DEFAULT '',
                    story_summary TEXT NOT NULL DEFAULT '',
                    summarized_until_msg_id INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS messages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    chat_id TEXT NOT NULL,
                    role TEXT NOT NULL CHECK (role IN ('system', 'user', 'assistant')),
                    content TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (chat_id) REFERENCES chats(id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS characters (
                    id TEXT PRIMARY KEY,
                    chat_id TEXT NOT NULL,
                    name TEXT NOT NULL,
                    role TEXT NOT NULL DEFAULT '',
                    mood TEXT NOT NULL DEFAULT '',
                    relationship INTEGER NOT NULL DEFAULT 50,
                    relationship_label TEXT NOT NULL DEFAULT 'Нейтрально',
                    last_delta INTEGER NOT NULL DEFAULT 0,
                    tag TEXT NOT NULL DEFAULT 'other',
                    traits_json TEXT NOT NULL DEFAULT '[]',
                    notes TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    FOREIGN KEY (chat_id) REFERENCES chats(id) ON DELETE CASCADE
                );

                CREATE INDEX IF NOT EXISTS idx_chats_user_updated
                    ON chats(user_id, updated_at DESC);

                CREATE INDEX IF NOT EXISTS idx_messages_chat_id
                    ON messages(chat_id, id);

                CREATE INDEX IF NOT EXISTS idx_characters_chat_id
                    ON characters(chat_id, created_at ASC);

                CREATE TABLE IF NOT EXISTS model_profiles (
                    model_key TEXT PRIMARY KEY,
                    launch_args TEXT NOT NULL DEFAULT '',
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS app_state (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS user_preferences (
                    user_id TEXT PRIMARY KEY,
                    preferred_model TEXT NOT NULL DEFAULT '',
                    updated_at TEXT NOT NULL,
                    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS user_api_secrets (
                    id TEXT PRIMARY KEY,
                    user_id TEXT NOT NULL,
                    service TEXT NOT NULL DEFAULT 'gemini',
                    label TEXT NOT NULL DEFAULT '',
                    api_key TEXT NOT NULL,
                    is_active INTEGER NOT NULL DEFAULT 1,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
                );

                CREATE INDEX IF NOT EXISTS idx_user_api_secrets_user
                    ON user_api_secrets(user_id, service, is_active, created_at DESC);

                CREATE INDEX IF NOT EXISTS idx_sessions_expires
                    ON sessions(expires_at);

                CREATE TABLE IF NOT EXISTS email_codes (
                    id TEXT PRIMARY KEY,
                    email TEXT NOT NULL COLLATE NOCASE,
                    purpose TEXT NOT NULL,
                    code_hash TEXT NOT NULL,
                    user_id TEXT NOT NULL DEFAULT '',
                    attempts INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL,
                    expires_at TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_email_codes_lookup
                    ON email_codes(email, purpose, created_at DESC);

                CREATE TABLE IF NOT EXISTS character_edges (
                    id TEXT PRIMARY KEY,
                    chat_id TEXT NOT NULL,
                    source_name TEXT NOT NULL,
                    target_name TEXT NOT NULL,
                    weight INTEGER NOT NULL DEFAULT 50,
                    relation_label TEXT NOT NULL DEFAULT '',
                    notes TEXT NOT NULL DEFAULT '',
                    updated_at TEXT NOT NULL,
                    FOREIGN KEY (chat_id) REFERENCES chats(id) ON DELETE CASCADE
                );

                CREATE INDEX IF NOT EXISTS idx_char_edges_chat_id
                    ON character_edges(chat_id);

                CREATE TABLE IF NOT EXISTS story_locations (
                    id TEXT PRIMARY KEY,
                    chat_id TEXT NOT NULL,
                    name TEXT NOT NULL,
                    description TEXT NOT NULL DEFAULT '',
                    atmosphere TEXT NOT NULL DEFAULT '',
                    updated_at TEXT NOT NULL,
                    FOREIGN KEY (chat_id) REFERENCES chats(id) ON DELETE CASCADE
                );

                CREATE INDEX IF NOT EXISTS idx_story_locations_chat_id
                    ON story_locations(chat_id);

                CREATE TABLE IF NOT EXISTS story_location_edges (
                    id TEXT PRIMARY KEY,
                    chat_id TEXT NOT NULL,
                    from_location TEXT NOT NULL,
                    to_location TEXT NOT NULL,
                    travel_note TEXT NOT NULL DEFAULT '',
                    updated_at TEXT NOT NULL,
                    FOREIGN KEY (chat_id) REFERENCES chats(id) ON DELETE CASCADE
                );

                CREATE INDEX IF NOT EXISTS idx_story_loc_edges_chat_id
                    ON story_location_edges(chat_id);

                CREATE TABLE IF NOT EXISTS story_clocks (
                    chat_id TEXT PRIMARY KEY,
                    day_number INTEGER NOT NULL DEFAULT 1,
                    weekday TEXT NOT NULL DEFAULT '',
                    time_of_day TEXT NOT NULL DEFAULT 'день',
                    exact_time TEXT NOT NULL DEFAULT '',
                    weather TEXT NOT NULL DEFAULT '',
                    season TEXT NOT NULL DEFAULT '',
                    updated_at TEXT NOT NULL,
                    FOREIGN KEY (chat_id) REFERENCES chats(id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS story_secrets (
                    id TEXT PRIMARY KEY,
                    chat_id TEXT NOT NULL,
                    fact TEXT NOT NULL,
                    known_by_json TEXT NOT NULL DEFAULT '[]',
                    hidden_from_json TEXT NOT NULL DEFAULT '[]',
                    updated_at TEXT NOT NULL,
                    FOREIGN KEY (chat_id) REFERENCES chats(id) ON DELETE CASCADE
                );

                CREATE INDEX IF NOT EXISTS idx_story_secrets_chat_id
                    ON story_secrets(chat_id);

                CREATE TABLE IF NOT EXISTS story_plot_threads (
                    id TEXT PRIMARY KEY,
                    chat_id TEXT NOT NULL,
                    title TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'active',
                    deadline_day TEXT NOT NULL DEFAULT '',
                    involved_json TEXT NOT NULL DEFAULT '[]',
                    next_beat TEXT NOT NULL DEFAULT '',
                    updated_at TEXT NOT NULL,
                    FOREIGN KEY (chat_id) REFERENCES chats(id) ON DELETE CASCADE
                );

                CREATE INDEX IF NOT EXISTS idx_story_threads_chat_id
                    ON story_plot_threads(chat_id);

                CREATE TABLE IF NOT EXISTS story_items (
                    id TEXT PRIMARY KEY,
                    chat_id TEXT NOT NULL,
                    name TEXT NOT NULL,
                    owner_type TEXT NOT NULL DEFAULT 'character',
                    owner_name TEXT NOT NULL DEFAULT '',
                    state TEXT NOT NULL DEFAULT '',
                    significance TEXT NOT NULL DEFAULT '',
                    updated_at TEXT NOT NULL,
                    FOREIGN KEY (chat_id) REFERENCES chats(id) ON DELETE CASCADE
                );

                CREATE INDEX IF NOT EXISTS idx_story_items_chat_id
                    ON story_items(chat_id);

                CREATE TABLE IF NOT EXISTS story_episodes (
                    id TEXT PRIMARY KEY,
                    chat_id TEXT NOT NULL,
                    day_number INTEGER NOT NULL DEFAULT 1,
                    location_name TEXT NOT NULL DEFAULT '',
                    participants_json TEXT NOT NULL DEFAULT '[]',
                    tags_json TEXT NOT NULL DEFAULT '[]',
                    summary TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (chat_id) REFERENCES chats(id) ON DELETE CASCADE
                );

                CREATE INDEX IF NOT EXISTS idx_story_episodes_chat_id
                    ON story_episodes(chat_id);

                CREATE TABLE IF NOT EXISTS story_snapshots (
                    id TEXT PRIMARY KEY,
                    chat_id TEXT NOT NULL,
                    message_id INTEGER NOT NULL DEFAULT 0,
                    label TEXT NOT NULL DEFAULT '',
                    snapshot_json TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (chat_id) REFERENCES chats(id) ON DELETE CASCADE
                );

                CREATE INDEX IF NOT EXISTS idx_story_snapshots_chat_id
                    ON story_snapshots(chat_id);

                CREATE TABLE IF NOT EXISTS structure_types (
                    id TEXT PRIMARY KEY,
                    type_key TEXT UNIQUE NOT NULL,
                    name TEXT NOT NULL,
                    category TEXT NOT NULL DEFAULT 'general',
                    description TEXT NOT NULL DEFAULT '',
                    fixed_traits_json TEXT NOT NULL DEFAULT '{}',
                    default_zones_json TEXT NOT NULL DEFAULT '[]',
                    default_edges_json TEXT NOT NULL DEFAULT '[]',
                    is_builtin INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS story_structures (
                    id TEXT PRIMARY KEY,
                    chat_id TEXT NOT NULL,
                    location_name TEXT NOT NULL DEFAULT '',
                    name TEXT NOT NULL,
                    type_key TEXT NOT NULL DEFAULT '',
                    type_name TEXT NOT NULL DEFAULT '',
                    description TEXT NOT NULL DEFAULT '',
                    properties_json TEXT NOT NULL DEFAULT '{}',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    FOREIGN KEY (chat_id) REFERENCES chats (id) ON DELETE CASCADE
                );

                CREATE INDEX IF NOT EXISTS idx_story_structures_chat_id
                    ON story_structures (chat_id, location_name);

                CREATE TABLE IF NOT EXISTS story_structure_zones (
                    id TEXT PRIMARY KEY,
                    chat_id TEXT NOT NULL,
                    structure_id TEXT NOT NULL,
                    name TEXT NOT NULL,
                    floor TEXT NOT NULL DEFAULT '',
                    description TEXT NOT NULL DEFAULT '',
                    features TEXT NOT NULL DEFAULT '',
                    pos_x REAL,
                    pos_y REAL,
                    FOREIGN KEY (structure_id) REFERENCES story_structures (id) ON DELETE CASCADE
                );

                CREATE INDEX IF NOT EXISTS idx_story_structure_zones_struct
                    ON story_structure_zones (structure_id);

                CREATE TABLE IF NOT EXISTS story_structure_zone_edges (
                    id TEXT PRIMARY KEY,
                    chat_id TEXT NOT NULL,
                    structure_id TEXT NOT NULL,
                    from_zone TEXT NOT NULL,
                    to_zone TEXT NOT NULL,
                    connection_type TEXT NOT NULL DEFAULT 'проход',
                    is_locked INTEGER NOT NULL DEFAULT 0,
                    is_one_way INTEGER NOT NULL DEFAULT 0,
                    note TEXT NOT NULL DEFAULT '',
                    FOREIGN KEY (structure_id) REFERENCES story_structures (id) ON DELETE CASCADE
                );

                CREATE INDEX IF NOT EXISTS idx_story_structure_edges_struct
                    ON story_structure_zone_edges (structure_id);
                """
            )
            # Автоматическая миграция существующей БД без потери данных
            cols = {
                row["name"]
                for row in conn.execute("PRAGMA table_info(chats)").fetchall()
            }
            migrations = [
                ("story_mode", "INTEGER NOT NULL DEFAULT 0"),
                ("world_setting", "TEXT NOT NULL DEFAULT ''"),
                ("protagonist_profile", "TEXT NOT NULL DEFAULT ''"),
                ("story_summary", "TEXT NOT NULL DEFAULT ''"),
                ("current_scene", "TEXT NOT NULL DEFAULT ''"),
                ("protagonist_orientation", "TEXT NOT NULL DEFAULT 'men'"),
                ("summarized_until_msg_id", "INTEGER NOT NULL DEFAULT 0"),
                ("enable_thinking", "INTEGER NOT NULL DEFAULT 0"),
                ("story_tracker", "INTEGER NOT NULL DEFAULT 1"),
                ("temperature", "REAL"),
                ("max_tokens", "INTEGER"),
                ("turn_frequency", "TEXT NOT NULL DEFAULT 'auto'"),
                ("story_engine_mode", "TEXT NOT NULL DEFAULT 'local_director'"),
                ("auto_illustrate", "INTEGER NOT NULL DEFAULT 1"),
            ]
            for col_name, col_def in migrations:
                if col_name not in cols:
                    conn.execute(f"ALTER TABLE chats ADD COLUMN {col_name} {col_def}")

            msg_cols = {
                row["name"]
                for row in conn.execute("PRAGMA table_info(messages)").fetchall()
            }
            if "message_type" not in msg_cols:
                conn.execute("ALTER TABLE messages ADD COLUMN message_type TEXT NOT NULL DEFAULT 'normal'")
            if "image_url" not in msg_cols:
                conn.execute("ALTER TABLE messages ADD COLUMN image_url TEXT NOT NULL DEFAULT ''")
            if "image_prompt" not in msg_cols:
                conn.execute("ALTER TABLE messages ADD COLUMN image_prompt TEXT NOT NULL DEFAULT ''")
            if "video_url" not in msg_cols:
                conn.execute("ALTER TABLE messages ADD COLUMN video_url TEXT NOT NULL DEFAULT ''")
            if "video_prompt" not in msg_cols:
                conn.execute("ALTER TABLE messages ADD COLUMN video_prompt TEXT NOT NULL DEFAULT ''")
            if "model_name" not in msg_cols:
                conn.execute("ALTER TABLE messages ADD COLUMN model_name TEXT NOT NULL DEFAULT ''")

            char_cols = {
                row["name"]
                for row in conn.execute("PRAGMA table_info(characters)").fetchall()
            }
            if "tag" not in char_cols:
                conn.execute("ALTER TABLE characters ADD COLUMN tag TEXT NOT NULL DEFAULT 'other'")
            char_extra_migrations = [
                ("is_alive", "INTEGER NOT NULL DEFAULT 1"),
                ("location_name", "TEXT NOT NULL DEFAULT ''"),
                ("appearance", "TEXT NOT NULL DEFAULT ''"),
                ("outfit", "TEXT NOT NULL DEFAULT ''"),
                ("hairstyle", "TEXT NOT NULL DEFAULT ''"),
                ("physical_state", "TEXT NOT NULL DEFAULT ''"),
                ("structure_name", "TEXT NOT NULL DEFAULT ''"),
                ("zone_name", "TEXT NOT NULL DEFAULT ''"),
            ]
            for col_name, col_def in char_extra_migrations:
                if col_name not in char_cols:
                    conn.execute(f"ALTER TABLE characters ADD COLUMN {col_name} {col_def}")

            pref_cols = {
                row["name"]
                for row in conn.execute("PRAGMA table_info(user_preferences)").fetchall()
            }
            if "global_system_prompt" not in pref_cols:
                conn.execute("ALTER TABLE user_preferences ADD COLUMN global_system_prompt TEXT NOT NULL DEFAULT ''")
            pref_api_migrations = [
                ("gemini_api_mode", "TEXT NOT NULL DEFAULT 'server'"),
                ("gemini_api_service", "TEXT NOT NULL DEFAULT 'gemini'"),
                ("gemini_enabled", "INTEGER NOT NULL DEFAULT 1"),
                ("gemini_auto_switch", "INTEGER NOT NULL DEFAULT 1"),
                ("gemini_model", "TEXT NOT NULL DEFAULT ''"),
                ("gemini_personal_proxy", "TEXT NOT NULL DEFAULT ''"),
                ("gemini_selected_secret_id", "TEXT NOT NULL DEFAULT ''"),
            ]
            for col_name, col_def in pref_api_migrations:
                if col_name not in pref_cols:
                    conn.execute(f"ALTER TABLE user_preferences ADD COLUMN {col_name} {col_def}")

            user_cols = {
                row["name"]
                for row in conn.execute("PRAGMA table_info(users)").fetchall()
            }
            if "avatar_url" not in user_cols:
                conn.execute("ALTER TABLE users ADD COLUMN avatar_url TEXT NOT NULL DEFAULT ''")
            if "legal_accepted_version" not in user_cols:
                conn.execute("ALTER TABLE users ADD COLUMN legal_accepted_version TEXT NOT NULL DEFAULT ''")
            if "legal_accepted_at" not in user_cols:
                conn.execute("ALTER TABLE users ADD COLUMN legal_accepted_at TEXT NOT NULL DEFAULT ''")

            self._seed_builtin_structure_types(conn)

