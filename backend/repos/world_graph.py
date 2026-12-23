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


def _fold_name(value: str | None) -> str:
    return (value or "").strip().casefold()


class WorldGraphRepoMixin:
    # ---------- Story Characters, Attributes & World Graph ----------

    @staticmethod
    def _row_to_character(row: sqlite3.Row) -> dict[str, Any]:
        d = dict(row)
        try:
            d["traits"] = json.loads(d.pop("traits_json", "[]") or "[]")
        except json.JSONDecodeError:
            d["traits"] = []
        d["tag"] = (d.get("tag") or "other").strip() or "other"
        d["is_alive"] = bool(d.get("is_alive", 1))
        d["location_name"] = (d.get("location_name") or "").strip()
        d["appearance"] = (d.get("appearance") or "").strip()
        d["outfit"] = (d.get("outfit") or "").strip()
        d["hairstyle"] = (d.get("hairstyle") or "").strip()
        d["physical_state"] = (d.get("physical_state") or "").strip()
        d["structure_name"] = (d.get("structure_name") or "").strip()
        d["zone_name"] = (d.get("zone_name") or "").strip()
        return d

    def list_characters(self, chat_id: str) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT
                    id, chat_id, name, role, mood, relationship,
                    relationship_label, last_delta, tag, traits_json, notes,
                    is_alive, location_name, appearance, outfit, hairstyle, physical_state,
                    structure_name, zone_name, created_at, updated_at
                FROM characters
                WHERE chat_id = ?
                ORDER BY
                    CASE WHEN tag = 'protagonist' THEN 0 ELSE 1 END,
                    CASE WHEN is_alive = 1 THEN 0 ELSE 1 END,
                    created_at ASC
                """,
                (chat_id,),
            ).fetchall()
            return [self._row_to_character(row) for row in rows]

    def upsert_character(
        self,
        chat_id: str,
        *,
        name: str,
        role: str = "",
        mood: str = "",
        relationship: int = 50,
        relationship_label: str = "Нейтрально",
        tag: str | None = None,
        traits: list[str] | None = None,
        notes: str = "",
        is_alive: bool | None = None,
        location_name: str = "",
        appearance: str = "",
        outfit: str = "",
        hairstyle: str = "",
        physical_state: str = "",
        structure_name: str = "",
        zone_name: str = "",
    ) -> dict[str, Any]:
        clean_name = name.strip()
        rel = max(0, min(100, int(relationship)))
        traits_list = [t.strip() for t in (traits or []) if t.strip()][:6]
        now = _iso(_utc_now())

        with self._connect() as conn:
            target_fold = clean_name.casefold()
            existing = next(
                (
                    r
                    for r in conn.execute(
                        "SELECT * FROM characters WHERE chat_id = ?",
                        (chat_id,),
                    ).fetchall()
                    if (r["name"] or "").strip().casefold() == target_fold
                ),
                None,
            )

            if existing:
                old_rel = int(existing["relationship"])
                delta = rel - old_rel
                final_role = role.strip() or existing["role"]
                final_mood = mood.strip() or existing["mood"]
                final_notes = notes.strip() or existing["notes"]
                final_traits = traits_list if traits_list else json.loads(existing["traits_json"] or "[]")
                existing_tag = (existing["tag"] or "other").strip() or "other"
                if existing_tag == "protagonist":
                    final_tag = "protagonist"
                elif tag and tag.strip():
                    final_tag = tag.strip()
                else:
                    final_tag = existing_tag

                final_alive = int(bool(is_alive)) if is_alive is not None else int(existing["is_alive"])
                if final_tag == "protagonist":
                    final_alive = 1
                final_loc = location_name.strip() or (existing["location_name"] or "")
                final_app = appearance.strip() or (existing["appearance"] or "")
                final_outfit = outfit.strip() or (existing["outfit"] or "")
                final_hair = hairstyle.strip() or (existing["hairstyle"] or "")
                final_phys = physical_state.strip() or (existing["physical_state"] or "")
                old_loc_fold = (existing["location_name"] or "").strip().casefold()
                new_loc_fold = final_loc.strip().casefold()
                if structure_name.strip():
                    final_struct = structure_name.strip()
                elif old_loc_fold and new_loc_fold and old_loc_fold != new_loc_fold:
                    final_struct = ""
                else:
                    final_struct = existing["structure_name"] or ""
                if zone_name.strip():
                    final_zone = zone_name.strip()
                elif old_loc_fold and new_loc_fold and old_loc_fold != new_loc_fold:
                    final_zone = ""
                else:
                    final_zone = existing["zone_name"] or ""

                conn.execute(
                    """
                    UPDATE characters
                    SET role = ?, mood = ?, relationship = ?, relationship_label = ?,
                        last_delta = ?, tag = ?, traits_json = ?, notes = ?,
                        is_alive = ?, location_name = ?, appearance = ?, outfit = ?,
                        hairstyle = ?, physical_state = ?, structure_name = ?, zone_name = ?, updated_at = ?
                    WHERE id = ?
                    """,
                    (
                        final_role,
                        final_mood,
                        rel,
                        relationship_label,
                        delta,
                        final_tag,
                        json.dumps(final_traits, ensure_ascii=False),
                        final_notes,
                        final_alive,
                        final_loc[:120],
                        final_app[:240],
                        final_outfit[:240],
                        final_hair[:140],
                        final_phys[:180],
                        final_struct[:120],
                        final_zone[:120],
                        now,
                        existing["id"],
                    ),
                )
                row = conn.execute(
                    "SELECT * FROM characters WHERE id = ?", (existing["id"],)
                ).fetchone()
                return self._row_to_character(row)

            char_id = uuid.uuid4().hex
            final_tag = (tag or "other").strip() or "other"
            final_alive = 1 if (is_alive is None or final_tag == "protagonist") else int(bool(is_alive))
            conn.execute(
                """
                INSERT INTO characters (
                    id, chat_id, name, role, mood, relationship,
                    relationship_label, last_delta, tag, traits_json, notes,
                    is_alive, location_name, appearance, outfit, hairstyle, physical_state,
                    structure_name, zone_name, created_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, 0, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    char_id,
                    chat_id,
                    clean_name,
                    role.strip(),
                    mood.strip(),
                    rel,
                    relationship_label,
                    final_tag,
                    json.dumps(traits_list, ensure_ascii=False),
                    notes.strip(),
                    final_alive,
                    location_name.strip()[:120],
                    appearance.strip()[:240],
                    outfit.strip()[:240],
                    hairstyle.strip()[:140],
                    physical_state.strip()[:180],
                    structure_name.strip()[:120],
                    zone_name.strip()[:120],
                    now,
                    now,
                ),
            )
            row = conn.execute("SELECT * FROM characters WHERE id = ?", (char_id,)).fetchone()
            return self._row_to_character(row)

    def update_character(
        self,
        chat_id: str,
        character_id: str,
        *,
        name: str | None = None,
        role: str | None = None,
        mood: str | None = None,
        relationship: int | None = None,
        relationship_label: str | None = None,
        tag: str | None = None,
        traits: list[str] | None = None,
        notes: str | None = None,
        is_alive: bool | None = None,
        location_name: str | None = None,
        appearance: str | None = None,
        outfit: str | None = None,
        hairstyle: str | None = None,
        physical_state: str | None = None,
        structure_name: str | None = None,
        zone_name: str | None = None,
    ) -> dict[str, Any] | None:
        with self._connect() as conn:
            existing = conn.execute(
                "SELECT * FROM characters WHERE id = ? AND chat_id = ?",
                (character_id, chat_id),
            ).fetchone()
            if not existing:
                return None

            old_rel = int(existing["relationship"])
            new_rel = max(0, min(100, int(relationship))) if relationship is not None else old_rel
            delta = (new_rel - old_rel) if relationship is not None else int(existing["last_delta"])
            new_name = name.strip() if name is not None and name.strip() else existing["name"]
            new_role = role.strip() if role is not None else existing["role"]
            new_mood = mood.strip() if mood is not None else existing["mood"]
            new_label = relationship_label if relationship_label is not None else existing["relationship_label"]
            new_traits = (
                json.dumps([t.strip() for t in traits if t.strip()][:6], ensure_ascii=False)
                if traits is not None
                else existing["traits_json"]
            )
            new_tag = (tag.strip() if tag is not None and tag.strip() else (existing["tag"] or "other"))
            new_notes = notes.strip() if notes is not None else existing["notes"]
            new_alive = int(bool(is_alive)) if is_alive is not None else int(existing["is_alive"])
            if new_tag == "protagonist":
                new_alive = 1
            new_loc = location_name.strip()[:120] if location_name is not None else (existing["location_name"] or "")
            new_app = appearance.strip()[:240] if appearance is not None else (existing["appearance"] or "")
            new_outfit = outfit.strip()[:240] if outfit is not None else (existing["outfit"] or "")
            new_hair = hairstyle.strip()[:140] if hairstyle is not None else (existing["hairstyle"] or "")
            new_phys = physical_state.strip()[:180] if physical_state is not None else (existing["physical_state"] or "")
            new_struct = structure_name.strip()[:120] if structure_name is not None else (existing["structure_name"] or "")
            new_zone = zone_name.strip()[:120] if zone_name is not None else (existing["zone_name"] or "")
            now = _iso(_utc_now())

            conn.execute(
                """
                UPDATE characters
                SET name = ?, role = ?, mood = ?, relationship = ?,
                    relationship_label = ?, last_delta = ?, tag = ?, traits_json = ?,
                    notes = ?, is_alive = ?, location_name = ?, appearance = ?,
                    outfit = ?, hairstyle = ?, physical_state = ?, structure_name = ?,
                    zone_name = ?, updated_at = ?
                WHERE id = ? AND chat_id = ?
                """,
                (
                    new_name,
                    new_role,
                    new_mood,
                    new_rel,
                    new_label,
                    delta,
                    new_tag,
                    new_traits,
                    new_notes,
                    new_alive,
                    new_loc,
                    new_app,
                    new_outfit,
                    new_hair,
                    new_phys,
                    new_struct,
                    new_zone,
                    now,
                    character_id,
                    chat_id,
                ),
            )
            row = conn.execute("SELECT * FROM characters WHERE id = ?", (character_id,)).fetchone()
            return self._row_to_character(row) if row else None

    def delete_character(self, chat_id: str, character_id: str) -> bool:
        with self._connect() as conn:
            cur = conn.execute(
                "DELETE FROM characters WHERE id = ? AND chat_id = ?",
                (character_id, chat_id),
            )
            return cur.rowcount > 0

    # ---------- Character Relationship Graph Edges ----------

    def list_character_edges(self, chat_id: str) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT id, chat_id, source_name, target_name, weight, relation_label, notes, updated_at
                FROM character_edges
                WHERE chat_id = ?
                ORDER BY updated_at DESC
                """,
                (chat_id,),
            ).fetchall()
            return [dict(r) for r in rows]

    def upsert_character_edge(
        self,
        chat_id: str,
        *,
        source_name: str,
        target_name: str,
        weight: int = 50,
        relation_label: str = "",
        notes: str = "",
    ) -> dict[str, Any] | None:
        a = source_name.strip()[:60]
        b = target_name.strip()[:60]
        if not a or not b or a.casefold() == b.casefold():
            return None
        # Канонизируем неориентированную пару (a, b) по регистронезависимому порядку
        if a.casefold() > b.casefold():
            a, b = b, a
        w = max(0, min(100, int(weight)))
        now = _iso(_utc_now())

        with self._connect() as conn:
            # Защита: в character_edges допускаются только реальные персонажи (не локации и не структуры)
            char_rows = conn.execute(
                "SELECT name FROM characters WHERE chat_id = ?",
                (chat_id,),
            ).fetchall()
            char_cf = {(r["name"] or "").strip().casefold() for r in char_rows if (r["name"] or "").strip()}
            loc_rows = conn.execute(
                "SELECT name FROM story_locations WHERE chat_id = ?",
                (chat_id,),
            ).fetchall()
            st_rows = conn.execute(
                "SELECT name FROM story_structures WHERE chat_id = ?",
                (chat_id,),
            ).fetchall()
            place_cf = {
                (r["name"] or "").strip().casefold()
                for r in (*loc_rows, *st_rows)
                if (r["name"] or "").strip()
            }
            if char_cf and (a.casefold() not in char_cf or b.casefold() not in char_cf):
                return None
            if (a.casefold() in place_cf and a.casefold() not in char_cf) or (
                b.casefold() in place_cf and b.casefold() not in char_cf
            ):
                return None
            existing = next(
                (
                    r
                    for r in conn.execute(
                        "SELECT * FROM character_edges WHERE chat_id = ?",
                        (chat_id,),
                    ).fetchall()
                    if (r["source_name"].casefold(), r["target_name"].casefold())
                    == (a.casefold(), b.casefold())
                ),
                None,
            )
            if existing:
                final_label = relation_label.strip()[:60] or existing["relation_label"]
                final_notes = notes.strip()[:240] or existing["notes"]
                conn.execute(
                    """
                    UPDATE character_edges
                    SET source_name = ?, target_name = ?, weight = ?, relation_label = ?, notes = ?, updated_at = ?
                    WHERE id = ?
                    """,
                    (a, b, w, final_label, final_notes, now, existing["id"]),
                )
                row = conn.execute("SELECT * FROM character_edges WHERE id = ?", (existing["id"],)).fetchone()
                return dict(row)

            edge_id = uuid.uuid4().hex
            conn.execute(
                """
                INSERT INTO character_edges (id, chat_id, source_name, target_name, weight, relation_label, notes, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (edge_id, chat_id, a, b, w, relation_label.strip()[:60], notes.strip()[:240], now),
            )
            row = conn.execute("SELECT * FROM character_edges WHERE id = ?", (edge_id,)).fetchone()
            return dict(row)

    def delete_character_edge(self, chat_id: str, edge_id: str) -> bool:
        with self._connect() as conn:
            cur = conn.execute(
                "DELETE FROM character_edges WHERE id = ? AND chat_id = ?",
                (edge_id, chat_id),
            )
            return cur.rowcount > 0

    # ---------- Story Locations Graph ----------

    def list_locations(self, chat_id: str) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT id, chat_id, name, description, atmosphere, updated_at
                FROM story_locations
                WHERE chat_id = ?
                ORDER BY updated_at ASC
                """,
                (chat_id,),
            ).fetchall()
            return [dict(r) for r in rows]

    def upsert_location(
        self,
        chat_id: str,
        *,
        name: str,
        description: str = "",
        atmosphere: str = "",
    ) -> dict[str, Any] | None:
        clean = name.strip()[:120]
        if not clean:
            return None
        now = _iso(_utc_now())
        with self._connect() as conn:
            existing = next(
                (
                    r
                    for r in conn.execute(
                        "SELECT * FROM story_locations WHERE chat_id = ?",
                        (chat_id,),
                    ).fetchall()
                    if r["name"].strip().casefold() == clean.casefold()
                ),
                None,
            )
            if existing:
                final_desc = description.strip()[:320] or existing["description"]
                final_atm = atmosphere.strip()[:120] or existing["atmosphere"]
                conn.execute(
                    """
                    UPDATE story_locations
                    SET name = ?, description = ?, atmosphere = ?, updated_at = ?
                    WHERE id = ?
                    """,
                    (clean, final_desc, final_atm, now, existing["id"]),
                )
                row = conn.execute("SELECT * FROM story_locations WHERE id = ?", (existing["id"],)).fetchone()
                return dict(row)

            loc_id = uuid.uuid4().hex
            conn.execute(
                """
                INSERT INTO story_locations (id, chat_id, name, description, atmosphere, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (loc_id, chat_id, clean, description.strip()[:320], atmosphere.strip()[:120], now),
            )
            row = conn.execute("SELECT * FROM story_locations WHERE id = ?", (loc_id,)).fetchone()
            return dict(row)

    def update_location(
        self, chat_id: str, location_id: str, *, name: str, description: str, atmosphere: str
    ) -> dict[str, Any] | None:
        """Изменяет локацию и ссылки на её имя в одной транзакции."""
        clean = name.strip()[:120]
        if not clean:
            raise ValueError("Название локации не может быть пустым.")
        now = _iso(_utc_now())
        with self._connect() as conn:
            # SQLite LOWER() без ICU не меняет регистр кириллицы.
            conn.create_function("fold_name", 1, _fold_name)
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute(
                "SELECT name FROM story_locations WHERE id = ? AND chat_id = ?",
                (location_id, chat_id),
            ).fetchone()
            if not row:
                return None
            if row["name"] != clean:
                duplicate = conn.execute(
                    "SELECT 1 FROM story_locations WHERE chat_id = ? AND id != ? AND fold_name(name) = ?",
                    (chat_id, location_id, clean.casefold()),
                ).fetchone()
                if duplicate:
                    raise ValueError("Локация с таким названием уже существует.")
                old = _fold_name(row["name"])
                edges = conn.execute(
                    "SELECT id, from_location, to_location FROM story_location_edges "
                    "WHERE chat_id = ? AND (fold_name(from_location) = ? OR fold_name(to_location) = ?)",
                    (chat_id, old, old),
                ).fetchall()
                for edge in edges:
                    # upsert_location_edge хранит неориентированную пару в алфавитном порядке.
                    a, b = sorted(
                        (clean if _fold_name(n) == old else n for n in (edge["from_location"], edge["to_location"])),
                        key=_fold_name,
                    )
                    conn.execute(
                        "UPDATE story_location_edges SET from_location = ?, to_location = ?, updated_at = ? "
                        "WHERE chat_id = ? AND id = ?",
                        (a, b, now, chat_id, edge["id"]),
                    )
                for table in ("characters", "story_structures", "story_episodes"):
                    conn.execute(
                        f"UPDATE {table} SET location_name = ? WHERE chat_id = ? AND fold_name(location_name) = ?",
                        (clean, chat_id, old),
                    )
                conn.execute(
                    "UPDATE story_items SET owner_name = ? "
                    "WHERE chat_id = ? AND owner_type = 'location' AND fold_name(owner_name) = ?",
                    (clean, chat_id, old),
                )
            conn.execute(
                "UPDATE story_locations SET name = ?, description = ?, atmosphere = ?, updated_at = ? "
                "WHERE id = ? AND chat_id = ?",
                (clean, description.strip()[:320], atmosphere.strip()[:120], now, location_id, chat_id),
            )
            return dict(conn.execute("SELECT * FROM story_locations WHERE id = ?", (location_id,)).fetchone())

    def delete_location(self, chat_id: str, location_id: str) -> bool:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT name FROM story_locations WHERE id = ? AND chat_id = ?",
                (location_id, chat_id),
            ).fetchone()
            if not row:
                return False
            conn.create_function("fold_name", 1, _fold_name)
            loc_name = _fold_name(row["name"])
            conn.execute(
                "DELETE FROM story_location_edges WHERE chat_id = ? AND (fold_name(from_location) = ? OR fold_name(to_location) = ?)",
                (chat_id, loc_name, loc_name),
            )
            cur = conn.execute(
                "DELETE FROM story_locations WHERE id = ? AND chat_id = ?",
                (location_id, chat_id),
            )
            return cur.rowcount > 0

    def list_location_edges(self, chat_id: str) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT id, chat_id, from_location, to_location, travel_note, updated_at
                FROM story_location_edges
                WHERE chat_id = ?
                ORDER BY updated_at ASC
                """,
                (chat_id,),
            ).fetchall()
            return [dict(r) for r in rows]

    def upsert_location_edge(
        self,
        chat_id: str,
        *,
        from_location: str,
        to_location: str,
        travel_note: str = "",
    ) -> dict[str, Any] | None:
        a = from_location.strip()[:120]
        b = to_location.strip()[:120]
        if not a or not b or a.casefold() == b.casefold():
            return None
        if a.casefold() > b.casefold():
            a, b = b, a
        now = _iso(_utc_now())
        # Автоматически гарантируем, что обе вершины-локации существуют
        self.upsert_location(chat_id, name=a)
        self.upsert_location(chat_id, name=b)

        with self._connect() as conn:
            existing = next(
                (
                    r
                    for r in conn.execute(
                        "SELECT * FROM story_location_edges WHERE chat_id = ?",
                        (chat_id,),
                    ).fetchall()
                    if (r["from_location"].casefold(), r["to_location"].casefold())
                    == (a.casefold(), b.casefold())
                ),
                None,
            )
            if existing:
                final_note = travel_note.strip()[:120] or existing["travel_note"]
                conn.execute(
                    """
                    UPDATE story_location_edges
                    SET from_location = ?, to_location = ?, travel_note = ?, updated_at = ?
                    WHERE id = ?
                    """,
                    (a, b, final_note, now, existing["id"]),
                )
                row = conn.execute("SELECT * FROM story_location_edges WHERE id = ?", (existing["id"],)).fetchone()
                return dict(row)

            edge_id = uuid.uuid4().hex
            conn.execute(
                """
                INSERT INTO story_location_edges (id, chat_id, from_location, to_location, travel_note, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (edge_id, chat_id, a, b, travel_note.strip()[:120], now),
            )
            row = conn.execute("SELECT * FROM story_location_edges WHERE id = ?", (edge_id,)).fetchone()
            return dict(row)

    def delete_location_edge(self, chat_id: str, edge_id: str) -> bool:
        with self._connect() as conn:
            cur = conn.execute(
                "DELETE FROM story_location_edges WHERE id = ? AND chat_id = ?",
                (edge_id, chat_id),
            )
            return cur.rowcount > 0

    # ---------- Story Clock, Secrets, Plot Threads, Items, Episodes (v3.1.0) ----------

    def get_story_clock(self, chat_id: str) -> dict[str, Any]:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM story_clocks WHERE chat_id = ?",
                (chat_id,),
            ).fetchone()
            if not row:
                return {
                    "day_number": 1,
                    "weekday": "",
                    "time_of_day": "",
                    "exact_time": "",
                    "weather": "",
                    "season": "",
                }
            return {
                "day_number": int(row["day_number"] or 1),
                "weekday": row["weekday"] or "",
                "time_of_day": row["time_of_day"] or "",
                "exact_time": row["exact_time"] or "",
                "weather": row["weather"] or "",
                "season": row["season"] or "",
                "updated_at": row["updated_at"],
            }

    def upsert_story_clock(
        self,
        chat_id: str,
        *,
        day_number: int | None = None,
        weekday: str | None = None,
        time_of_day: str | None = None,
        exact_time: str | None = None,
        weather: str | None = None,
        season: str | None = None,
    ) -> dict[str, Any]:
        cur = self.get_story_clock(chat_id)
        d_num = max(1, int(day_number)) if day_number is not None else cur["day_number"]
        wday = (weekday.strip()[:30] if isinstance(weekday, str) else cur["weekday"])
        tod = (time_of_day.strip()[:40] if isinstance(time_of_day, str) else cur["time_of_day"])
        etime = (exact_time.strip()[:20] if isinstance(exact_time, str) else cur["exact_time"])
        wthr = (weather.strip()[:80] if isinstance(weather, str) else cur["weather"])
        seas = (season.strip()[:40] if isinstance(season, str) else cur["season"])
        now = _iso(_utc_now())
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO story_clocks (chat_id, day_number, weekday, time_of_day, exact_time, weather, season, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(chat_id) DO UPDATE SET
                    day_number = excluded.day_number,
                    weekday = excluded.weekday,
                    time_of_day = excluded.time_of_day,
                    exact_time = excluded.exact_time,
                    weather = excluded.weather,
                    season = excluded.season,
                    updated_at = excluded.updated_at
                """,
                (chat_id, d_num, wday, tod, etime, wthr, seas, now),
            )
        return self.get_story_clock(chat_id)

    def _row_to_secret(self, row: sqlite3.Row) -> dict[str, Any]:
        try:
            known = json.loads(row["known_by_json"] or "[]")
            if not isinstance(known, list):
                known = []
        except json.JSONDecodeError:
            known = []
        try:
            hidden = json.loads(row["hidden_from_json"] or "[]")
            if not isinstance(hidden, list):
                hidden = []
        except json.JSONDecodeError:
            hidden = []
        return {
            "id": row["id"],
            "chat_id": row["chat_id"],
            "fact": row["fact"],
            "known_by": [str(x) for x in known if str(x).strip()],
            "hidden_from": [str(x) for x in hidden if str(x).strip()],
            "updated_at": row["updated_at"],
        }

    def list_story_secrets(self, chat_id: str) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM story_secrets WHERE chat_id = ? ORDER BY updated_at DESC",
                (chat_id,),
            ).fetchall()
            return [self._row_to_secret(r) for r in rows]

    def upsert_story_secret(
        self,
        chat_id: str,
        *,
        fact: str,
        known_by: list[str] | None = None,
        hidden_from: list[str] | None = None,
    ) -> dict[str, Any] | None:
        clean_fact = (fact or "").strip()[:300]
        if not clean_fact:
            return None
        now = _iso(_utc_now())
        k_list = list(dict.fromkeys(str(x).strip()[:60] for x in (known_by or []) if str(x).strip()))[:20]
        h_list = list(dict.fromkeys(str(x).strip()[:60] for x in (hidden_from or []) if str(x).strip()))[:20]
        # Remove anyone from hidden_from if they now know it
        k_fold = {x.casefold() for x in k_list}
        h_list = [x for x in h_list if x.casefold() not in k_fold]

        with self._connect() as conn:
            existing = conn.execute(
                "SELECT * FROM story_secrets WHERE chat_id = ? AND LOWER(fact) = LOWER(?)",
                (chat_id, clean_fact),
            ).fetchone()
            if existing:
                old = self._row_to_secret(existing)
                merged_known = list(dict.fromkeys(old["known_by"] + k_list))[:20]
                mk_fold = {x.casefold() for x in merged_known}
                merged_hidden = [x for x in list(dict.fromkeys(old["hidden_from"] + h_list)) if x.casefold() not in mk_fold][:20]
                conn.execute(
                    """
                    UPDATE story_secrets
                    SET known_by_json = ?, hidden_from_json = ?, updated_at = ?
                    WHERE id = ?
                    """,
                    (
                        json.dumps(merged_known, ensure_ascii=False),
                        json.dumps(merged_hidden, ensure_ascii=False),
                        now,
                        existing["id"],
                    ),
                )
                row = conn.execute("SELECT * FROM story_secrets WHERE id = ?", (existing["id"],)).fetchone()
                return self._row_to_secret(row)
            sid = str(uuid.uuid4())
            conn.execute(
                """
                INSERT INTO story_secrets (id, chat_id, fact, known_by_json, hidden_from_json, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    sid,
                    chat_id,
                    clean_fact,
                    json.dumps(k_list, ensure_ascii=False),
                    json.dumps(h_list, ensure_ascii=False),
                    now,
                ),
            )
            row = conn.execute("SELECT * FROM story_secrets WHERE id = ?", (sid,)).fetchone()
            return self._row_to_secret(row)

    def delete_story_secret(self, chat_id: str, secret_id: str) -> bool:
        with self._connect() as conn:
            cur = conn.execute(
                "DELETE FROM story_secrets WHERE id = ? AND chat_id = ?",
                (secret_id, chat_id),
            )
            return cur.rowcount > 0

    def _row_to_plot_thread(self, row: sqlite3.Row) -> dict[str, Any]:
        try:
            inv = json.loads(row["involved_json"] or "[]")
            if not isinstance(inv, list):
                inv = []
        except json.JSONDecodeError:
            inv = []
        return {
            "id": row["id"],
            "chat_id": row["chat_id"],
            "title": row["title"],
            "status": row["status"] or "active",
            "deadline_day": row["deadline_day"] or "",
            "involved_characters": [str(x) for x in inv if str(x).strip()],
            "next_beat": row["next_beat"] or "",
            "updated_at": row["updated_at"],
        }

    def list_plot_threads(self, chat_id: str) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM story_plot_threads
                WHERE chat_id = ?
                ORDER BY CASE WHEN status = 'active' THEN 0 ELSE 1 END, updated_at DESC
                """,
                (chat_id,),
            ).fetchall()
            return [self._row_to_plot_thread(r) for r in rows]

    def upsert_plot_thread(
        self,
        chat_id: str,
        *,
        title: str,
        status: str = "active",
        deadline_day: str = "",
        involved_characters: list[str] | None = None,
        next_beat: str = "",
    ) -> dict[str, Any] | None:
        clean_title = (title or "").strip()[:160]
        if not clean_title:
            return None
        clean_status = status if status in ("active", "resolved", "failed") else "active"
        clean_deadline = str(deadline_day or "").strip()[:40]
        clean_beat = (next_beat or "").strip()[:240]
        inv_list = list(dict.fromkeys(str(x).strip()[:60] for x in (involved_characters or []) if str(x).strip()))[:10]
        now = _iso(_utc_now())

        with self._connect() as conn:
            existing = conn.execute(
                "SELECT * FROM story_plot_threads WHERE chat_id = ? AND LOWER(title) = LOWER(?)",
                (chat_id, clean_title),
            ).fetchone()
            if existing:
                old = self._row_to_plot_thread(existing)
                conn.execute(
                    """
                    UPDATE story_plot_threads
                    SET status = ?, deadline_day = ?, involved_json = ?, next_beat = ?, updated_at = ?
                    WHERE id = ?
                    """,
                    (
                        clean_status,
                        clean_deadline or old["deadline_day"],
                        json.dumps(inv_list or old["involved_characters"], ensure_ascii=False),
                        clean_beat or old["next_beat"],
                        now,
                        existing["id"],
                    ),
                )
                row = conn.execute("SELECT * FROM story_plot_threads WHERE id = ?", (existing["id"],)).fetchone()
                return self._row_to_plot_thread(row)
            tid = str(uuid.uuid4())
            conn.execute(
                """
                INSERT INTO story_plot_threads (id, chat_id, title, status, deadline_day, involved_json, next_beat, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    tid,
                    chat_id,
                    clean_title,
                    clean_status,
                    clean_deadline,
                    json.dumps(inv_list, ensure_ascii=False),
                    clean_beat,
                    now,
                ),
            )
            row = conn.execute("SELECT * FROM story_plot_threads WHERE id = ?", (tid,)).fetchone()
            return self._row_to_plot_thread(row)

    def delete_plot_thread(self, chat_id: str, thread_id: str) -> bool:
        with self._connect() as conn:
            cur = conn.execute(
                "DELETE FROM story_plot_threads WHERE id = ? AND chat_id = ?",
                (thread_id, chat_id),
            )
            return cur.rowcount > 0

    def list_story_items(self, chat_id: str) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM story_items WHERE chat_id = ? ORDER BY updated_at DESC",
                (chat_id,),
            ).fetchall()
            return [
                {
                    "id": r["id"],
                    "chat_id": r["chat_id"],
                    "name": r["name"],
                    "owner_type": r["owner_type"] or "character",
                    "owner_name": r["owner_name"] or "",
                    "state": r["state"] or "",
                    "significance": r["significance"] or "",
                    "updated_at": r["updated_at"],
                }
                for r in rows
            ]

    def upsert_story_item(
        self,
        chat_id: str,
        *,
        name: str,
        owner_type: str = "character",
        owner_name: str = "",
        state: str = "",
        significance: str = "",
    ) -> dict[str, Any] | None:
        clean_name = (name or "").strip()[:120]
        if not clean_name:
            return None
        otype = owner_type if owner_type in ("character", "location") else "character"
        oname = (owner_name or "").strip()[:120]
        c_state = (state or "").strip()[:140]
        c_sig = (significance or "").strip()[:240]
        now = _iso(_utc_now())

        with self._connect() as conn:
            existing = conn.execute(
                "SELECT * FROM story_items WHERE chat_id = ? AND LOWER(name) = LOWER(?)",
                (chat_id, clean_name),
            ).fetchone()
            if existing:
                conn.execute(
                    """
                    UPDATE story_items
                    SET owner_type = ?, owner_name = ?, state = ?, significance = ?, updated_at = ?
                    WHERE id = ?
                    """,
                    (
                        otype if oname else (existing["owner_type"] or otype),
                        oname or existing["owner_name"] or "",
                        c_state or existing["state"] or "",
                        c_sig or existing["significance"] or "",
                        now,
                        existing["id"],
                    ),
                )
                row = conn.execute("SELECT * FROM story_items WHERE id = ?", (existing["id"],)).fetchone()
            else:
                iid = str(uuid.uuid4())
                conn.execute(
                    """
                    INSERT INTO story_items (id, chat_id, name, owner_type, owner_name, state, significance, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (iid, chat_id, clean_name, otype, oname, c_state, c_sig, now),
                )
                row = conn.execute("SELECT * FROM story_items WHERE id = ?", (iid,)).fetchone()
            return {
                "id": row["id"],
                "chat_id": row["chat_id"],
                "name": row["name"],
                "owner_type": row["owner_type"],
                "owner_name": row["owner_name"],
                "state": row["state"],
                "significance": row["significance"],
                "updated_at": row["updated_at"],
            }

    def delete_story_item(self, chat_id: str, item_id: str) -> bool:
        with self._connect() as conn:
            cur = conn.execute(
                "DELETE FROM story_items WHERE id = ? AND chat_id = ?",
                (item_id, chat_id),
            )
            return cur.rowcount > 0

    def _row_to_episode(self, row: sqlite3.Row) -> dict[str, Any]:
        try:
            parts = json.loads(row["participants_json"] or "[]")
            if not isinstance(parts, list):
                parts = []
        except json.JSONDecodeError:
            parts = []
        try:
            tags = json.loads(row["tags_json"] or "[]")
            if not isinstance(tags, list):
                tags = []
        except json.JSONDecodeError:
            tags = []
        return {
            "id": row["id"],
            "chat_id": row["chat_id"],
            "day_number": int(row["day_number"] or 1),
            "location_name": row["location_name"] or "",
            "participants": [str(x) for x in parts if str(x).strip()],
            "tags": [str(x) for x in tags if str(x).strip()],
            "summary": row["summary"],
            "created_at": row["created_at"],
        }

    def list_story_episodes(self, chat_id: str, limit: int = 30) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM story_episodes WHERE chat_id = ? ORDER BY created_at DESC LIMIT ?",
                (chat_id, max(1, min(100, limit))),
            ).fetchall()
            return [self._row_to_episode(r) for r in rows]

    def add_story_episode(
        self,
        chat_id: str,
        *,
        summary: str,
        day_number: int = 1,
        location_name: str = "",
        participants: list[str] | None = None,
        tags: list[str] | None = None,
    ) -> dict[str, Any] | None:
        clean_summary = (summary or "").strip()[:400]
        if not clean_summary:
            return None
        parts = list(dict.fromkeys(str(x).strip()[:60] for x in (participants or []) if str(x).strip()))[:12]
        tgs = list(dict.fromkeys(str(x).strip()[:40] for x in (tags or []) if str(x).strip()))[:8]
        now = _iso(_utc_now())
        with self._connect() as conn:
            # Avoid duplicate consecutive episode with identical summary
            last = conn.execute(
                "SELECT summary FROM story_episodes WHERE chat_id = ? ORDER BY created_at DESC LIMIT 1",
                (chat_id,),
            ).fetchone()
            if last and (last["summary"] or "").strip().casefold() == clean_summary.casefold():
                return None
            eid = str(uuid.uuid4())
            conn.execute(
                """
                INSERT INTO story_episodes (id, chat_id, day_number, location_name, participants_json, tags_json, summary, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    eid,
                    chat_id,
                    max(1, int(day_number or 1)),
                    (location_name or "").strip()[:120],
                    json.dumps(parts, ensure_ascii=False),
                    json.dumps(tgs, ensure_ascii=False),
                    clean_summary,
                    now,
                ),
            )
            row = conn.execute("SELECT * FROM story_episodes WHERE id = ?", (eid,)).fetchone()
            return self._row_to_episode(row)

    def delete_story_episode(self, chat_id: str, episode_id: str) -> bool:
        with self._connect() as conn:
            cur = conn.execute(
                "DELETE FROM story_episodes WHERE id = ? AND chat_id = ?",
                (episode_id, chat_id),
            )
            return cur.rowcount > 0

    def get_relevant_episodes(
        self,
        chat_id: str,
        participant_names: list[str] | None = None,
        location_name: str = "",
        limit: int = 5,
    ) -> list[dict[str, Any]]:
        """Чистый SQL/Python RAG по эпизодам: возвращает 3-5 прошлых сцен с участием текущих персонажей/локации."""
        episodes = self.list_story_episodes(chat_id, limit=60)
        if not episodes:
            return []
        target_parts = {str(n).strip().casefold() for n in (participant_names or []) if str(n).strip()}
        target_loc = (location_name or "").strip().casefold()

        scored: list[tuple[int, int, dict[str, Any]]] = []
        for idx, ep in enumerate(episodes):
            score = 0
            ep_parts = {p.casefold() for p in ep.get("participants") or []}
            overlap = len(target_parts & ep_parts) if target_parts else 0
            score += overlap * 3
            if target_loc and (ep.get("location_name") or "").strip().casefold() == target_loc:
                score += 2
            if idx == 0:
                score += 1  # Always slightly favor the latest episode for continuity
            if score > 0 or not target_parts:
                scored.append((score, -idx, ep))

        scored.sort(key=lambda x: (x[0], x[1]), reverse=True)
        top = [item[2] for item in scored[: max(1, limit)]]
        # Return chronologically oldest -> newest for natural reading
        top.reverse()
        return top



    def sanitize_world_graph(self, chat_id: str) -> dict[str, int]:
        """Автоочистка: удаляет локации/структуры, ошибочно попавшие в characters, и битые рёбра character_edges."""
        removed_chars = 0
        removed_edges = 0
        with self._connect() as conn:
            loc_rows = conn.execute(
                "SELECT name FROM story_locations WHERE chat_id = ?",
                (chat_id,),
            ).fetchall()
            st_rows = conn.execute(
                "SELECT name FROM story_structures WHERE chat_id = ?",
                (chat_id,),
            ).fetchall()
            zone_rows = conn.execute(
                "SELECT name FROM story_structure_zones WHERE chat_id = ?",
                (chat_id,),
            ).fetchall()
            place_cf = {
                (r["name"] or "").strip().casefold()
                for r in (*loc_rows, *st_rows, *zone_rows)
                if (r["name"] or "").strip()
            }

            char_rows = conn.execute(
                "SELECT id, name, tag, role, location_name FROM characters WHERE chat_id = ?",
                (chat_id,),
            ).fetchall()

            bad_char_ids: list[str] = []
            valid_char_cf: set[str] = set()
            exact_place_roles = {
                "локация", "место", "здание", "структура", "помещение", "комната",
                "территория", "район", "город", "улица", "заведение", "локация мира",
                "location", "place", "building", "room", "structure",
            }
            place_prefix_re = re.compile(
                r"^(?:университет|академия|институт|колледж|школа|особняк|поместье|замок|дворец|"
                r"башня|крепость|храм|собор|церковь|монастырь|квартал|район|улица|площадь|парк|"
                r"сад|лес|роща|озеро|река|порт|вокзал|аэропорт|отель|гостиница|таверна|трактир|"
                r"кафе|ресторан|бар|клуб|казино|театр|музей|библиотека|больница|клиника|лаборатория|"
                r"кабинет|спальня|гостиная|кухня|столовая|коридор|холл|подвал|чердак|крыша|двор|"
                r"балкон|терраса|квартира|пентхаус|дом|дача|вилла|усадьба|офис|штаб|бункер|тюрьма|"
                r"камера|рынок|магазин|бутик|салон|зал|галерея|станция|переулок|проспект|мост)\b",
                re.IGNORECASE,
            )
            for ch in char_rows:
                cname = (ch["name"] or "").strip()
                cname_cf = cname.casefold()
                ctag = (ch["tag"] or "").strip().casefold()
                crole_cf = (ch["role"] or "").strip().casefold()
                cloc_cf = (ch["location_name"] or "").strip().casefold()
                is_bad = (
                    ctag != "protagonist"
                    and (
                        (cname_cf in place_cf)
                        or (crole_cf in exact_place_roles)
                        or (cloc_cf and cname_cf == cloc_cf)
                        or bool(place_prefix_re.match(cname))
                    )
                )
                if is_bad:
                    bad_char_ids.append(ch["id"])
                elif cname_cf:
                    valid_char_cf.add(cname_cf)

            for cid in bad_char_ids:
                cur = conn.execute(
                    "DELETE FROM characters WHERE id = ? AND chat_id = ?",
                    (cid, chat_id),
                )
                removed_chars += cur.rowcount

            edge_rows = conn.execute(
                "SELECT id, source_name, target_name FROM character_edges WHERE chat_id = ?",
                (chat_id,),
            ).fetchall()
            for er in edge_rows:
                s_cf = (er["source_name"] or "").strip().casefold()
                t_cf = (er["target_name"] or "").strip().casefold()
                if (
                    not s_cf
                    or not t_cf
                    or s_cf == t_cf
                    or s_cf not in valid_char_cf
                    or t_cf not in valid_char_cf
                    or s_cf in place_cf
                    or t_cf in place_cf
                ):
                    cur = conn.execute(
                        "DELETE FROM character_edges WHERE id = ? AND chat_id = ?",
                        (er["id"], chat_id),
                    )
                    removed_edges += cur.rowcount

        return {"removed_characters": removed_chars, "removed_edges": removed_edges}

    def get_world_graph(self, chat_id: str) -> dict[str, Any]:
        # Имя персонажа может совпадать с локацией. При просмотре нельзя удалять
        # персонажей по эвристике или менять сохранённые вручную связи.
        self._ensure_protagonist_edges(chat_id)
        names = {_fold_name(c["name"]) for c in self.list_characters(chat_id)} - {""}
        edges = []
        for edge in self.list_character_edges(chat_id):
            source = _fold_name(edge["source_name"])
            target = _fold_name(edge["target_name"])
            if source != target and source in names and target in names:
                edges.append(edge)
        return {
            "character_edges": edges,
            "locations": self.list_locations(chat_id),
            "location_edges": self.list_location_edges(chat_id),
            "structures": self.list_structures(chat_id),
            "structure_types": self.list_structure_types(),
            "clock": self.get_story_clock(chat_id),
            "secrets": self.list_story_secrets(chat_id),
            "plot_threads": self.list_plot_threads(chat_id),
            "items": self.list_story_items(chat_id),
            "episodes": self.list_story_episodes(chat_id, limit=25),
            "snapshots": self.list_story_snapshots(chat_id, limit=20),
        }

