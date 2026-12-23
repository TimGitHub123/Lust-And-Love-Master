from __future__ import annotations

import asyncio
import json
import re
import time
from datetime import datetime
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import StreamingResponse

from ..auth import verify_password
from ..config import Settings
from ..gemini_cli_engine import (
    SERVICE_DEFAULT_MODEL,
    SUPPORTED_API_SERVICES,
    SUPPORTED_API_SERVICE_IDS,
    SUPPORTED_API_SERVICE_MAP,
    active_gemini_user_ctx,
    get_service_meta,
    mask_api_key,
    validate_api_key,
    validate_model_id,
    validate_proxy_url,
    validate_service_id,
)
from ..mailer import is_smtp_configured, send_verification_code
from ..queue_manager import QueueFullError
from ..schemas import *  # noqa: F401,F403
from ..story_engine import (
    analyze_story_turn,
    build_story_system_prompt,
    enhance_story_setup,
    extract_story_from_import,
    format_story_user_message,
    has_story_meta_leak,
    normalize_character_tag,
    sanitize_story_output,
    strip_echoed_prefix,
    validate_story_response,
    generate_graph_entity,
    generate_structure_type_with_ai,
    generate_wizard_suggestions,
    narrate_graph_changes,
    regenerate_characters_and_opening,
    relationship_label_for,
    summarize_story_chunk,
)
from ..story_importer import (fetch_chatgpt_share_url, parse_import_payload, validate_chatgpt_share_url)
from ..web_search import (format_search_context, search_web)
from .deps import (
    AUTO_SUMMARIZE_THRESHOLD,
    CURRENT_LEGAL_VERSION,
    AppContext,
    RECENT_STORY_WINDOW,
    SESSION_COOKIE,
    STORY_TURN_MAX_TOKENS,
    auto_title,
    is_https,
    normalize_email as _normalize_email,
    validate_password as _validate_password,
)

def build_world_graph_router(ctx: AppContext) -> APIRouter:
    router = APIRouter()
    cfg = ctx.cfg
    db = ctx.db
    llm = ctx.llm
    gen_queue = ctx.gen_queue
    llama_mgr = ctx.llama_mgr
    gemini_cli_mgr = ctx.gemini_cli_mgr
    logic_llm = ctx.logic_llm
    model_router = ctx.model_router
    world_worker = ctx.world_worker
    get_current_user = ctx.get_current_user
    _client_ip = ctx.client_ip
    _check_rate_limit = ctx.check_rate_limit
    _is_direct_localhost = ctx.is_direct_localhost
    _require_localhost = ctx.require_localhost
    _bind_user_gemini_context = ctx.bind_user_gemini_context
    _set_session_cookie = ctx.set_session_cookie

    # ---------- Story Characters & Manual Chronicle ----------

    @router.get("/api/chats/{chat_id}/characters")
    async def list_characters(
        chat_id: str,
        user: dict[str, Any] = Depends(get_current_user),
    ) -> list[dict[str, Any]]:
        if not db.get_chat(chat_id, user["id"]):
            raise HTTPException(status_code=404, detail="Чат не найден")
        return db.list_characters(chat_id)

    @router.post("/api/chats/{chat_id}/characters", status_code=201)
    async def create_or_upsert_character(
        chat_id: str,
        body: CharacterUpsertRequest,
        user: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, Any]:
        if not db.get_chat(chat_id, user["id"]):
            raise HTTPException(status_code=404, detail="Чат не найден")
        ch = db.upsert_character(
            chat_id,
            name=body.name,
            role=body.role,
            mood=body.mood,
            relationship=body.relationship,
            relationship_label=relationship_label_for(body.relationship),
            tag=normalize_character_tag(body.tag, body.role, body.notes),
            traits=body.traits,
            notes=body.notes,
            is_alive=body.is_alive,
            location_name=body.location_name,
            structure_name=body.structure_name,
            zone_name=body.zone_name,
            appearance=body.appearance,
            outfit=body.outfit,
            hairstyle=body.hairstyle,
            physical_state=body.physical_state,
        )
        if body.location_name.strip():
            db.upsert_location(chat_id, name=body.location_name.strip())
        return ch

    @router.patch("/api/chats/{chat_id}/characters/{character_id}")
    async def patch_character(
        chat_id: str,
        character_id: str,
        body: CharacterUpdateRequest,
        user: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, Any]:
        if not db.get_chat(chat_id, user["id"]):
            raise HTTPException(status_code=404, detail="Чат не найден")
        rel_label = (
            relationship_label_for(body.relationship)
            if body.relationship is not None
            else None
        )
        updated = db.update_character(
            chat_id,
            character_id,
            name=body.name,
            role=body.role,
            mood=body.mood,
            relationship=body.relationship,
            relationship_label=rel_label,
            tag=(
                normalize_character_tag(body.tag, body.role or "", body.notes or "")
                if body.tag is not None
                else None
            ),
            traits=body.traits,
            notes=body.notes,
            is_alive=body.is_alive,
            location_name=body.location_name,
            structure_name=body.structure_name,
            zone_name=body.zone_name,
            appearance=body.appearance,
            outfit=body.outfit,
            hairstyle=body.hairstyle,
            physical_state=body.physical_state,
        )
        if updated and body.location_name and body.location_name.strip():
            db.upsert_location(chat_id, name=body.location_name.strip())
        if not updated:
            raise HTTPException(status_code=404, detail="Персонаж не найден")
        return updated

    @router.delete("/api/chats/{chat_id}/characters/{character_id}")
    async def delete_character(
        chat_id: str,
        character_id: str,
        user: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, bool]:
        if not db.get_chat(chat_id, user["id"]):
            raise HTTPException(status_code=404, detail="Чат не найден")
        ok = db.delete_character(chat_id, character_id)
        if not ok:
            raise HTTPException(status_code=404, detail="Персонаж не найден")
        return {"deleted": True}

    @router.get("/api/chats/{chat_id}/world-graph")
    async def get_chat_world_graph(
        chat_id: str,
        user: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, Any]:
        if not db.get_chat(chat_id, user["id"]):
            raise HTTPException(status_code=404, detail="Чат не найден")
        return db.get_world_graph(chat_id)

    @router.post("/api/chats/{chat_id}/character-edges", status_code=201)
    async def upsert_chat_character_edge(
        chat_id: str,
        body: CharacterEdgeUpsertRequest,
        user: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, Any]:
        if not db.get_chat(chat_id, user["id"]):
            raise HTTPException(status_code=404, detail="Чат не найден")
        edge = db.upsert_character_edge(
            chat_id,
            source_name=body.source_name,
            target_name=body.target_name,
            weight=body.weight,
            relation_label=body.relation_label,
            notes=body.notes,
        )
        if not edge:
            raise HTTPException(status_code=400, detail="Укажите двух разных персонажей.")
        return edge

    @router.delete("/api/chats/{chat_id}/character-edges/{edge_id}")
    async def delete_chat_character_edge(
        chat_id: str,
        edge_id: str,
        user: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, bool]:
        if not db.get_chat(chat_id, user["id"]):
            raise HTTPException(status_code=404, detail="Чат не найден")
        ok = db.delete_character_edge(chat_id, edge_id)
        if not ok:
            raise HTTPException(status_code=404, detail="Связь не найдена")
        return {"deleted": True}

    @router.post("/api/chats/{chat_id}/locations", status_code=201)
    async def upsert_chat_location(
        chat_id: str,
        body: LocationUpsertRequest,
        user: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, Any]:
        if not db.get_chat(chat_id, user["id"]):
            raise HTTPException(status_code=404, detail="Чат не найден")
        loc = db.upsert_location(
            chat_id,
            name=body.name,
            description=body.description,
            atmosphere=body.atmosphere,
        )
        if not loc:
            raise HTTPException(status_code=400, detail="Некорректное название локации.")
        return loc

    @router.put("/api/chats/{chat_id}/locations/{location_id}")
    async def update_chat_location(
        chat_id: str,
        location_id: str,
        body: LocationUpsertRequest,
        user: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, Any]:
        if not db.get_chat(chat_id, user["id"]):
            raise HTTPException(status_code=404, detail="Чат не найден")
        if not body.name.strip():
            raise HTTPException(status_code=400, detail="Некорректное название локации.")
        try:
            location = db.update_location(
                chat_id, location_id, name=body.name, description=body.description, atmosphere=body.atmosphere
            )
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        if not location:
            raise HTTPException(status_code=404, detail="Локация не найдена")
        return location

    @router.delete("/api/chats/{chat_id}/locations/{location_id}")
    async def delete_chat_location(
        chat_id: str,
        location_id: str,
        user: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, bool]:
        if not db.get_chat(chat_id, user["id"]):
            raise HTTPException(status_code=404, detail="Чат не найден")
        ok = db.delete_location(chat_id, location_id)
        if not ok:
            raise HTTPException(status_code=404, detail="Локация не найдена")
        return {"deleted": True}

    @router.post("/api/chats/{chat_id}/location-edges", status_code=201)
    async def upsert_chat_location_edge(
        chat_id: str,
        body: LocationEdgeUpsertRequest,
        user: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, Any]:
        if not db.get_chat(chat_id, user["id"]):
            raise HTTPException(status_code=404, detail="Чат не найден")
        le = db.upsert_location_edge(
            chat_id,
            from_location=body.from_location,
            to_location=body.to_location,
            travel_note=body.travel_note,
        )
        if not le:
            raise HTTPException(status_code=400, detail="Укажите две разные локации.")
        return le

    @router.delete("/api/chats/{chat_id}/location-edges/{edge_id}")
    async def delete_chat_location_edge(
        chat_id: str,
        edge_id: str,
        user: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, bool]:
        if not db.get_chat(chat_id, user["id"]):
            raise HTTPException(status_code=404, detail="Чат не найден")
        ok = db.delete_location_edge(chat_id, edge_id)
        if not ok:
            raise HTTPException(status_code=404, detail="Переход не найден")
        return {"deleted": True}

    # --- Библиотека типов структур и внутренние структуры локаций (v4.5.0) ---

    @router.get("/api/structure-types")
    async def list_all_structure_types(
        user: dict[str, Any] = Depends(get_current_user),
    ) -> list[dict[str, Any]]:
        return db.list_structure_types()

    @router.post("/api/structure-types", status_code=201)
    async def upsert_custom_structure_type(
        body: StructureTypeUpsertRequest,
        user: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, Any]:
        tkey = (body.type_key or "").strip()
        if not tkey:
            slug = re.sub(r"[^a-z0-9]+", "_", body.name.lower()).strip("_")[:48]
            tkey = f"custom_{slug or int(time.time())}"
        st_type = db.upsert_structure_type(
            type_key=tkey,
            name=body.name.strip(),
            category=body.category.strip() or "custom",
            description=body.description.strip(),
            fixed_traits=body.fixed_traits,
            default_zones=body.default_zones,
            default_edges=body.default_edges,
            is_builtin=False,
        )
        return st_type

    @router.post("/api/chats/{chat_id}/structure-types/generate", status_code=201)
    async def generate_and_save_structure_type(
        chat_id: str,
        body: StructureTypeGenerateRequest,
        user: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, Any]:
        chat = db.get_chat(chat_id, user["id"])
        if not chat:
            raise HTTPException(status_code=404, detail="Чат не найден")
        try:
            gen = await generate_structure_type_with_ai(
                logic_llm,
                type_name=body.type_name.strip(),
                user_prompt=body.prompt.strip(),
                world_setting=chat.get("world_setting") or "",
            )
        except Exception as exc:
            raise HTTPException(
                status_code=502,
                detail=f"Не удалось сгенерировать тип структуры: {exc}",
            ) from exc

        saved_type = db.upsert_structure_type(
            type_key=gen["type_key"],
            name=gen["name"],
            category=gen.get("category") or "custom",
            description=gen.get("description") or "",
            fixed_traits=gen.get("fixed_traits") or {},
            default_zones=gen.get("default_zones") or [],
            default_edges=gen.get("default_edges") or [],
            is_builtin=False,
        )

        created_structure = None
        inst_name = body.instantiate_name.strip()
        loc_name = body.location_name.strip()
        if inst_name:
            if loc_name:
                db.upsert_location(chat_id, name=loc_name)
            created_structure = db.instantiate_structure_from_type(
                chat_id,
                name=inst_name,
                location_name=loc_name,
                type_key=saved_type["type_key"],
            )
        return {
            "structure_type": saved_type,
            "structure": created_structure,
        }

    @router.get("/api/chats/{chat_id}/structures")
    async def list_chat_structures(
        chat_id: str,
        user: dict[str, Any] = Depends(get_current_user),
    ) -> list[dict[str, Any]]:
        if not db.get_chat(chat_id, user["id"]):
            raise HTTPException(status_code=404, detail="Чат не найден")
        return db.list_structures(chat_id)

    @router.post("/api/chats/{chat_id}/structures", status_code=201)
    async def create_or_upsert_chat_structure(
        chat_id: str,
        body: StructureUpsertRequest,
        user: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, Any]:
        if not db.get_chat(chat_id, user["id"]):
            raise HTTPException(status_code=404, detail="Чат не найден")
        loc_clean = body.location_name.strip()
        if loc_clean:
            db.upsert_location(chat_id, name=loc_clean)
        if body.from_template and body.type_key.strip():
            st = db.instantiate_structure_from_type(
                chat_id,
                name=body.name.strip(),
                location_name=loc_clean,
                type_key=body.type_key.strip(),
                description=body.description.strip(),
                custom_properties=body.properties or None,
            )
        else:
            st = db.upsert_structure(
                chat_id,
                name=body.name.strip(),
                location_name=loc_clean,
                type_key=body.type_key.strip(),
                type_name=body.type_name.strip(),
                description=body.description.strip(),
                properties=body.properties or None,
            )
        if not st:
            raise HTTPException(status_code=400, detail="Не удалось создать структуру.")
        sid = st["id"]
        if body.zones:
            for z_item in body.zones[:16]:
                if isinstance(z_item, dict) and str(z_item.get("name") or "").strip():
                    db.upsert_structure_zone(
                        chat_id,
                        sid,
                        name=str(z_item["name"]).strip()[:100],
                        floor=str(z_item.get("floor") or "").strip()[:60],
                        description=str(z_item.get("description") or "").strip()[:320],
                        features=str(z_item.get("features") or "").strip()[:240],
                    )
        if body.zone_edges:
            for ze_item in body.zone_edges[:24]:
                if isinstance(ze_item, dict):
                    fz = str(ze_item.get("from_zone") or "").strip()[:100]
                    tz = str(ze_item.get("to_zone") or "").strip()[:100]
                    if fz and tz and fz.casefold() != tz.casefold():
                        db.upsert_structure_zone_edge(
                            chat_id,
                            sid,
                            from_zone=fz,
                            to_zone=tz,
                            connection_type=str(ze_item.get("connection_type") or "проход").strip()[:50],
                            is_locked=bool(ze_item.get("is_locked", False)),
                            is_one_way=bool(ze_item.get("is_one_way", False)),
                            note=str(ze_item.get("note") or "").strip()[:180],
                        )
        if body.zones or body.zone_edges:
            st = db.get_structure(chat_id, sid) or st
        return st

    @router.patch("/api/chats/{chat_id}/structures/{structure_id}")
    async def update_chat_structure(
        chat_id: str,
        structure_id: str,
        body: StructureUpsertRequest,
        user: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, Any]:
        if not db.get_chat(chat_id, user["id"]):
            raise HTTPException(status_code=404, detail="Чат не найден")
        existing = db.get_structure(chat_id, structure_id)
        if not existing:
            raise HTTPException(status_code=404, detail="Структура не найдена")
        loc_clean = body.location_name.strip()
        if loc_clean:
            db.upsert_location(chat_id, name=loc_clean)
        updated = db.upsert_structure(
            chat_id,
            name=body.name.strip(),
            location_name=loc_clean,
            type_key=body.type_key.strip() or existing.get("type_key", ""),
            type_name=body.type_name.strip() or existing.get("type_name", ""),
            description=body.description.strip(),
            properties=body.properties,
            structure_id=structure_id,
        )
        return updated

    @router.delete("/api/chats/{chat_id}/structures/{structure_id}")
    async def delete_chat_structure(
        chat_id: str,
        structure_id: str,
        user: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, bool]:
        if not db.get_chat(chat_id, user["id"]):
            raise HTTPException(status_code=404, detail="Чат не найден")
        ok = db.delete_structure(chat_id, structure_id)
        if not ok:
            raise HTTPException(status_code=404, detail="Структура не найдена")
        return {"deleted": True}

    @router.post("/api/chats/{chat_id}/structures/{structure_id}/zones", status_code=201)
    async def upsert_chat_structure_zone(
        chat_id: str,
        structure_id: str,
        body: StructureZoneUpsertRequest,
        user: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, Any]:
        if not db.get_chat(chat_id, user["id"]):
            raise HTTPException(status_code=404, detail="Чат не найден")
        if not db.get_structure(chat_id, structure_id):
            raise HTTPException(status_code=404, detail="Структура не найдена")
        z = db.upsert_structure_zone(
            chat_id,
            structure_id,
            name=body.name.strip(),
            floor=body.floor.strip(),
            description=body.description.strip(),
            features=body.features.strip(),
            pos_x=body.pos_x,
            pos_y=body.pos_y,
            zone_id=body.zone_id,
        )
        if not z:
            raise HTTPException(status_code=400, detail="Некорректное название зоны.")
        return z

    @router.delete("/api/chats/{chat_id}/structures/{structure_id}/zones/{zone_id}")
    async def delete_chat_structure_zone(
        chat_id: str,
        structure_id: str,
        zone_id: str,
        user: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, bool]:
        if not db.get_chat(chat_id, user["id"]):
            raise HTTPException(status_code=404, detail="Чат не найден")
        ok = db.delete_structure_zone(chat_id, structure_id, zone_id)
        if not ok:
            raise HTTPException(status_code=404, detail="Зона не найдена")
        return {"deleted": True}

    @router.post("/api/chats/{chat_id}/structures/{structure_id}/edges", status_code=201)
    async def upsert_chat_structure_edge(
        chat_id: str,
        structure_id: str,
        body: StructureZoneEdgeUpsertRequest,
        user: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, Any]:
        if not db.get_chat(chat_id, user["id"]):
            raise HTTPException(status_code=404, detail="Чат не найден")
        if not db.get_structure(chat_id, structure_id):
            raise HTTPException(status_code=404, detail="Структура не найдена")
        edge = db.upsert_structure_zone_edge(
            chat_id,
            structure_id,
            from_zone=body.from_zone.strip(),
            to_zone=body.to_zone.strip(),
            connection_type=body.connection_type.strip() or "проход",
            is_locked=body.is_locked,
            is_one_way=body.is_one_way,
            note=body.note.strip(),
            edge_id=body.edge_id,
        )
        if not edge:
            raise HTTPException(status_code=400, detail="Укажите две разные зоны.")
        return edge

    @router.delete("/api/chats/{chat_id}/structures/{structure_id}/edges/{edge_id}")
    async def delete_chat_structure_edge(
        chat_id: str,
        structure_id: str,
        edge_id: str,
        user: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, bool]:
        if not db.get_chat(chat_id, user["id"]):
            raise HTTPException(status_code=404, detail="Чат не найден")
        ok = db.delete_structure_zone_edge(chat_id, structure_id, edge_id)
        if not ok:
            raise HTTPException(status_code=404, detail="Проход не найден")
        return {"deleted": True}

    @router.put("/api/chats/{chat_id}/clock")
    async def update_chat_clock(
        chat_id: str,
        body: StoryClockUpdateRequest,
        user: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, Any]:
        if not db.get_chat(chat_id, user["id"]):
            raise HTTPException(status_code=404, detail="Чат не найден")
        return db.upsert_story_clock(
            chat_id,
            day_number=body.day_number,
            weekday=body.weekday,
            time_of_day=body.time_of_day,
            exact_time=body.exact_time,
            weather=body.weather,
            season=body.season,
        )

    @router.post("/api/chats/{chat_id}/secrets", status_code=201)
    async def upsert_chat_secret(
        chat_id: str,
        body: StorySecretUpsertRequest,
        user: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, Any]:
        if not db.get_chat(chat_id, user["id"]):
            raise HTTPException(status_code=404, detail="Чат не найден")
        sec = db.upsert_story_secret(
            chat_id,
            fact=body.fact,
            known_by=body.known_by,
            hidden_from=body.hidden_from,
        )
        if not sec:
            raise HTTPException(status_code=400, detail="Укажите текст факта или секрета")
        return sec

    @router.delete("/api/chats/{chat_id}/secrets/{secret_id}")
    async def delete_chat_secret(
        chat_id: str,
        secret_id: str,
        user: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, bool]:
        if not db.get_chat(chat_id, user["id"]):
            raise HTTPException(status_code=404, detail="Чат не найден")
        if not db.delete_story_secret(chat_id, secret_id):
            raise HTTPException(status_code=404, detail="Секрет не найден")
        return {"deleted": True}

    @router.post("/api/chats/{chat_id}/plot-threads", status_code=201)
    async def upsert_chat_plot_thread(
        chat_id: str,
        body: PlotThreadUpsertRequest,
        user: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, Any]:
        if not db.get_chat(chat_id, user["id"]):
            raise HTTPException(status_code=404, detail="Чат не найден")
        th = db.upsert_plot_thread(
            chat_id,
            title=body.title,
            status=body.status,
            deadline_day=body.deadline_day,
            involved_characters=body.involved_characters,
            next_beat=body.next_beat,
        )
        if not th:
            raise HTTPException(status_code=400, detail="Укажите название сюжетной линии")
        return th

    @router.delete("/api/chats/{chat_id}/plot-threads/{thread_id}")
    async def delete_chat_plot_thread(
        chat_id: str,
        thread_id: str,
        user: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, bool]:
        if not db.get_chat(chat_id, user["id"]):
            raise HTTPException(status_code=404, detail="Чат не найден")
        if not db.delete_plot_thread(chat_id, thread_id):
            raise HTTPException(status_code=404, detail="Сюжетная линия не найдена")
        return {"deleted": True}

    @router.post("/api/chats/{chat_id}/items", status_code=201)
    async def upsert_chat_item(
        chat_id: str,
        body: StoryItemUpsertRequest,
        user: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, Any]:
        if not db.get_chat(chat_id, user["id"]):
            raise HTTPException(status_code=404, detail="Чат не найден")
        it = db.upsert_story_item(
            chat_id,
            name=body.name,
            owner_type=body.owner_type,
            owner_name=body.owner_name,
            state=body.state,
            significance=body.significance,
        )
        if not it:
            raise HTTPException(status_code=400, detail="Укажите название предмета")
        return it

    @router.delete("/api/chats/{chat_id}/items/{item_id}")
    async def delete_chat_item(
        chat_id: str,
        item_id: str,
        user: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, bool]:
        if not db.get_chat(chat_id, user["id"]):
            raise HTTPException(status_code=404, detail="Чат не найден")
        if not db.delete_story_item(chat_id, item_id):
            raise HTTPException(status_code=404, detail="Предмет не найден")
        return {"deleted": True}

    @router.delete("/api/chats/{chat_id}/episodes/{episode_id}")
    async def delete_chat_episode(
        chat_id: str,
        episode_id: str,
        user: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, bool]:
        if not db.get_chat(chat_id, user["id"]):
            raise HTTPException(status_code=404, detail="Чат не найден")
        if not db.delete_story_episode(chat_id, episode_id):
            raise HTTPException(status_code=404, detail="Эпизод не найден")
        return {"deleted": True}


    return router
