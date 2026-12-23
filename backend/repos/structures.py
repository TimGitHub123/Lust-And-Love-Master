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


class StructuresRepoMixin:
    # ---------- Spatial Structures & Reusable Structure Type Library (v4.5.0) ----------

    @staticmethod
    def _builtin_structure_types_data() -> list[dict[str, Any]]:
        return [
            {
                "type_key": "building_house",
                "name": "Жилой дом / Здание",
                "category": "building",
                "description": "Стандартный жилой дом в 2 этажа с комнатами, лестницей, окнами и выходом во двор.",
                "fixed_traits": {
                    "Этажей": "2",
                    "Входы и выходы": "Парадная дверь (1 этаж), окна 1-2 этажа во двор",
                    "Акустика": "Обычная речь слышна только в пределах одной комнаты или открытого дверного проёма",
                    "Освещение": "Естественное днём через окна, лампы вечером",
                },
                "default_zones": [
                    {"name": "Прихожая", "floor": "1 этаж", "features": "Входная дверь, лестница на 2 этаж", "description": "Входная зона дома", "pos_x": 180, "pos_y": 240},
                    {"name": "Гостиная", "floor": "1 этаж", "features": "Окна во двор, диван, дверь в прихожую", "description": "Общая комната на первом этаже", "pos_x": 380, "pos_y": 240},
                    {"name": "Кухня", "floor": "1 этаж", "features": "Окно во двор, чёрный выход", "description": "Кухня на первом этаже", "pos_x": 560, "pos_y": 240},
                    {"name": "Спальня", "floor": "2 этаж", "features": "Окно во двор (высота 2 этажа), засов на двери", "description": "Комната на втором этаже", "pos_x": 280, "pos_y": 90},
                    {"name": "Двор под окнами", "floor": "Улица", "features": "Открытое пространство, калитка на улицу", "description": "Участок снаружи под окнами дома", "pos_x": 460, "pos_y": 390},
                ],
                "default_edges": [
                    {"from_zone": "Прихожая", "to_zone": "Гостиная", "connection_type": "дверь", "is_locked": False, "is_one_way": False, "note": ""},
                    {"from_zone": "Гостиная", "to_zone": "Кухня", "connection_type": "проход", "is_locked": False, "is_one_way": False, "note": ""},
                    {"from_zone": "Прихожая", "to_zone": "Спальня", "connection_type": "лестница", "is_locked": False, "is_one_way": False, "note": "На 2 этаж"},
                    {"from_zone": "Прихожая", "to_zone": "Двор под окнами", "connection_type": "выход", "is_locked": False, "is_one_way": False, "note": "Парадная дверь"},
                    {"from_zone": "Спальня", "to_zone": "Двор под окнами", "connection_type": "окно", "is_locked": False, "is_one_way": True, "note": "Прыжок со 2 этажа (обратно не залезть)"},
                ],
            },
            {
                "type_key": "mansion_castle",
                "name": "Поместье / Особняк",
                "category": "building",
                "description": "Просторный особняк с парадным холлом, кабинетом, спальным крылом, балконом и садом.",
                "fixed_traits": {
                    "Этажей": "2-3",
                    "Входы и выходы": "Главные ворота, парадный вход, садовые двери, балконы 2 этажа",
                    "Акустика": "Толстые стены и двери изолируют звук между крыльями",
                    "Охрана": "Возможна прислуга или охрана у входа",
                },
                "default_zones": [
                    {"name": "Парадный холл", "floor": "1 этаж", "features": "Главная лестница, входные двери", "description": "Центральный холл особняка", "pos_x": 200, "pos_y": 240},
                    {"name": "Кабинет", "floor": "1 этаж", "features": "Массивная дверь с замком, окно в сад", "description": "Закрытый рабочий кабинет", "pos_x": 420, "pos_y": 220},
                    {"name": "Спальное крыло", "floor": "2 этаж", "features": "Коридор, покои, выход на балкон", "description": "Жилые комнаты верхнего этажа", "pos_x": 240, "pos_y": 80},
                    {"name": "Балкон", "floor": "2 этаж", "features": "Вид на сад, водосточная труба вниз", "description": "Открытый балкон второго этажа", "pos_x": 480, "pos_y": 80},
                    {"name": "Сад / Двор", "floor": "Улица", "features": "Тропинки, беседка, ворота", "description": "Территория вокруг особняка", "pos_x": 420, "pos_y": 380},
                ],
                "default_edges": [
                    {"from_zone": "Парадный холл", "to_zone": "Кабинет", "connection_type": "дверь", "is_locked": False, "is_one_way": False, "note": ""},
                    {"from_zone": "Парадный холл", "to_zone": "Спальное крыло", "connection_type": "лестница", "is_locked": False, "is_one_way": False, "note": "Парадная лестница"},
                    {"from_zone": "Спальное крыло", "to_zone": "Балкон", "connection_type": "дверь", "is_locked": False, "is_one_way": False, "note": "Стеклянная дверь"},
                    {"from_zone": "Балкон", "to_zone": "Сад / Двор", "connection_type": "балкон", "is_locked": False, "is_one_way": True, "note": "Спуск/прыжок вниз"},
                    {"from_zone": "Парадный холл", "to_zone": "Сад / Двор", "connection_type": "выход", "is_locked": False, "is_one_way": False, "note": "Главный вход"},
                ],
            },
            {
                "type_key": "street_quarter",
                "name": "Улица / Квартал",
                "category": "outdoor",
                "description": "Открытая городская улица с переулками, площадью и подворотней.",
                "fixed_traits": {
                    "Тип пространства": "Открытое, просматриваемое",
                    "Укрытия": "Переулки, арки, витрины",
                    "Акустика": "Шум улицы глушит тихий разговор на расстоянии",
                },
                "default_zones": [
                    {"name": "Главная улица", "floor": "Улица", "features": "Фонари, прохожие, проезжая часть", "description": "Центральная часть улицы", "pos_x": 220, "pos_y": 210},
                    {"name": "Площадь", "floor": "Улица", "features": "Открытый обзор, скамейки", "description": "Просторная площадь", "pos_x": 460, "pos_y": 140},
                    {"name": "Тёмный переулок", "floor": "Улица", "features": "Узкий проход, мало света", "description": "Укромный боковой переулок", "pos_x": 460, "pos_y": 310},
                    {"name": "Арка / Двор", "floor": "Улица", "features": "Проход во внутренние дворы", "description": "Подворотня за домами", "pos_x": 650, "pos_y": 240},
                ],
                "default_edges": [
                    {"from_zone": "Главная улица", "to_zone": "Площадь", "connection_type": "тропа", "is_locked": False, "is_one_way": False, "note": "Прямая видимость"},
                    {"from_zone": "Главная улица", "to_zone": "Тёмный переулок", "connection_type": "проход", "is_locked": False, "is_one_way": False, "note": "Поворот за угол"},
                    {"from_zone": "Тёмный переулок", "to_zone": "Арка / Двор", "connection_type": "проход", "is_locked": False, "is_one_way": False, "note": ""},
                ],
            },
            {
                "type_key": "forest_park",
                "name": "Лес / Парк",
                "category": "outdoor",
                "description": "Природный массив с опушкой, тропами, поляной и густой чащей.",
                "fixed_traits": {
                    "Обзорность": "Ограничена деревьями и кустарником (в чаще — несколько метров)",
                    "Ориентиры": "Тропа, поляна, опушка",
                    "Акустика": "Шелест листвы, хруст веток под ногами",
                },
                "default_zones": [
                    {"name": "Опушка", "floor": "Уровень земли", "features": "Выход к дороге, редкие деревья", "description": "Граница леса", "pos_x": 160, "pos_y": 220},
                    {"name": "Главная тропа", "floor": "Уровень земли", "features": "Утоптанная дорожка", "description": "Тропа вглубь леса", "pos_x": 360, "pos_y": 220},
                    {"name": "Поляна", "floor": "Уровень земли", "features": "Открытое пространство", "description": "Светлая поляна", "pos_x": 560, "pos_y": 130},
                    {"name": "Густая чаща", "floor": "Уровень земли", "features": "Плотный бурелом, легко спрятаться", "description": "Глухой участок леса", "pos_x": 560, "pos_y": 320},
                ],
                "default_edges": [
                    {"from_zone": "Опушка", "to_zone": "Главная тропа", "connection_type": "тропа", "is_locked": False, "is_one_way": False, "note": ""},
                    {"from_zone": "Главная тропа", "to_zone": "Поляна", "connection_type": "тропа", "is_locked": False, "is_one_way": False, "note": ""},
                    {"from_zone": "Главная тропа", "to_zone": "Густая чаща", "connection_type": "проход", "is_locked": False, "is_one_way": False, "note": "Свернуть с тропы"},
                    {"from_zone": "Поляна", "to_zone": "Густая чаща", "connection_type": "проход", "is_locked": False, "is_one_way": False, "note": ""},
                ],
            },
            {
                "type_key": "tavern_venue",
                "name": "Заведение / Бар / Отель",
                "category": "venue",
                "description": "Общественное заведение с общим залом, стойкой, приватными комнатами и чёрным выходом.",
                "fixed_traits": {
                    "Этажей": "1-2",
                    "Входы и выходы": "Главный вход с улицы, служебный чёрный выход",
                    "Акустика": "Шумно в зале, тихо в приватных комнатах за закрытой дверью",
                },
                "default_zones": [
                    {"name": "Общий зал", "floor": "1 этаж", "features": "Столики, посетители, главный вход", "description": "Основное помещение", "pos_x": 180, "pos_y": 220},
                    {"name": "Барная стойка", "floor": "1 этаж", "features": "Персонал, обзор зала", "description": "Стойка администратора/бармена", "pos_x": 380, "pos_y": 140},
                    {"name": "Приватная комната", "floor": "2 этаж", "features": "Запираемая дверь, звукоизоляция", "description": "Отдельный номер / VIP-комната", "pos_x": 420, "pos_y": 310},
                    {"name": "Чёрный выход", "floor": "1 этаж", "features": "Служебная дверь в переулок", "description": "Запасной выход", "pos_x": 600, "pos_y": 220},
                ],
                "default_edges": [
                    {"from_zone": "Общий зал", "to_zone": "Барная стойка", "connection_type": "проход", "is_locked": False, "is_one_way": False, "note": ""},
                    {"from_zone": "Общий зал", "to_zone": "Приватная комната", "connection_type": "лестница", "is_locked": False, "is_one_way": False, "note": "Через коридор"},
                    {"from_zone": "Барная стойка", "to_zone": "Чёрный выход", "connection_type": "дверь", "is_locked": False, "is_one_way": False, "note": "Служебный проход"},
                ],
            },
            {
                "type_key": "transport_vehicle",
                "name": "Транспорт / Судно / Поезд",
                "category": "transport",
                "description": "Замкнутое движущееся пространство с салоном/палубой, каютами/купе и кабиной.",
                "fixed_traits": {
                    "Подвижность": "Может находиться в движении (выход наружу ограничен на ходу)",
                    "Зоны": "Общий салон, приватная каюта/купе, кабина управления",
                },
                "default_zones": [
                    {"name": "Главный салон / Палуба", "floor": "Основной уровень", "features": "Окна/борта, выход наружу", "description": "Общая зона транспорта", "pos_x": 200, "pos_y": 220},
                    {"name": "Каюта / Купе", "floor": "Внутренняя зона", "features": "Запираемая дверь, иллюминатор/окно", "description": "Приватное помещение", "pos_x": 440, "pos_y": 130},
                    {"name": "Кабина / Мостик", "floor": "Носовая часть", "features": "Панель управления", "description": "Рубка управления", "pos_x": 440, "pos_y": 310},
                ],
                "default_edges": [
                    {"from_zone": "Главный салон / Палуба", "to_zone": "Каюта / Купе", "connection_type": "дверь", "is_locked": False, "is_one_way": False, "note": ""},
                    {"from_zone": "Главный салон / Палуба", "to_zone": "Кабина / Мостик", "connection_type": "дверь", "is_locked": False, "is_one_way": False, "note": ""},
                ],
            },
        ]

    def _seed_builtin_structure_types(self, conn: sqlite3.Connection) -> None:
        now = _iso(_utc_now())
        for item in self._builtin_structure_types_data():
            conn.execute(
                """
                INSERT OR IGNORE INTO structure_types (
                    id, type_key, name, category, description,
                    fixed_traits_json, default_zones_json, default_edges_json,
                    is_builtin, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1, ?)
                """,
                (
                    uuid.uuid4().hex,
                    item["type_key"],
                    item["name"],
                    item["category"],
                    item["description"],
                    json.dumps(item["fixed_traits"], ensure_ascii=False),
                    json.dumps(item["default_zones"], ensure_ascii=False),
                    json.dumps(item["default_edges"], ensure_ascii=False),
                    now,
                ),
            )

    @staticmethod
    def _row_to_structure_type(row: sqlite3.Row) -> dict[str, Any]:
        d = dict(row)
        for jkey, outkey, fallback in (
            ("fixed_traits_json", "fixed_traits", {}),
            ("default_zones_json", "default_zones", []),
            ("default_edges_json", "default_edges", []),
        ):
            try:
                d[outkey] = json.loads(d.pop(jkey, "") or json.dumps(fallback))
            except Exception:
                d[outkey] = fallback
        d["is_builtin"] = bool(d.get("is_builtin", 0))
        return d

    def list_structure_types(self) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM structure_types ORDER BY is_builtin DESC, created_at DESC"
            ).fetchall()
            return [self._row_to_structure_type(r) for r in rows]

    def get_structure_type(self, type_key: str) -> dict[str, Any] | None:
        clean_key = (type_key or "").strip().lower()
        if not clean_key:
            return None
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM structure_types WHERE type_key = ?",
                (clean_key,),
            ).fetchone()
            return self._row_to_structure_type(row) if row else None

    def upsert_structure_type(
        self,
        *,
        type_key: str,
        name: str,
        category: str = "custom",
        description: str = "",
        fixed_traits: dict[str, Any] | None = None,
        default_zones: list[dict[str, Any]] | None = None,
        default_edges: list[dict[str, Any]] | None = None,
        is_builtin: bool = False,
    ) -> dict[str, Any]:
        clean_key = re.sub(r"[^a-z0-9_]+", "_", (type_key or "").strip().lower()).strip("_")[:64]
        if not clean_key:
            clean_key = f"custom_{uuid.uuid4().hex[:8]}"
        clean_name = (name or "").strip()[:120] or clean_key
        now = _iso(_utc_now())
        traits_json = json.dumps(fixed_traits or {}, ensure_ascii=False)
        zones_json = json.dumps(default_zones or [], ensure_ascii=False)
        edges_json = json.dumps(default_edges or [], ensure_ascii=False)
        with self._connect() as conn:
            existing = conn.execute(
                "SELECT * FROM structure_types WHERE type_key = ?",
                (clean_key,),
            ).fetchone()
            if existing:
                conn.execute(
                    """
                    UPDATE structure_types
                    SET name = ?, category = ?, description = ?,
                        fixed_traits_json = ?, default_zones_json = ?, default_edges_json = ?
                    WHERE type_key = ?
                    """,
                    (
                        clean_name,
                        (category or "custom").strip()[:40],
                        (description or "").strip()[:500],
                        traits_json,
                        zones_json,
                        edges_json,
                        clean_key,
                    ),
                )
            else:
                conn.execute(
                    """
                    INSERT INTO structure_types (
                        id, type_key, name, category, description,
                        fixed_traits_json, default_zones_json, default_edges_json,
                        is_builtin, created_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        uuid.uuid4().hex,
                        clean_key,
                        clean_name,
                        (category or "custom").strip()[:40],
                        (description or "").strip()[:500],
                        traits_json,
                        zones_json,
                        edges_json,
                        1 if is_builtin else 0,
                        now,
                    ),
                )
            row = conn.execute(
                "SELECT * FROM structure_types WHERE type_key = ?", (clean_key,)
            ).fetchone()
            return self._row_to_structure_type(row)

    def list_structures(self, chat_id: str) -> list[dict[str, Any]]:
        with self._connect() as conn:
            s_rows = conn.execute(
                "SELECT * FROM story_structures WHERE chat_id = ? ORDER BY location_name ASC, created_at ASC",
                (chat_id,),
            ).fetchall()
            z_rows = conn.execute(
                "SELECT * FROM story_structure_zones WHERE chat_id = ? ORDER BY floor ASC, name ASC",
                (chat_id,),
            ).fetchall()
            e_rows = conn.execute(
                "SELECT * FROM story_structure_zone_edges WHERE chat_id = ?",
                (chat_id,),
            ).fetchall()

        zones_by_s: dict[str, list[dict[str, Any]]] = {}
        for z in z_rows:
            zd = dict(z)
            zones_by_s.setdefault(zd["structure_id"], []).append(zd)

        edges_by_s: dict[str, list[dict[str, Any]]] = {}
        for e in e_rows:
            ed = dict(e)
            ed["is_locked"] = bool(ed.get("is_locked", 0))
            ed["is_one_way"] = bool(ed.get("is_one_way", 0))
            edges_by_s.setdefault(ed["structure_id"], []).append(ed)

        result: list[dict[str, Any]] = []
        for s in s_rows:
            sd = dict(s)
            try:
                sd["properties"] = json.loads(sd.pop("properties_json", "{}") or "{}")
            except Exception:
                sd["properties"] = {}
            sd["zones"] = zones_by_s.get(sd["id"], [])
            sd["zone_edges"] = edges_by_s.get(sd["id"], [])
            result.append(sd)
        return result

    def get_structure(self, chat_id: str, structure_id: str) -> dict[str, Any] | None:
        return next((s for s in self.list_structures(chat_id) if s["id"] == structure_id), None)

    def upsert_structure(
        self,
        chat_id: str,
        *,
        name: str,
        location_name: str = "",
        type_key: str = "",
        type_name: str = "",
        description: str = "",
        properties: dict[str, Any] | None = None,
        structure_id: str | None = None,
    ) -> dict[str, Any]:
        clean_name = (name or "").strip()[:120]
        if not clean_name:
            raise ValueError("Название структуры не может быть пустым")
        clean_loc = (location_name or "").strip()[:120]
        now = _iso(_utc_now())

        with self._connect() as conn:
            existing = None
            if structure_id:
                existing = conn.execute(
                    "SELECT * FROM story_structures WHERE id = ? AND chat_id = ?",
                    (structure_id, chat_id),
                ).fetchone()
            if existing is None:
                rows = conn.execute(
                    "SELECT * FROM story_structures WHERE chat_id = ?",
                    (chat_id,),
                ).fetchall()
                existing = next(
                    (
                        r for r in rows
                        if (r["name"] or "").strip().casefold() == clean_name.casefold()
                        and (not clean_loc or (r["location_name"] or "").strip().casefold() == clean_loc.casefold())
                    ),
                    None,
                )

            if existing:
                old_props = {}
                try:
                    old_props = json.loads(existing["properties_json"] or "{}")
                except Exception:
                    old_props = {}
                final_props = properties if properties is not None else old_props
                final_loc = clean_loc or (existing["location_name"] or "")
                final_tk = (type_key or "").strip() or (existing["type_key"] or "")
                final_tn = (type_name or "").strip() or (existing["type_name"] or "")
                final_desc = description.strip() if description.strip() else (existing["description"] or "")
                conn.execute(
                    """
                    UPDATE story_structures
                    SET location_name = ?, name = ?, type_key = ?, type_name = ?,
                        description = ?, properties_json = ?, updated_at = ?
                    WHERE id = ? AND chat_id = ?
                    """,
                    (
                        final_loc,
                        clean_name,
                        final_tk[:64],
                        final_tn[:120],
                        final_desc[:600],
                        json.dumps(final_props, ensure_ascii=False),
                        now,
                        existing["id"],
                        chat_id,
                    ),
                )
                sid = existing["id"]
            else:
                sid = uuid.uuid4().hex
                conn.execute(
                    """
                    INSERT INTO story_structures (
                        id, chat_id, location_name, name, type_key, type_name,
                        description, properties_json, created_at, updated_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        sid,
                        chat_id,
                        clean_loc,
                        clean_name,
                        (type_key or "").strip()[:64],
                        (type_name or "").strip()[:120],
                        (description or "").strip()[:600],
                        json.dumps(properties or {}, ensure_ascii=False),
                        now,
                        now,
                    ),
                )
        if clean_loc:
            self.upsert_location(chat_id, name=clean_loc)
        return self.get_structure(chat_id, sid) or {"id": sid, "name": clean_name}

    def instantiate_structure_from_type(
        self,
        chat_id: str,
        *,
        name: str,
        location_name: str,
        type_key: str,
        description: str = "",
        custom_properties: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        st_type = self.get_structure_type(type_key)
        props = dict(st_type["fixed_traits"]) if st_type else {}
        if custom_properties:
            props.update(custom_properties)
        final_desc = (description or "").strip() or (st_type["description"] if st_type else "")
        struct = self.upsert_structure(
            chat_id,
            name=name,
            location_name=location_name,
            type_key=st_type["type_key"] if st_type else type_key,
            type_name=st_type["name"] if st_type else type_key,
            description=final_desc,
            properties=props,
        )
        sid = struct["id"]
        if st_type and not struct.get("zones"):
            for idx, z in enumerate(st_type.get("default_zones") or []):
                z_name = (z.get("name") or "").strip()
                if not z_name:
                    continue
                self.upsert_structure_zone(
                    chat_id,
                    sid,
                    name=z_name,
                    floor=str(z.get("floor") or ""),
                    description=str(z.get("description") or ""),
                    features=str(z.get("features") or ""),
                    pos_x=z.get("pos_x", 180 + (idx % 3) * 200),
                    pos_y=z.get("pos_y", 120 + (idx // 3) * 150),
                )
            for e in st_type.get("default_edges") or []:
                fz = (e.get("from_zone") or e.get("from") or "").strip()
                tz = (e.get("to_zone") or e.get("to") or "").strip()
                if fz and tz and fz.casefold() != tz.casefold():
                    self.upsert_structure_zone_edge(
                        chat_id,
                        sid,
                        from_zone=fz,
                        to_zone=tz,
                        connection_type=str(e.get("connection_type") or "проход"),
                        is_locked=bool(e.get("is_locked", False)),
                        is_one_way=bool(e.get("is_one_way", False)),
                        note=str(e.get("note") or ""),
                    )
        return self.get_structure(chat_id, sid) or struct

    def delete_structure(self, chat_id: str, structure_id: str) -> bool:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT name FROM story_structures WHERE id = ? AND chat_id = ?",
                (structure_id, chat_id),
            ).fetchone()
            if not row:
                return False
            st_name = (row["name"] or "").strip()
            cur = conn.execute(
                "DELETE FROM story_structures WHERE id = ? AND chat_id = ?",
                (structure_id, chat_id),
            )
            if cur.rowcount > 0 and st_name:
                # Clear dangling structure_name/zone_name on characters who were inside
                chars = conn.execute(
                    "SELECT id, structure_name FROM characters WHERE chat_id = ?",
                    (chat_id,),
                ).fetchall()
                st_fold = st_name.casefold()
                for c in chars:
                    if (c["structure_name"] or "").strip().casefold() == st_fold:
                        conn.execute(
                            "UPDATE characters SET structure_name = '', zone_name = '' WHERE id = ?",
                            (c["id"],),
                        )
            return cur.rowcount > 0

    def delete_structure_by_name(
        self, chat_id: str, name: str, location_name: str = ""
    ) -> bool:
        clean_name = (name or "").strip()
        if not clean_name:
            return False
        name_fold = clean_name.casefold()
        loc_fold = (location_name or "").strip().casefold()
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT id, name, location_name FROM story_structures WHERE chat_id = ?",
                (chat_id,),
            ).fetchall()
            target_id = None
            for r in rows:
                if (r["name"] or "").strip().casefold() == name_fold:
                    if not loc_fold or (r["location_name"] or "").strip().casefold() == loc_fold:
                        target_id = r["id"]
                        break
            if not target_id:
                # Fallback: match by name ignoring location if location differed slightly
                for r in rows:
                    if (r["name"] or "").strip().casefold() == name_fold:
                        target_id = r["id"]
                        break
        if not target_id:
            return False
        return self.delete_structure(chat_id, target_id)

    def upsert_structure_zone(
        self,
        chat_id: str,
        structure_id: str,
        *,
        name: str,
        floor: str = "",
        description: str = "",
        features: str = "",
        pos_x: float | None = None,
        pos_y: float | None = None,
        zone_id: str | None = None,
    ) -> dict[str, Any]:
        clean_name = (name or "").strip()[:100]
        if not clean_name:
            raise ValueError("Название зоны не может быть пустым")
        with self._connect() as conn:
            existing = None
            if zone_id:
                existing = conn.execute(
                    "SELECT * FROM story_structure_zones WHERE id = ? AND structure_id = ? AND chat_id = ?",
                    (zone_id, structure_id, chat_id),
                ).fetchone()
            if existing is None:
                rows = conn.execute(
                    "SELECT * FROM story_structure_zones WHERE structure_id = ? AND chat_id = ?",
                    (structure_id, chat_id),
                ).fetchall()
                existing = next(
                    (r for r in rows if (r["name"] or "").strip().casefold() == clean_name.casefold()),
                    None,
                )
            if existing:
                old_name = existing["name"]
                final_floor = floor.strip()[:60] if floor != "" else (existing["floor"] or "")
                final_desc = description.strip()[:400] if description != "" else (existing["description"] or "")
                final_feat = features.strip()[:300] if features != "" else (existing["features"] or "")
                final_x = pos_x if pos_x is not None else existing["pos_x"]
                final_y = pos_y if pos_y is not None else existing["pos_y"]
                conn.execute(
                    """
                    UPDATE story_structure_zones
                    SET name = ?, floor = ?, description = ?, features = ?, pos_x = ?, pos_y = ?
                    WHERE id = ?
                    """,
                    (clean_name, final_floor, final_desc, final_feat, final_x, final_y, existing["id"]),
                )
                if old_name != clean_name:
                    conn.execute(
                        "UPDATE story_structure_zone_edges SET from_zone = ? WHERE structure_id = ? AND from_zone = ?",
                        (clean_name, structure_id, old_name),
                    )
                    conn.execute(
                        "UPDATE story_structure_zone_edges SET to_zone = ? WHERE structure_id = ? AND to_zone = ?",
                        (clean_name, structure_id, old_name),
                    )
                row = conn.execute("SELECT * FROM story_structure_zones WHERE id = ?", (existing["id"],)).fetchone()
                return dict(row)

            zid = uuid.uuid4().hex
            conn.execute(
                """
                INSERT INTO story_structure_zones (
                    id, chat_id, structure_id, name, floor, description, features, pos_x, pos_y
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    zid,
                    chat_id,
                    structure_id,
                    clean_name,
                    floor.strip()[:60],
                    description.strip()[:400],
                    features.strip()[:300],
                    pos_x,
                    pos_y,
                ),
            )
            row = conn.execute("SELECT * FROM story_structure_zones WHERE id = ?", (zid,)).fetchone()
            return dict(row)

    def delete_structure_zone(self, chat_id: str, structure_id: str, zone_id: str) -> bool:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT name FROM story_structure_zones WHERE id = ? AND structure_id = ? AND chat_id = ?",
                (zone_id, structure_id, chat_id),
            ).fetchone()
            if not row:
                return False
            zname = row["name"]
            conn.execute(
                "DELETE FROM story_structure_zone_edges WHERE structure_id = ? AND (from_zone = ? OR to_zone = ?)",
                (structure_id, zname, zname),
            )
            cur = conn.execute(
                "DELETE FROM story_structure_zones WHERE id = ? AND structure_id = ? AND chat_id = ?",
                (zone_id, structure_id, chat_id),
            )
            return cur.rowcount > 0

    def upsert_structure_zone_edge(
        self,
        chat_id: str,
        structure_id: str,
        *,
        from_zone: str,
        to_zone: str,
        connection_type: str = "проход",
        is_locked: bool = False,
        is_one_way: bool = False,
        note: str = "",
        edge_id: str | None = None,
    ) -> dict[str, Any]:
        fz = (from_zone or "").strip()[:100]
        tz = (to_zone or "").strip()[:100]
        if not fz or not tz or fz.casefold() == tz.casefold():
            raise ValueError("Нужно указать две разные зоны для прохода")
        ctype = (connection_type or "проход").strip()[:50] or "проход"
        with self._connect() as conn:
            existing = None
            if edge_id:
                existing = conn.execute(
                    "SELECT * FROM story_structure_zone_edges WHERE id = ? AND structure_id = ? AND chat_id = ?",
                    (edge_id, structure_id, chat_id),
                ).fetchone()
            if existing is None:
                rows = conn.execute(
                    "SELECT * FROM story_structure_zone_edges WHERE structure_id = ? AND chat_id = ?",
                    (structure_id, chat_id),
                ).fetchall()
                existing = next(
                    (
                        r for r in rows
                        if (
                            (r["from_zone"].casefold() == fz.casefold() and r["to_zone"].casefold() == tz.casefold())
                            or (not is_one_way and not r["is_one_way"] and r["from_zone"].casefold() == tz.casefold() and r["to_zone"].casefold() == fz.casefold())
                        )
                    ),
                    None,
                )
            if existing:
                conn.execute(
                    """
                    UPDATE story_structure_zone_edges
                    SET from_zone = ?, to_zone = ?, connection_type = ?, is_locked = ?, is_one_way = ?, note = ?
                    WHERE id = ?
                    """,
                    (fz, tz, ctype, int(bool(is_locked)), int(bool(is_one_way)), (note or "").strip()[:200], existing["id"]),
                )
                row = conn.execute("SELECT * FROM story_structure_zone_edges WHERE id = ?", (existing["id"],)).fetchone()
            else:
                eid = uuid.uuid4().hex
                conn.execute(
                    """
                    INSERT INTO story_structure_zone_edges (
                        id, chat_id, structure_id, from_zone, to_zone, connection_type, is_locked, is_one_way, note
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (eid, chat_id, structure_id, fz, tz, ctype, int(bool(is_locked)), int(bool(is_one_way)), (note or "").strip()[:200]),
                )
                row = conn.execute("SELECT * FROM story_structure_zone_edges WHERE id = ?", (eid,)).fetchone()
            d = dict(row)
            d["is_locked"] = bool(d.get("is_locked", 0))
            d["is_one_way"] = bool(d.get("is_one_way", 0))
            return d

    def delete_structure_zone_edge(self, chat_id: str, structure_id: str, edge_id: str) -> bool:
        with self._connect() as conn:
            cur = conn.execute(
                "DELETE FROM story_structure_zone_edges WHERE id = ? AND structure_id = ? AND chat_id = ?",
                (edge_id, structure_id, chat_id),
            )
            return cur.rowcount > 0
