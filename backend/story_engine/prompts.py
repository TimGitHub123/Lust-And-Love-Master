from __future__ import annotations

import re
from typing import Any

from .characters import (
    CHARACTER_TAGS,
    _format_char_attributes,
    normalize_character_tag,
    orientation_prompt_rule,
    relationship_label_for,
)
from .turns import TURN_FREQUENCY_INSTRUCTIONS, TURN_FREQUENCY_SHORT_HINTS


def _estimate_tokens(text: str) -> int:
    """Быстрая оценка токенов для русского/смешанного текста (~3.2 символа на токен)."""
    if not text:
        return 0
    return max(1, int(len(text) / 3.2))


def _trim_section_to_budget(text: str, max_tokens: int) -> str:
    if max_tokens <= 20:
        return ""
    max_chars = int(max_tokens * 3.2)
    if len(text) <= max_chars:
        return text
    lines = text.splitlines()
    kept: list[str] = []
    used = 0
    for line in lines:
        if used + len(line) + 1 > max_chars - 24:
            break
        kept.append(line)
        used += len(line) + 1
    if not kept:
        return text[: max_chars - 3].rstrip() + "…"
    return "\n".join(kept) + "\n…(сокращено по бюджету контекста)"


def build_story_system_prompt(
    chat: dict[str, Any],
    characters: list[dict[str, Any]],
    world_graph: dict[str, Any] | None = None,
    relevant_episodes: list[dict[str, Any]] | None = None,
    max_prompt_tokens: int = 2300,
    director_brief: str = "",
) -> str:
    """Собирает системный промпт для интерактивной истории с графом отношений, графом локаций и таблицей атрибутов."""
    sections: list[str] = []

    base_prompt = (chat.get("system_prompt") or "").strip()
    if base_prompt:
        sections.append(base_prompt)

    turn_freq = chat.get("turn_frequency") or "auto"
    pace_rule = TURN_FREQUENCY_INSTRUCTIONS.get(turn_freq, TURN_FREQUENCY_INSTRUCTIONS["auto"])

    sections.append(
        "Ты выступаешь в роли ведущего интерактивной романтической, любовной и чувственной (включая эротические сцены по ходу сюжета) истории.\n"
        "ОБЯЗАТЕЛЬНЫЕ ПРАВИЛА ПОВЕСТВОВАНИЯ:\n"
        "1. АБСОЛЮТНЫЙ ЗАПРЕТ ИГРЫ ЗА ГЛАВНУЮ ГЕРОИНЮ (ПОЛЬЗОВАТЕЛЯ): НИКОГДА не пиши за главную героиню ([ГГ]) её реплики, мысли, внутренние чувства, монологи, решения, согласие/отказ или добровольные действия (даже мелкие вроде «ты кивнула», «ты обернулась», «она понимает», «она решает», «она чувствует гнев»)! "
        "ЗАПРЕЩЕНО переключаться на 3-е лицо и описывать её поступки или переживания по имени. ВСЕ добровольные действия, решения и слова ГГ принадлежат ИСКЛЮЧИТЕЛЬНО пользователю.\n"
        "   - ЕДИНСТВЕННЫЕ ИСКЛЮЧЕНИЯ, когда ты можешь описать, что происходит с героиней: (а) прямые действия других персонажей (NPC) по отношению к ней — включая прикосновения, удержание, силовые/насильственные действия, когда NPC сам воздействует на героиню; (б) неожиданные внешние события и обстоятельства непреодолимой силы (поскользнулась и упала, потеряла равновесие от толчка, внезапный удар, обрушение и т.п.).\n"
        "   - Показав реакцию окружения и слова/поступки NPC, ОБЯЗАТЕЛЬНО сразу останови текст и передай ход пользователю.\n"
        "2. АБСОЛЮТНЫЙ ПРИОРИТЕТ ИГРОКА И ИЗМЕНЕНИЯ КАНОНА: Последнее сообщение пользователя (действие, реплика, обычный ввод или режиссёрское указание) ВСЕГДА имеет высший приоритет над исходной завязкой, прежним планом сцены и твоими догадками. "
        "НИКОГДА не игнорируй ход игрока и не веди сюжет по своим рельсам вопреки его словам! "
        "Если пользователь даёт прямое указание изменить сюжет, характер, отношения, локацию или исход сцены — немедленно прими это как новый канон.\n"
        "3. ОПОРА НА ФОРМАЛЬНЫЙ ГРАФ МИРА (ЛОКАЦИИ, ОТНОШЕНИЯ, АТРИБУТЫ): Вместо догадок строго опирайся на таблицы и графы ниже: "
        "(а) персонажи физически находятся в указанных локациях, структурах (зданиях/улицах/лесах) и внутренних зонах (комнатах/этажах) — герои из другой локации, другого здания или другой комнаты/зоны НЕ слышат тихую речь, НЕ могут продолжать разговор лицом к лицу и НЕ могут физически взаимодействовать с ГГ, пока явно не пройдут по существующим проходам (дверям, лестницам, выходам) и не окажутся в её зоне (например, если ГГ выпрыгнула в окно, оставшиеся в комнате теряют с ней контакт, пока не спустятся и не найдут её); "
        "(б) строго соблюдай таблицу атрибутов каждого персонажа (одежда, причёска, внешность, состояние, настроение, характер); "
        "(в) соблюдай веса рёбер в графе отношений (как с ГГ, так и между NPC); "
        "(г) ПОГИБШИЕ персонажи исключены из мира — никогда не воскрешай их и не выводи в сцену; "
        "(д) соблюдай игровые часы и погоду, матрицу секретов (персонажи из списка НЕ ЗНАЮТ не могут упоминать чужие тайны — запрет метагейминга!), открытые сюжетные обещания и единого владельца каждого предмета.\n"
        "4. Пользователь ВСЕГДА играет за главную героиню — девушку. Она является единственным центром истории. Обращайся к ней от 2-го лица в женском роде («перед тобой», «он смотрит на тебя», «его рука касается твоей талии»), описывая внешнее воздействие на неё, но НЕ приписывая ей ответные действия или слова.\n"
        f"   {orientation_prompt_rule(chat.get('protagonist_orientation', 'men'))}\n"
        "5. Развивай историю шаг за шагом и логично. Если героиня молчит или бездействует (кнопка «Продолжить сцену»), описывай, как реагируют на её паузу присутствующие рядом NPC — всё равно НЕ совершая действий за саму героиню.\n"
        "6. Пиши и размышляй СТРОГО на литературном русском языке (или на английском, если игрок пишет на английском). Никогда не переходи на украинский, китайский или другие языки, не используй суржик и буквы і, ї, є, ґ.\n"
        "7. Пиши живо, чувственно, эмоционально и атмосферно: раскрывай взгляды, прикосновения, напряжение, мимику и подтекст. Действия и описания выделяй *курсивом*, реплики персонажей — в диалоговой форме.\n"
        f"8. {pace_rule}\n\n"
        "9. ЧИСТОТА ТЕКСТА И ЗАПРЕТ ПОВТОРОВ: НИКОГДА не пересказывай заново вводную сцену, обстановку или действие игрока — начинай СРАЗУ с новой реакции NPC и мира. "
        "НЕ задавай в конце вопросов ведущего вроде «Что будешь делать?» и НИКОГДА не копируй в ответ пункты правил, системные пояснения, теги в квадратных скобках или инструкции — выводи ТОЛЬКО чистый художественный текст сцены. "
        "Понимай составной формат ходов игрока молча (в одном сообщении могут сочетаться сразу несколько блоков): звёздочки означают физическое действие ИЛИ внутренние мысли героини (если описана только мысль без внешнего действия — NPC её НЕ слышат и не умеют читать мысли!), кавычки — её реплику вслух, а пометка режиссёра — прямой приказ ведущему изменить сцену/поведение NPC, который нужно выполнить немедленно, не упоминая само указание в тексте."
    )

    world = (chat.get("world_setting") or "").strip()
    if world:
        sections.append(f"## Мир и завязка сюжета\n{world}")

    all_chars = characters or []
    protag_char = next((c for c in all_chars if c.get("tag") == "protagonist"), None)
    alive_npcs = [c for c in all_chars if c.get("tag") != "protagonist" and c.get("is_alive", True)]
    dead_npcs = [c for c in all_chars if c.get("tag") != "protagonist" and not c.get("is_alive", True)]
    alive_names_fold = {(c.get("name") or "").strip().casefold() for c in all_chars if c.get("is_alive", True)}

    protagonist = (chat.get("protagonist_profile") or "").strip()
    protag_block_lines: list[str] = []
    if protag_char:
        p_role = f" ({protag_char['role']})" if protag_char.get("role") else ""
        p_traits = ", ".join(protag_char.get("traits") or [])
        p_mood = (protag_char.get("mood") or "").strip()
        p_attrs = _format_char_attributes(protag_char)
        p_notes = (protag_char.get("notes") or "").strip()
        protag_block_lines.append(
            f"Карточка [ГГ] (ПОЛЬЗОВАТЕЛЬ — ЗА НЕЁ НЕ ГОВОРИТЬ И НЕ ДЕЙСТВОВАТЬ!): **{protag_char['name']}**{p_role}"
            + (f" | настроение: {p_mood}" if p_mood else "")
            + (f" | черты: {p_traits}" if p_traits else "")
            + (f" | таблица атрибутов: {p_attrs}" if p_attrs else "")
            + (f" | заметки: {p_notes}" if p_notes else "")
        )
    if protagonist:
        protag_block_lines.append(protagonist)
    if protag_block_lines:
        sections.append("## Главная героиня (роль игрока — тег [ГГ])\n" + "\n".join(protag_block_lines))

    summary = (chat.get("story_summary") or "").strip()
    if summary:
        sections.append(f"## Хроника прошлых событий (память сюжета)\n{summary}")

    if alive_npcs:
        protag_loc = (protag_char.get("location_name") or "").strip().casefold() if protag_char else ""
        protag_struct = (protag_char.get("structure_name") or "").strip().casefold() if protag_char else ""
        protag_zone = (protag_char.get("zone_name") or "").strip().casefold() if protag_char else ""
        cur_scene_fold = (chat.get("current_scene") or "").casefold()
        char_lines = ["## Живые персонажи (NPC) и их таблица атрибутов"]
        distant_lines: list[str] = []
        for ch in alive_npcs:
            tag_key = normalize_character_tag(ch.get("tag"), ch.get("role", ""), ch.get("notes", ""))
            tag_label = CHARACTER_TAGS.get(tag_key, "Персонаж")
            traits_str = ", ".join(ch.get("traits") or []) or "не указаны"
            mood = ch.get("mood") or "спокойное"
            rel = ch.get("relationship", 50)
            rel_label = ch.get("relationship_label") or relationship_label_for(rel)
            role = f" ({ch['role']})" if ch.get("role") else ""
            ch_loc = (ch.get("location_name") or "").strip()
            ch_struct = (ch.get("structure_name") or "").strip()
            ch_zone = (ch.get("zone_name") or "").strip()
            ch_name_cf = (ch.get("name") or "").strip().casefold()
            ch_first_cf = ch_name_cf.split()[0] if ch_name_cf else ""
            mentioned_in_scene = bool(
                cur_scene_fold
                and (
                    (ch_name_cf and ch_name_cf in cur_scene_fold)
                    or (len(ch_first_cf) >= 3 and ch_first_cf in cur_scene_fold)
                )
            )
            here_mark = ""
            is_near = False
            if mentioned_in_scene:
                is_near = True
                here_mark = " [В ТЕКУЩЕЙ СЦЕНЕ РЯДОМ С ГГ]"
            elif not protag_loc or not ch_loc or ch_loc.casefold() == protag_loc:
                is_near = True
                if protag_loc and ch_loc.casefold() == protag_loc:
                    if protag_zone:
                        same_struct = (not protag_struct) or (not ch_struct) or (ch_struct.casefold() == protag_struct)
                        if same_struct and ch_zone.casefold() == protag_zone:
                            here_mark = " [РЯДОМ С ГГ — В ОДНОЙ ЗОНЕ]"
                        elif ch_zone or ch_struct:
                            pos_lbl = " → ".join([x for x in (ch_struct, ch_zone) if x])
                            here_mark = f" [В ДРУГОЙ ЗОНЕ: {pos_lbl} — НЕ РЯДОМ С ГГ, НЕ ВВОДИТЬ В КАДР]"
                        else:
                            here_mark = " [В ТОЙ ЖЕ ЛОКАЦИИ, НО НЕ В КАДРЕ — НЕ ТЕЛЕПОРТИРОВАТЬ В СЦЕНУ]"
                    elif cur_scene_fold:
                        here_mark = " [В ТОЙ ЖЕ ЛОКАЦИИ, НО НЕ В ТЕКУЩЕЙ СЦЕНЕ — НЕ ПОЯВЛЯЕТСЯ ВНЕЗАПНО]"
                    else:
                        here_mark = " [В ТОЙ ЖЕ ЛОКАЦИИ]"
            elif ch_name_cf and ch_name_cf in cur_scene_fold:
                is_near = True

            if is_near:
                attrs = _format_char_attributes(ch)
                attrs_part = f" | атрибуты: {attrs}" if attrs else ""
                notes = f" | заметки: {ch['notes']}" if ch.get("notes") else ""
                char_lines.append(
                    f"- [{tag_label}] **{ch['name']}**{role}{here_mark}: отношения с ГГ {rel}/100 ({rel_label}); "
                    f"настроение: {mood}; характер: {traits_str}{attrs_part}{notes}"
                )
            else:
                distant_lines.append(
                    f"- [{tag_label}] **{ch['name']}**{role} [ДАЛЕКО: {ch_loc}] — отношения {rel}/100 ({rel_label})"
                )
        if distant_lines:
            char_lines.append("В других локациях (НЕ присутствуют в сцене):")
            char_lines.extend(distant_lines[:10])
        sections.append("\n".join(char_lines))

    if dead_npcs:
        dead_names = ", ".join(c["name"] for c in dead_npcs)
        sections.append(
            f"## Погибшие персонажи (удалены из активного графа)\n"
            f"Погибли и больше не могут действовать в сцене: {dead_names}."
        )

    wg = world_graph or {}
    raw_edges = wg.get("character_edges") or []
    active_edges = [
        e
        for e in raw_edges
        if (e.get("source_name") or "").strip().casefold() in alive_names_fold
        and (e.get("target_name") or "").strip().casefold() in alive_names_fold
    ]
    if active_edges:
        edge_lines = ["## Граф отношений (рёбра знакомств и веса 0–100 между живыми персонажами)"]
        for e in active_edges[:24]:
            lbl = f" ({e['relation_label']})" if e.get("relation_label") else ""
            nt = f" — {e['notes']}" if e.get("notes") else ""
            edge_lines.append(f"- {e['source_name']} ↔ {e['target_name']}: {e.get('weight', 50)}/100{lbl}{nt}")
        sections.append("\n".join(edge_lines))

    locations = wg.get("locations") or []
    loc_edges = wg.get("location_edges") or []
    if locations or loc_edges:
        loc_lines = ["## Граф локаций мира (узлы, кто где находится и переходы)"]
        chars_by_loc: dict[str, list[str]] = {}
        for c in all_chars:
            if not c.get("is_alive", True):
                continue
            loc = (c.get("location_name") or "").strip()
            if loc:
                chars_by_loc.setdefault(loc.casefold(), []).append(
                    f"{c['name']} [ГГ]" if c.get("tag") == "protagonist" else c["name"]
                )
        for loc in locations[:20]:
            lname = loc["name"]
            desc = f": {loc['description']}" if loc.get("description") else ""
            atm = f" (атмосфера: {loc['atmosphere']})" if loc.get("atmosphere") else ""
            who = chars_by_loc.get(lname.casefold()) or []
            who_str = f" | Сейчас здесь: {', '.join(who)}" if who else ""
            loc_lines.append(f"- **{lname}**{desc}{atm}{who_str}")
        if loc_edges:
            edge_strs = []
            for le in loc_edges[:24]:
                tn = f" ({le['travel_note']})" if le.get("travel_note") else ""
                edge_strs.append(f"{le['from_location']} ↔ {le['to_location']}{tn}")
            loc_lines.append("Связанные переходы: " + "; ".join(edge_strs))
        sections.append("\n".join(loc_lines))

    # Формальные структуры внутри локаций и точные позиции персонажей (v4.5.0)
    structures = wg.get("structures") or []
    if structures:
        p_loc_cur = (protag_char.get("location_name") or "").strip() if protag_char else ""
        p_struct_cur = (protag_char.get("structure_name") or "").strip() if protag_char else ""
        p_zone_cur = (protag_char.get("zone_name") or "").strip() if protag_char else ""
        relevant_structs = [
            s for s in structures
            if not p_loc_cur or (s.get("location_name") or "").strip().casefold() == p_loc_cur.casefold()
        ] or structures[:4]

        st_lines = ["## Внутренние структуры, планировка и точные зоны персонажей (СТРОГАЯ ПРОСТРАНСТВЕННАЯ ЛОГИКА)"]
        if protag_char and (p_loc_cur or p_struct_cur or p_zone_cur):
            p_pos = " → ".join([x for x in (p_loc_cur, p_struct_cur, p_zone_cur) if x])
            st_lines.append(f"Позиция [ГГ] прямо сейчас: **{p_pos}**.")
        for st in relevant_structs[:2]:
            t_lbl = f" ({st['type_name']})" if st.get("type_name") else ""
            l_lbl = f" [локация: {st['location_name']}]" if st.get("location_name") else ""
            st_lines.append(f"### Структура: **{st['name']}**{t_lbl}{l_lbl}")
            if st.get("description"):
                st_lines.append(f"Описание: {st['description']}")
            props = st.get("properties") or {}
            if isinstance(props, dict) and props:
                prop_str = "; ".join(f"{k}: {v}" for k, v in list(props.items())[:8] if str(v).strip())
                if prop_str:
                    st_lines.append(f"Постоянные характеристики: {prop_str}")
            zones = st.get("zones") or []
            if zones:
                z_lines = []
                for z in zones[:14]:
                    z_name = z.get("name", "")
                    z_floor = f"[{z['floor']}] " if z.get("floor") else ""
                    z_feat = f" ({z['features']})" if z.get("features") else ""
                    who_here = []
                    for c in all_chars:
                        if not c.get("is_alive", True):
                            continue
                        if (c.get("zone_name") or "").strip().casefold() == z_name.casefold() and (
                            not (c.get("structure_name") or "").strip()
                            or (c.get("structure_name") or "").strip().casefold() == (st.get("name") or "").strip().casefold()
                        ):
                            who_here.append(f"{c['name']} [ГГ]" if c.get("tag") == "protagonist" else c["name"])
                    who_part = f" — СЕЙЧАС ЗДЕСЬ: {', '.join(who_here)}" if who_here else ""
                    z_lines.append(f"  - {z_floor}**{z_name}**{z_feat}{who_part}")
                st_lines.append("Зоны/комнаты:\n" + "\n".join(z_lines))
            z_edges = st.get("zone_edges") or []
            if z_edges:
                edge_parts = []
                for ze in z_edges[:18]:
                    arrow = " → " if ze.get("is_one_way") else " ↔ "
                    flags = []
                    if ze.get("connection_type"):
                        flags.append(ze["connection_type"])
                    if ze.get("is_locked"):
                        flags.append("ЗАПЕРТО")
                    if ze.get("is_one_way"):
                        flags.append("в одну сторону")
                    if ze.get("note"):
                        flags.append(ze["note"])
                    edge_parts.append(f"{ze['from_zone']}{arrow}{ze['to_zone']} ({', '.join(flags)})")
                st_lines.append("Проходы и выходы: " + "; ".join(edge_parts))
        sections.append("\n".join(st_lines))

    # Игровые часы и календарь (v3.1.0)
    clock = wg.get("clock") or {}
    clock_parts: list[str] = []
    if clock.get("day_number"):
        d_str = f"День {clock['day_number']}"
        if clock.get("weekday"):
            d_str += f" ({clock['weekday']})"
        clock_parts.append(d_str)
    if clock.get("time_of_day"):
        clock_parts.append(clock["time_of_day"])
    if clock.get("exact_time"):
        clock_parts.append(clock["exact_time"])
    if clock.get("weather"):
        clock_parts.append(f"погода: {clock['weather']}")
    if clock.get("season"):
        clock_parts.append(f"сезон: {clock['season']}")
    if clock_parts:
        sections.append("## Игровые часы и атмосфера\n" + ", ".join(clock_parts))

    # Матрица знаний и секретов (защита от всезнающих NPC)
    secrets = wg.get("secrets") or []
    if secrets:
        sec_lines = ["## Матрица знаний и секретов (СТРОГО: персонажи НЕ знают чужих тайн)"]
        for sec in secrets[:12]:
            known_str = ", ".join(sec.get("known_by") or []) or "никто из NPC"
            hidden_str = ", ".join(sec.get("hidden_from") or [])
            line = f"- Факт: {sec['fact']} | Знают: {known_str}"
            if hidden_str:
                line += f" | НЕ ЗНАЮТ (запрет метагейминга): {hidden_str}"
            sec_lines.append(line)
        sections.append("\n".join(sec_lines))

    # Активные сюжетные линии и обещания
    active_threads = [t for t in (wg.get("plot_threads") or []) if t.get("status", "active") == "active"]
    if active_threads:
        th_lines = ["## Активные сюжетные линии и обещания"]
        for t in active_threads[:8]:
            dl = f" [срок: {t['deadline_day']}]" if t.get("deadline_day") else ""
            inv = f" ({', '.join(t['involved_characters'])})" if t.get("involved_characters") else ""
            beat = f" — след. шаг: {t['next_beat']}" if t.get("next_beat") else ""
            th_lines.append(f"- {t['title']}{dl}{inv}{beat}")
        sections.append("\n".join(th_lines))

    # Значимые предметы (единый владелец)
    items = wg.get("items") or []
    if items:
        it_lines = ["## Значимые предметы и инвентарь (у каждой вещи ровно один владелец)"]
        for it in items[:15]:
            owner_lbl = "в локации" if it.get("owner_type") == "location" else "у"
            owner = f"{owner_lbl} {it['owner_name']}" if it.get("owner_name") else "владелец неизвестен"
            st = f", состояние: {it['state']}" if it.get("state") else ""
            sig = f" ({it['significance']})" if it.get("significance") else ""
            it_lines.append(f"- **{it['name']}** — {owner}{st}{sig}")
        sections.append("\n".join(it_lines))

    # Эпизодическая память сцен (RAG по участникам текущей локации)
    if relevant_episodes:
        ep_lines = ["## Релевантные прошлые сцены с текущими участниками"]
        for ep in relevant_episodes[:5]:
            ep_day = f"День {ep.get('day_number', 1)}"
            ep_loc = f", {ep['location_name']}" if ep.get("location_name") else ""
            ep_who = f" [{', '.join(ep['participants'])}]" if ep.get("participants") else ""
            ep_lines.append(f"- ({ep_day}{ep_loc}){ep_who}: {ep['summary']}")
        sections.append("\n".join(ep_lines))

    current_scene = (chat.get("current_scene") or "").strip()
    if current_scene:
        sections.append(
            "## ТЕКУЩАЯ СЦЕНА (прямо сейчас — локация, кто рядом и что происходит)\n"
            f"{current_scene}\n"
            "ВАЖНО: В сцене участвуют только те персонажи, которые сейчас находятся здесь рядом с героиней."
        )

    clean_brief = (director_brief or "").strip()
    if clean_brief:
        sections.append(
            "## ПЛАН СЦЕНЫ НА ЭТОТ ХОД (СТРОГО СЛЕДУЙ ЭТОМУ НАПРАВЛЕНИЮ, НЕ ЦИТИРУЙ ПЛАН)\n"
            + clean_brief
        )

    # Финальный жёсткий якорь (v3.9.2 / v5.10.0) — стоит в самом конце системного промпта для максимального эффекта на 12B-моделях
    p_name_label = protag_char["name"] if (protag_char and protag_char.get("name")) else "главную героиню"
    brief_hint = TURN_FREQUENCY_SHORT_HINTS.get(turn_freq, TURN_FREQUENCY_SHORT_HINTS["auto"])
    sections.append(
        "## ЖЁСТКАЯ ГРАНИЦА ОТВЕТА (ОБЯЗАТЕЛЬНО ПЕРЕД КАЖДЫМ ОТВЕТОМ)\n"
        f"- Главную героиню ({p_name_label}) контролирует ТОЛЬКО игрок. НЕ пиши за неё мысли, эмоции, решения, шаги, взгляды и реплики — ни от 2-го лица («ты…»), ни в 3-м лице по имени («{p_name_label} чувствует / понимает / решает / говорит…»).\n"
        f"- Все блоки с пометкой [Физическое действие ГГ], [Внутренние мысли ГГ] и [Реплика ГГ] совершает САМА {p_name_label}, а НЕ другие персонажи! Внутренние мысли ГГ НИКТО из NPC не слышит.\n"
        "- ЗАПРЕТ ТЕЛЕПОРТАЦИИ ЛОКАЦИЙ И NPC: сцена СТРОГО остаётся в том же физическом месте (комната / улица / у машины / внутри машины), где закончилось прошлое сообщение, пока персонажи явно не перейдут туда. НЕ выдумывай внезапно стоящих «в углу комнаты» NPC, которых не было в прошлом сообщении и в блоке «ТЕКУЩАЯ СЦЕНА». Если игрок дал [Режиссёрский приказ ведущему] с уточнением места (например, «мы у машины»), он имеет абсолютный приоритет над старой сценой — точно перестрой сцену под указанное место, не перепрыгивая вперёд (например, «у машины» ≠ «внутри салона»).\n"
        "- Исключения для ГГ: только внешние/силовые действия NPC по отношению к ней и неожиданные обстоятельства непреодолимой силы (поскользнулась, упала, толчок, внезапное событие).\n"
        "- ПЕРВЫМ ЖЕ предложением отреагируй напрямую на последнее действие или реплику игрока. НИКАКИХ повторов прошлого сообщения, НИКАКИХ ``` и служебных приписок.\n"
        f"- Объём: строго компактно — {brief_hint}. Опиши реакцию NPC и окружения и СРАЗУ остановись, передав ход игроку."
    )

    # Динамическая бюджетная обрезка промпта по токенам (v3.2.0 / v5.10.0):
    # Приоритетно сохраняем базовые правила, [ГГ], текущую сцену, план режиссёра и часы;
    # при превышении бюджета плавно сжимаем длинную хронику и дальние блоки.
    full_prompt = "\n\n".join(sections)
    if max_prompt_tokens > 0 and _estimate_tokens(full_prompt) > max_prompt_tokens:
        high_prefixes = (
            "Ты выступаешь",
            "## Главная героиня",
            "## ТЕКУЩАЯ СЦЕНА",
            "## ПЛАН СЦЕНЫ НА ЭТОТ ХОД",
            "## Игровые часы",
            "## Живые персонажи",
            "## Погибшие персонажи",
            "## Матрица знаний",
            "## ЖЁСТКАЯ ГРАНИЦА ОТВЕТА",
        )
        high_secs = []
        low_secs = []
        for idx, sec in enumerate(sections):
            if idx == 0 or sec.startswith(high_prefixes):
                high_secs.append((idx, sec))
            else:
                low_secs.append((idx, sec))

        used_tokens = sum(_estimate_tokens(s) for _, s in high_secs)
        remaining = max(0, max_prompt_tokens - used_tokens)
        kept_map: dict[int, str] = {idx: s for idx, s in high_secs}
        if low_secs and remaining > 80:
            per_sec = max(120, remaining // len(low_secs))
            for idx, sec in low_secs:
                if remaining <= 40:
                    break
                alloc = min(per_sec, remaining)
                trimmed = _trim_section_to_budget(sec, alloc)
                if trimmed:
                    kept_map[idx] = trimmed
                    remaining -= _estimate_tokens(trimmed)
        ordered = [kept_map[i] for i in sorted(kept_map.keys())]
        return "\n\n".join(ordered)

    return full_prompt




def _parse_illustration_block(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, dict):
        return {"should_generate": False, "scene_focus": "", "reason": ""}
    should = bool(raw.get("should_generate", False))
    focus = str(raw.get("scene_focus") or "").strip()[:600]
    reason = str(raw.get("reason") or "").strip()[:180]
    if not focus:
        should = False
    return {"should_generate": should, "scene_focus": focus, "reason": reason}


def build_story_image_prompt(
    chat: dict[str, Any],
    characters: list[dict[str, Any]],
    world_graph: dict[str, Any] | None,
    assistant_text: str,
    *,
    scene_focus: str = "",
    style_preset: str = "cinematic_book",
) -> str:
    from ..services.image_gen import STYLE_PRESETS

    preset_info = STYLE_PRESETS.get(style_preset) or STYLE_PRESETS["cinematic_book"]
    parts: list[str] = []

    if scene_focus.strip():
        parts.append(scene_focus.strip())
    else:
        snippet = re.sub(r"\s+", " ", (assistant_text or "").strip())[:420]
        if snippet:
            parts.append(f"Story scene illustration depicting: {snippet}")

    protag = next((c for c in characters if c.get("tag") == "protagonist"), None)
    if protag:
        p_bits = [str(protag.get(k) or "").strip() for k in ("appearance", "hairstyle", "outfit") if str(protag.get(k) or "").strip()]
        if p_bits:
            parts.append(f"Main character ({protag.get('name', 'Protagonist')}): {', '.join(p_bits)}")

    protag_loc = str((protag or {}).get("location_name") or "").strip().casefold()
    nearby = [
        c for c in characters
        if c.get("tag") != "protagonist"
        and c.get("is_alive", True)
        and protag_loc
        and str(c.get("location_name") or "").strip().casefold() == protag_loc
    ][:2]
    for npc in nearby:
        n_bits = [str(npc.get(k) or "").strip() for k in ("appearance", "hairstyle", "outfit") if str(npc.get(k) or "").strip()]
        if n_bits:
            parts.append(f"Companion {npc.get('name', '')}: {', '.join(n_bits)}")

    wg = world_graph or {}
    clk = wg.get("clock") or {}
    env_bits = []
    if protag and (protag.get("location_name") or "").strip():
        env_bits.append(f"location: {protag['location_name'].strip()}")
    if clk.get("time_of_day"):
        env_bits.append(f"time of day: {clk['time_of_day']}")
    if clk.get("weather"):
        env_bits.append(f"weather: {clk['weather']}")
    if env_bits:
        parts.append("Atmosphere: " + ", ".join(env_bits))

    parts.append(preset_info["prompt_suffix"])
    return ". ".join(p.rstrip(". ") for p in parts if p.strip())[:1400]

