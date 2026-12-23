from __future__ import annotations

import json
import re
from typing import Any

from ..llm_engine import BaseLLMEngine
from .characters import (
    RELATIONSHIP_SCALE_GUIDE,
    _enforce_orientation_tag,
    _is_location_like_entity,
    _reconcile_relationship_score,
    normalize_character_tag,
    orientation_prompt_rule,
    relationship_label_for,
)
from .json_utils import _extract_json_object
from .prompts import _parse_illustration_block
from .turns import sanitize_story_output


_RU_WEEKDAYS = [
    "Понедельник",
    "Вторник",
    "Среда",
    "Четверг",
    "Пятница",
    "Суббота",
    "Воскресенье",
]


def _parse_hhmm(val: Any) -> tuple[int, int] | None:
    if not isinstance(val, str):
        return None
    m = re.search(r"\b(\d{1,2})[:.](\d{2})\b", val.strip())
    if not m:
        return None
    hh, mm = int(m.group(1)), int(m.group(2))
    if 0 <= hh <= 23 and 0 <= mm <= 59:
        return hh, mm
    return None


def _time_of_day_for_hour(hour: int) -> str:
    if 0 <= hour <= 4:
        return "глубокая ночь"
    if 5 <= hour <= 6:
        return "рассвет"
    if 7 <= hour <= 11:
        return "утро"
    if 12 <= hour <= 16:
        return "день"
    if 17 <= hour <= 20:
        return "вечер"
    return "ночь"


def _rotate_weekday(prev_weekday: str, delta_days: int) -> str:
    if not prev_weekday:
        return _RU_WEEKDAYS[delta_days % 7]
    low = prev_weekday.strip().casefold()
    for idx, name in enumerate(_RU_WEEKDAYS):
        if name.casefold() == low or name.casefold().startswith(low[:3]):
            return _RU_WEEKDAYS[(idx + delta_days) % 7]
    return prev_weekday


def _reconcile_turn_clock(
    raw_clock: Any,
    prev_clock: dict[str, Any] | None,
) -> dict[str, Any] | None:
    prev = prev_clock if isinstance(prev_clock, dict) else {}
    prev_day = max(1, int(prev.get("day_number") or 1))
    prev_weekday = str(prev.get("weekday") or "").strip()
    prev_exact = str(prev.get("exact_time") or "").strip()
    prev_tod = str(prev.get("time_of_day") or "").strip()
    prev_weather = str(prev.get("weather") or "").strip()
    prev_season = str(prev.get("season") or "").strip()
    prev_hm = _parse_hhmm(prev_exact)

    clk: dict[str, Any] = {}
    if isinstance(raw_clock, dict):
        if raw_clock.get("day_number") is not None:
            try:
                clk["day_number"] = max(1, int(raw_clock["day_number"]))
            except (TypeError, ValueError):
                pass
        for k, lim in (("weekday", 30), ("time_of_day", 40), ("exact_time", 20), ("weather", 80), ("season", 40)):
            val = raw_clock.get(k)
            if isinstance(val, str) and val.strip():
                clk[k] = val.strip()[:lim]

    if not clk:
        # Gentle fallback: advance existing clock by +10 minutes so time never freezes
        if prev_hm is None:
            return None
        total_min = prev_hm[0] * 60 + prev_hm[1] + 10
        rollover = total_min // (24 * 60)
        rem = total_min % (24 * 60)
        nh, nm = rem // 60, rem % 60
        new_day = prev_day + rollover
        res: dict[str, Any] = {
            "day_number": new_day,
            "exact_time": f"{nh:02d}:{nm:02d}",
            "time_of_day": _time_of_day_for_hour(nh),
        }
        if prev_weekday:
            res["weekday"] = _rotate_weekday(prev_weekday, rollover) if rollover else prev_weekday
        if prev_weather:
            res["weather"] = prev_weather
        if prev_season:
            res["season"] = prev_season
        return res

    # Normalize exact_time if provided
    new_hm = _parse_hhmm(clk.get("exact_time"))
    if new_hm is not None:
        clk["exact_time"] = f"{new_hm[0]:02d}:{new_hm[1]:02d}"
    elif prev_hm is not None and not clk.get("exact_time"):
        # If LLM updated day/weather/time_of_day without exact_time, advance slightly
        total_min = prev_hm[0] * 60 + prev_hm[1] + 10
        rem = total_min % (24 * 60)
        new_hm = (rem // 60, rem % 60)
        clk["exact_time"] = f"{new_hm[0]:02d}:{new_hm[1]:02d}"

    # Determine day_number & midnight rollover
    new_day = clk.get("day_number", prev_day)
    if new_day < prev_day:
        new_day = prev_day
    if prev_hm is not None and new_hm is not None and new_day == prev_day:
        if prev_hm[0] >= 20 and new_hm[0] <= 5:
            new_day = prev_day + 1
    clk["day_number"] = new_day

    delta_days = max(0, new_day - prev_day)
    if delta_days > 0:
        if not clk.get("weekday") or (prev_weekday and clk["weekday"].casefold() == prev_weekday.casefold()):
            clk["weekday"] = _rotate_weekday(prev_weekday, delta_days)
    elif not clk.get("weekday") and prev_weekday:
        clk["weekday"] = prev_weekday

    if new_hm is not None:
        if not clk.get("time_of_day"):
            clk["time_of_day"] = _time_of_day_for_hour(new_hm[0])
    elif not clk.get("time_of_day") and prev_tod:
        clk["time_of_day"] = prev_tod

    if not clk.get("weather") and prev_weather:
        clk["weather"] = prev_weather
    if not clk.get("season") and prev_season:
        clk["season"] = prev_season

    return clk




async def plan_story_turn(
    api_mgr: Any,
    chat: dict[str, Any],
    characters: list[dict[str, Any]],
    recent_messages: list[dict[str, Any]],
    formatted_user_turn: str,
    world_graph: dict[str, Any] | None = None,
    *,
    is_continue: bool = False,
) -> str:
    """Пред-ходовой Режиссёр по облачному API: разбирает составной ход игрока, сверяет граф мира и даёт локальной модели точный бриф на 5–7 строк."""
    if api_mgr is None or not api_mgr.is_active():
        return ""

    protag_char = next((c for c in (characters or []) if c.get("tag") == "protagonist"), None)
    protag_name = (protag_char.get("name") or "").strip() if protag_char else "Главная героиня"
    protag_loc = (protag_char.get("location_name") or "").strip() if protag_char else ""
    protag_zone = (protag_char.get("zone_name") or "").strip() if protag_char else ""

    wg = world_graph or {}
    near_npcs: list[str] = []
    far_npcs: list[str] = []
    for c in characters or []:
        if c.get("tag") == "protagonist" or not c.get("is_alive", True):
            continue
        c_loc = (c.get("location_name") or "").strip()
        c_zone = (c.get("zone_name") or "").strip()
        rel = c.get("relationship", 50)
        mood = c.get("mood") or "спокойное"
        if not protag_loc or not c_loc or c_loc.casefold() == protag_loc.casefold():
            z_info = f", зона: {c_zone}" if c_zone else ""
            near_npcs.append(f"{c['name']} ({c.get('role') or 'NPC'}, отношения {rel}/100, настроение: {mood}{z_info})")
        else:
            far_npcs.append(f"{c['name']} ({c_loc})")

    secrets_compact = [
        f"{s.get('fact', '')} [знают: {', '.join(s.get('known_by') or [])}; НЕ знают: {', '.join(s.get('hidden_from') or [])}]"
        for s in (wg.get("secrets") or [])[:8]
        if s.get("fact")
    ]
    tail_msgs = (recent_messages or [])[-6:]
    convo_lines: list[str] = []
    for m in tail_msgs:
        role_lbl = "ГГ" if m.get("role") == "user" else "СЮЖЕТ"
        txt = (m.get("content") or "").strip()
        if len(txt) > 520:
            txt = txt[:520].rstrip() + "…"
        if txt:
            convo_lines.append(f"{role_lbl}: {txt}")

    sys_prompt = (
        "Ты — скрытый Режиссёр интерактивной романтической истории. Твоя задача — за 5–7 коротких пунктов на русском "
        "составить точный рабочий план следующего ответа для писательской модели (НЕ пиши сам художественный текст!).\n"
        "Строгие правила:\n"
        f"1. Разбери ход игрока ({protag_name}): что она сделала физически, что сказала вслух, что подумала про себя (NPC НЕ слышат мысли!), и какой режиссёрский приказ дала.\n"
        "2. Чётко укажи, что эти действия/реплики принадлежат ИМЕННО ГГ, чтобы писательская модель не приписала их NPC.\n"
        "3. Укажи, кто из NPC физически рядом прямо сейчас и как каждый реагирует с учётом его характера, отношений и матрицы секретов (нельзя упоминать тайны, которых NPC не знает).\n"
        "4. Задай 2–3 конкретных новых сюжетных бита, двигающих сцену вперёд. СТРОГО запрети повторять или пересказывать прошлое сообщение СЮЖЕТА.\n"
        "5. Если в ходе есть [Режиссёрский приказ ведущему] — перестрой сцену строго по нему, перекрыв старую завязку.\n"
        "6. Напомни остановиться после реакции NPC и передать ход ГГ (без действий/реплик за ГГ).\n"
        "Формат ответа: только 5–7 кратких буллитов без вводных фраз, заголовков и ```."
    )
    user_prompt = (
        f"Главная героиня: {protag_name} | Локация: {protag_loc or 'не указана'}" + (f" → {protag_zone}" if protag_zone else "") + "\n"
        f"Текущая сцена: {(chat.get('current_scene') or '').strip() or '(начало истории)'}\n"
        f"NPC рядом: {'; '.join(near_npcs) if near_npcs else 'по контексту сцены'}\n"
        + (f"NPC далеко (НЕ выводить в сцену): {', '.join(far_npcs)}\n" if far_npcs else "")
        + (f"Секреты: {' | '.join(secrets_compact)}\n" if secrets_compact else "")
        + "\nПоследние сообщения:\n" + ("\n".join(convo_lines) if convo_lines else "(начало диалога)") + "\n\n"
        + ("Текущее событие: ГГ медлит/молчит (кнопка Продолжить сцену)." if is_continue else f"НОВЫЙ ХОД ИГРОКА (главный приоритет!):\n{formatted_user_turn}")
    )

    try:
        plan = await api_mgr.complete_messages(
            [
                {"role": "system", "content": sys_prompt},
                {"role": "user", "content": user_prompt},
            ],
            temperature=0.35,
            max_tokens=320,
            top_p=0.9,
        )
        clean_plan = sanitize_story_output(plan or "")
        return clean_plan[:1400].strip()
    except Exception:
        return ""


async def analyze_story_turn(
    llm: BaseLLMEngine,
    chat: dict[str, Any],
    existing_characters: list[dict[str, Any]],
    user_text: str,
    assistant_text: str,
    world_graph: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """
    Анализирует последний ход истории и возвращает формализованные обновления состояния мира:
    - characters (включая живую таблицу атрибутов: is_alive, location_name, appearance, outfit, hairstyle, physical_state)
    - character_edges (рёбра графа отношений между любыми живыми персонажами)
    - locations & location_edges (граф локаций и переходов)
    - current_scene, world_setting, protagonist_profile, story_summary_append
    """
    existing_compact = [
        {
            "name": c["name"],
            "tag": c.get("tag", "other"),
            "is_alive": c.get("is_alive", True),
            "location_name": c.get("location_name", ""),
            "role": c.get("role", ""),
            "mood": c.get("mood", ""),
            "relationship": c.get("relationship", 50),
            "appearance": c.get("appearance", ""),
            "outfit": c.get("outfit", ""),
            "hairstyle": c.get("hairstyle", ""),
            "physical_state": c.get("physical_state", ""),
            "structure_name": c.get("structure_name", ""),
            "zone_name": c.get("zone_name", ""),
            "traits": c.get("traits", []),
            "notes": c.get("notes", ""),
        }
        for c in existing_characters
    ]
    existing_by_name = {
        (c.get("name") or "").strip().casefold(): c
        for c in existing_characters
        if c.get("name")
    }
    protag_names = {
        (c.get("name") or "").strip().casefold()
        for c in existing_characters
        if c.get("tag") == "protagonist"
    }
    wg = world_graph or {}
    existing_locs = [l.get("name", "") for l in (wg.get("locations") or []) if l.get("name")]
    existing_structs = [
        {
            "name": s.get("name", ""),
            "location": s.get("location_name", ""),
            "type_key": s.get("type_key", ""),
            "zones": [z.get("name", "") for z in (s.get("zones") or [])[:12]],
        }
        for s in (wg.get("structures") or [])[:10]
    ]
    existing_struct_types = [
        {"type_key": t.get("type_key", ""), "name": t.get("name", "")}
        for t in (wg.get("structure_types") or [])[:20]
    ]
    existing_edges = [
        {
            "source": e.get("source_name", ""),
            "target": e.get("target_name", ""),
            "weight": e.get("weight", 50),
            "label": e.get("relation_label", ""),
        }
        for e in (wg.get("character_edges") or [])[:20]
    ]

    analyzer_prompt = (
        "Ты — скрытый движок формального состояния мира (World State Engine) интерактивной романтической истории.\n"
        "Проанализируй последний ход игрока и ответ мира, и верни СТРОГО валидный JSON без пояснений и markdown-блоков.\n"
        "Задачи:\n"
        "1. ПЕРСОНАЖИ И ИХ ТАБЛИЦА АТРИБУТОВ (\"characters\"): верни всех персонажей (включая [ГГ] с tag='protagonist'), которые появились впервые, участвовали в сцене, сменили локацию, одежду/причёску/состояние, изменили отношения или погибли.\n"
        "   - is_alive: true (жив) или false (если персонаж погиб в этой сцене — он будет удалён из активного графа).\n"
        "   - location_name: точное короткое название локации, где персонаж находится прямо сейчас (например: «Поместье Морозовых», «Старый квартал», «Тёмный лес»).\n"
        "   - structure_name: название конкретной структуры внутри локации (например: «Главный особняк», «Сторожка», «Главная улица», «Чаща»), если персонаж в ней.\n"
        "   - zone_name: точная комната/этаж/подобласть внутри структуры (например: «Спальня», «Двор под окнами», «Прихожая»). ОБЯЗАТЕЛЬНО меняй zone_name только у того, кто реально переместился (если ГГ выпрыгнула в окно — у ГГ становится «Двор под окнами», а у оставшихся в комнате остаётся «Спальня»!).\n"
        "   - appearance (краткая внешность, если упоминалась), outfit (текущая одежда/наряд), hairstyle (причёска), physical_state (ранен/устал/возбуждён/связан и т.д.). Оставляй пустую строку \"\", если атрибут не упоминался и не менялся.\n"
        "   - tag: 'protagonist', 'love_interest', 'spouse', 'enemy', 'family', 'friend', 'other'.\n"
        f"   - {orientation_prompt_rule(chat.get('protagonist_orientation', 'men'))}\n"
        f"   - {RELATIONSHIP_SCALE_GUIDE}\n"
        "2. ГРАФ ОТНОШЕНИЙ (\"character_edges\"): ОБЯЗАТЕЛЬНО фиксируй рёбра знакомств не только между ГГ и NPC, но и МЕЖДУ САМИМИ NPC (NPC ↔ NPC) — если два NPC знакомы, находятся в одной сцене, спорят, ревнуют, дружат, состоят в семье или упоминают друг друга. Вес weight от 0 до 100 и краткая подпись relation_label. СТРОГО: в \"characters\" и \"character_edges\" добавляй ТОЛЬКО живых персонажей (людей/существ), НИКОГДА не помещай туда локации, здания, улицы, комнаты или структуры!\n"
        "3. ГРАФ ЛОКАЦИЙ И ВНУТРЕННИХ СТРУКТУР (\"locations\", \"location_edges\", \"structures\", \"new_structure_types\", \"delete_structures\"): добавляй новые локации, переходы между ними и формальные структуры внутри локаций (здания, улицы, леса, заведения, транспорт) с их постоянными характеристиками (этажи, выходы/окна, акустика), зонами/комнатами и проходами (дверь, лестница, окно, тропа; is_one_way=true для прыжка из окна). Если появился совершенно новый тип структуры, которого нет в библиотеке — опиши его шаблон в new_structure_types для повторного использования. Если какая-либо существующая структура была УНИЧТОЖЕНА в ходе сцены (сгорела, обрушилась, взорвана, затонула) или полностью утратила смысл и больше не нужна по сюжету — ОБЯЗАТЕЛЬНО укажи её в \"delete_structures\" ({\"name\": \"...\", \"location_name\": \"...\", \"reason\": \"причина\"}) для автоматической очистки.\n"
        "4. ТЕКУЩАЯ СЦЕНА (\"current_scene\"): краткий снимок прямо сейчас (1-3 предложения): локация ГГ, кто физически рядом, что происходит.\n"
        "5. ИГРОВЫЕ ЧАСЫ (\"clock\"): ВСЕГДА возвращай актуальный объект clock с реалистичным ходом времени: короткая реплика/действие = +5..15 минут, прогулка/ужин/поездка/сцена = +30..90 минут, сон или пропуск времени = следующее утро и day_number + 1 (со сменой weekday).\n"
        "   - Погода (weather) должна естественно меняться по ходу дня и сюжета (например: с ясного вечера к прохладному дождю или туману), а сезон (season) — соответствовать прошедшим неделям/месяцам истории.\n"
        "6. МАТРИЦА СЕКРЕТОВ (\"secrets\"): если возникла тайна/интимный факт/скрытое событие, верни {fact, known_by: [кто присутствовал/знает], hidden_from: [от кого скрыто]}. ВАЖНО: [Внутренние мысли ГГ] знает ТОЛЬКО ГГ — НИКОГДА не записывай мысли ГГ в known_by других персонажей!\n"
        "7. СЮЖЕТНЫЕ ЛИНИИ И ОБЕЩАНИЯ (\"plot_threads\"): новые или обновлённые обещания, встречи, интриги ({title, status: 'active'|'resolved'|'failed', deadline_day, involved_characters, next_beat}).\n"
        "8. ЗНАЧИМЫЕ ПРЕДМЕТЫ (\"items\"): сюжетно важные вещи, которые появились, сменили владельца или состояние ({name, owner_type: 'character'|'location', owner_name, state, significance}).\n"
        "9. ЭПИЗОД (\"episode\"): если в ходе случилось значимое событие/сцена для долгой памяти, верни {summary, location_name, participants: [...], tags: [...]}, иначе null.\n"
        "10. world_setting / protagonist_profile / story_summary_append: верни если изменился глобальный канон, случился важный поворот ИЛИ игрок дал [Режиссёрский приказ ведущему], меняющий завязку/локацию/персонажей (тогда ОБЯЗАТЕЛЬНО обнови current_scene и при смене завязки — world_setting), иначе null.\n"
        "11. ИЛЛЮСТРАЦИЯ (\"illustration\"): ставь should_generate=true ТОЛЬКО в визуально яркие ключевые моменты истории (прибытие в новую знаковую локацию, смена образа/наряда ГГ, кульминационное, драматическое или романтическое событие, важная встреча). В обычных диалоговых ходах ставь should_generate=false. Если should_generate=true, опиши в scene_focus композицию кадра НА АНГЛИЙСКОМ (1-2 предложения: внешность/одежда персонажей в кадре, поза, освещение, фон).\n\n"
        "Формат JSON:\n"
        "{\n"
        '  "characters": [\n'
        "    {\n"
        '      "name": "Настоящее личное имя (например: Алина, Виктор Морозов, Даниэль — НЕ роль и НЕ титул!)",\n'
        '      "tag": "love_interest",\n'
        '      "is_alive": true,\n'
        '      "location_name": "Поместье Морозовых",\n'
        '      "structure_name": "Главный особняк",\n'
        '      "zone_name": "Спальня",\n'
        '      "role": "Роль",\n'
        '      "mood": "Настроение",\n'
        '      "relationship": 64,\n'
        '      "appearance": "высокий, тёмные глаза",\n'
        '      "outfit": "чёрный камзол с серебряной вышивкой",\n'
        '      "hairstyle": "слегка растрёпанные тёмные волосы",\n'
        '      "physical_state": "напряжён",\n'
        '      "traits": ["черта 1", "черта 2"],\n'
        '      "notes": "Актуальные факты и мотивы"\n'
        "    }\n"
        "  ],\n"
        '  "character_edges": [\n'
        '    {"source": "Имя 1", "target": "Имя 2", "weight": 72, "relation_label": "тайное притяжение", "notes": ""}\n'
        "  ],\n"
        '  "locations": [\n'
        '    {"name": "Зимний сад", "description": "Стеклянная оранжерея с заснеженными сводами", "atmosphere": "тихая и прохладная"}\n'
        "  ],\n"
        '  "location_edges": [\n'
        '    {"from_location": "Тронный зал", "to_location": "Зимний сад", "travel_note": "через витражные двери"}\n'
        "  ],\n"
        '  "structures": [\n'
        '    {"location_name": "Поместье Морозовых", "name": "Главный особняк", "type_key": "mansion_castle", "description": "Двухэтажный каменный особняк", "properties": {"Этажей": "2"}, "zones": [{"name": "Спальня", "floor": "2 этаж", "features": "окно во двор"}], "zone_edges": [{"from_zone": "Спальня", "to_zone": "Двор", "connection_type": "окно", "is_one_way": true, "note": "прыжок со 2 этажа"}]}\n'
        '  ],\n'
        '  "new_structure_types": [],\n'
        '  "delete_structures": [],\n'
        '  "current_scene": "Локация: ... В сцене сейчас присутствуют: ... Происходит сейчас: ...",\n'
        '  "clock": {"day_number": 1, "weekday": "пятница", "time_of_day": "вечер", "exact_time": "21:30", "weather": "дождь", "season": "осень"},\n'
        '  "secrets": [{"fact": "Тайный поцелуй в зимнем саду", "known_by": ["Имя ГГ", "Имя NPC"], "hidden_from": ["Имя соперника"]}],\n'
        '  "plot_threads": [{"title": "Встреча на балу", "status": "active", "deadline_day": "День 2, вечер", "involved_characters": ["Имя ГГ", "Имя NPC"], "next_beat": "Прийти в бальный зал"}],\n'
        '  "items": [{"name": "Ключ от оранжереи", "owner_type": "character", "owner_name": "Имя ГГ", "state": "в кармане", "significance": "открывает тайный вход"}],\n'
        '  "episode": {"summary": "Краткий итог важной сцены в 1-2 предложениях", "location_name": "Зимний сад", "participants": ["Имя ГГ", "Имя NPC"], "tags": ["романтика"]},\n'
        '  "world_setting": null,\n'
        '  "protagonist_profile": null,\n'
        '  "story_summary_append": null,\n'
        '  "illustration": {"should_generate": false, "scene_focus": "", "reason": ""}\n'
        "}"
    )

    user_payload = (
        f"Текущий «Мир и сеттинг»:\n{(chat.get('world_setting') or '').strip() or '(пусто)'}\n\n"
        f"Текущая «Анкета главной героини»:\n{(chat.get('protagonist_profile') or '').strip() or '(пусто)'}\n\n"
        f"Прошлая текущая сцена:\n{(chat.get('current_scene') or '').strip() or '(ещё не зафиксирована)'}\n\n"
        f"Текущие игровые часы: {json.dumps(wg.get('clock') or {}, ensure_ascii=False)}\n"
        f"Активные сюжетные линии: {json.dumps([t.get('title') for t in (wg.get('plot_threads') or []) if t.get('status') == 'active'][:8], ensure_ascii=False)}\n"
        f"Значимые предметы: {json.dumps([{'name': i.get('name'), 'owner': i.get('owner_name')} for i in (wg.get('items') or [])[:12]], ensure_ascii=False)}\n"
        f"Известные локации: {json.dumps(existing_locs, ensure_ascii=False)}\n"
        f"Известные структуры внутри локаций: {json.dumps(existing_structs, ensure_ascii=False)}\n"
        f"Библиотека типов структур: {json.dumps(existing_struct_types, ensure_ascii=False)}\n"
        f"Известные рёбра отношений: {json.dumps(existing_edges, ensure_ascii=False)}\n\n"
        f"Уже известные персонажи и их атрибуты:\n{json.dumps(existing_compact, ensure_ascii=False)}\n\n"
        f"Последний ход игрока:\n{user_text}\n\n"
        f"События и ответ мира:\n{assistant_text}"
    )

    raw = await llm.complete_once(
        [
            {"role": "system", "content": analyzer_prompt},
            {"role": "user", "content": user_payload},
        ],
        temperature=0.2,
        max_tokens=1800,
        top_p=0.9,
        enable_thinking=False,
    )
    parsed = _extract_json_object(raw)
    empty_result: dict[str, Any] = {
        "characters": [],
        "character_edges": [],
        "locations": [],
        "location_edges": [],
        "structures": [],
        "new_structure_types": [],
        "delete_structures": [],
        "clock": None,
        "secrets": [],
        "plot_threads": [],
        "items": [],
        "episode": None,
        "current_scene": None,
        "world_setting": None,
        "protagonist_profile": None,
        "story_summary_append": None,
        "illustration": {"should_generate": False, "scene_focus": "", "reason": ""},
    }
    if not parsed:
        return empty_result

    # Собираем все известные и новые названия локаций/структур/зон, чтобы они никогда не попали в characters / character_edges
    known_places_cf: set[str] = set()
    for _loc in (wg.get("locations") or []):
        _ln = str(_loc.get("name") or "").strip()
        if _ln:
            known_places_cf.add(_ln.casefold())
    for _st in (wg.get("structures") or []):
        _sn = str(_st.get("name") or "").strip()
        _sln = str(_st.get("location_name") or "").strip()
        if _sn:
            known_places_cf.add(_sn.casefold())
        if _sln:
            known_places_cf.add(_sln.casefold())
    if isinstance(parsed.get("locations"), list):
        for _loc in parsed.get("locations"):
            if isinstance(_loc, dict):
                _ln = str(_loc.get("name") or "").strip()
                if _ln:
                    known_places_cf.add(_ln.casefold())
    if isinstance(parsed.get("structures"), list):
        for _st in parsed.get("structures"):
            if isinstance(_st, dict):
                _sn = str(_st.get("name") or "").strip()
                _sln = str(_st.get("location_name") or "").strip()
                if _sn:
                    known_places_cf.add(_sn.casefold())
                if _sln:
                    known_places_cf.add(_sln.casefold())

    raw_chars = parsed.get("characters")
    cleaned: list[dict[str, Any]] = []
    if isinstance(raw_chars, list):
        for item in raw_chars:
            if not isinstance(item, dict):
                continue
            name = str(item.get("name") or "").strip()
            if not name or len(name) > 60:
                continue
            _role_preview = str(item.get("role") or "").strip()[:120]
            if name.casefold() not in protag_names and _is_location_like_entity(name, _role_preview, known_places_cf):
                continue

            role_val = str(item.get("role") or "").strip()[:120]
            notes_val = str(item.get("notes") or "").strip()[:300]
            mood_val = str(item.get("mood") or "").strip()[:60]
            if name.casefold() in protag_names:
                tag_val = "protagonist"
            else:
                tag_val = normalize_character_tag(item.get("tag"), role_val, notes_val)
                tag_val = _enforce_orientation_tag(
                    tag_val,
                    name,
                    role_val,
                    mood_val,
                    notes_val,
                    chat.get("protagonist_orientation", "men"),
                )

            is_new_char = name.casefold() not in existing_by_name
            rel = _reconcile_relationship_score(
                item.get("relationship"),
                tag_val,
                role_val,
                mood_val,
                notes_val,
                is_initial=is_new_char,
            )

            raw_traits = item.get("traits") or []
            if isinstance(raw_traits, str):
                traits = [t.strip() for t in raw_traits.split(",") if t.strip()][:6]
            elif isinstance(raw_traits, list):
                traits = [str(t).strip() for t in raw_traits if str(t).strip()][:6]
            else:
                traits = []

            raw_alive = item.get("is_alive")
            if isinstance(raw_alive, bool):
                is_alive_val: bool | None = True if tag_val == "protagonist" else raw_alive
            else:
                is_alive_val = None

            cleaned.append(
                {
                    "name": name,
                    "tag": tag_val,
                    "role": role_val,
                    "mood": mood_val,
                    "relationship": 0 if tag_val == "protagonist" else rel,
                    "relationship_label": "" if tag_val == "protagonist" else relationship_label_for(rel),
                    "traits": traits,
                    "notes": notes_val,
                    "is_alive": is_alive_val,
                    "location_name": str(item.get("location_name") or "").strip()[:120],
                    "structure_name": str(item.get("structure_name") or "").strip()[:120],
                    "zone_name": str(item.get("zone_name") or "").strip()[:120],
                    "appearance": str(item.get("appearance") or "").strip()[:240],
                    "outfit": str(item.get("outfit") or "").strip()[:240],
                    "hairstyle": str(item.get("hairstyle") or "").strip()[:140],
                    "physical_state": str(item.get("physical_state") or "").strip()[:180],
                }
            )

    valid_char_names_cf: set[str] = {
        k for k in existing_by_name.keys() if k not in known_places_cf or k in protag_names
    }
    for _c in cleaned:
        if _c.get("name"):
            valid_char_names_cf.add(_c["name"].casefold())

    cleaned_edges: list[dict[str, Any]] = []
    raw_edges = parsed.get("character_edges")
    if isinstance(raw_edges, list):
        for edge in raw_edges[:16]:
            if not isinstance(edge, dict):
                continue
            src = str(edge.get("source") or edge.get("source_name") or "").strip()[:60]
            tgt = str(edge.get("target") or edge.get("target_name") or "").strip()[:60]
            if not src or not tgt or src.casefold() == tgt.casefold():
                continue
            if src.casefold() in known_places_cf or tgt.casefold() in known_places_cf:
                continue
            if valid_char_names_cf and (
                src.casefold() not in valid_char_names_cf
                or tgt.casefold() not in valid_char_names_cf
            ):
                continue
            try:
                w = max(0, min(100, int(edge.get("weight", 50))))
            except (TypeError, ValueError):
                w = 50
            cleaned_edges.append(
                {
                    "source_name": src,
                    "target_name": tgt,
                    "weight": w,
                    "relation_label": str(edge.get("relation_label") or edge.get("label") or "").strip()[:60],
                    "notes": str(edge.get("notes") or "").strip()[:240],
                }
            )

    cleaned_locs: list[dict[str, Any]] = []
    raw_locs = parsed.get("locations")
    if isinstance(raw_locs, list):
        for loc in raw_locs[:12]:
            if not isinstance(loc, dict):
                continue
            lname = str(loc.get("name") or "").strip()[:120]
            if not lname or lname.casefold() in valid_char_names_cf:
                continue
            cleaned_locs.append(
                {
                    "name": lname,
                    "description": str(loc.get("description") or "").strip()[:320],
                    "atmosphere": str(loc.get("atmosphere") or "").strip()[:120],
                }
            )

    cleaned_loc_edges: list[dict[str, Any]] = []
    raw_loc_edges = parsed.get("location_edges")
    if isinstance(raw_loc_edges, list):
        for le in raw_loc_edges[:12]:
            if not isinstance(le, dict):
                continue
            fl = str(le.get("from_location") or le.get("from") or "").strip()[:120]
            tl = str(le.get("to_location") or le.get("to") or "").strip()[:120]
            if not fl or not tl or fl.casefold() == tl.casefold():
                continue
            cleaned_loc_edges.append(
                {
                    "from_location": fl,
                    "to_location": tl,
                    "travel_note": str(le.get("travel_note") or "").strip()[:120],
                }
            )

    def _clean_optional_text(val: Any, max_len: int) -> str | None:
        if not isinstance(val, str):
            return None
        s = val.strip()
        if not s or s.lower() in {"null", "none", "нет", "без изменений"}:
            return None
        return s[:max_len]

    new_scene = _clean_optional_text(parsed.get("current_scene"), 1200)
    new_world = _clean_optional_text(parsed.get("world_setting"), 5500)
    new_protag = _clean_optional_text(parsed.get("protagonist_profile"), 2800)
    summary_append = _clean_optional_text(parsed.get("story_summary_append"), 600)

    if new_world and new_world == (chat.get("world_setting") or "").strip():
        new_world = None
    if new_protag and new_protag == (chat.get("protagonist_profile") or "").strip():
        new_protag = None

    # Parse v3.1.0/v3.9.0 formal modules: clock (with deterministic progression/rollover), secrets, plot_threads, items, episode
    prev_clock = (world_graph or {}).get("clock") if isinstance(world_graph, dict) else None
    cleaned_clock: dict[str, Any] | None = _reconcile_turn_clock(parsed.get("clock"), prev_clock)

    cleaned_secrets: list[dict[str, Any]] = []
    raw_secrets = parsed.get("secrets")
    if isinstance(raw_secrets, list):
        for sec in raw_secrets[:8]:
            if not isinstance(sec, dict):
                continue
            fact = str(sec.get("fact") or "").strip()[:300]
            if not fact:
                continue
            kb = sec.get("known_by") if isinstance(sec.get("known_by"), list) else []
            hf = sec.get("hidden_from") if isinstance(sec.get("hidden_from"), list) else []
            cleaned_secrets.append(
                {
                    "fact": fact,
                    "known_by": [str(x).strip()[:60] for x in kb if str(x).strip()][:15],
                    "hidden_from": [str(x).strip()[:60] for x in hf if str(x).strip()][:15],
                }
            )

    cleaned_threads: list[dict[str, Any]] = []
    raw_threads = parsed.get("plot_threads")
    if isinstance(raw_threads, list):
        for th in raw_threads[:8]:
            if not isinstance(th, dict):
                continue
            title = str(th.get("title") or "").strip()[:160]
            if not title:
                continue
            st = str(th.get("status") or "active").strip().lower()
            if st not in ("active", "resolved", "failed"):
                st = "active"
            inv = th.get("involved_characters") if isinstance(th.get("involved_characters"), list) else []
            cleaned_threads.append(
                {
                    "title": title,
                    "status": st,
                    "deadline_day": str(th.get("deadline_day") or "").strip()[:40],
                    "involved_characters": [str(x).strip()[:60] for x in inv if str(x).strip()][:10],
                    "next_beat": str(th.get("next_beat") or "").strip()[:240],
                }
            )

    cleaned_items: list[dict[str, Any]] = []
    raw_items = parsed.get("items")
    if isinstance(raw_items, list):
        for it in raw_items[:10]:
            if not isinstance(it, dict):
                continue
            iname = str(it.get("name") or "").strip()[:120]
            if not iname:
                continue
            otype = str(it.get("owner_type") or "character").strip().lower()
            if otype not in ("character", "location"):
                otype = "character"
            cleaned_items.append(
                {
                    "name": iname,
                    "owner_type": otype,
                    "owner_name": str(it.get("owner_name") or "").strip()[:120],
                    "state": str(it.get("state") or "").strip()[:140],
                    "significance": str(it.get("significance") or "").strip()[:240],
                }
            )

    cleaned_episode: dict[str, Any] | None = None
    raw_ep = parsed.get("episode")
    if isinstance(raw_ep, dict):
        ep_sum = str(raw_ep.get("summary") or "").strip()[:400]
        if ep_sum:
            ep_parts = raw_ep.get("participants") if isinstance(raw_ep.get("participants"), list) else []
            ep_tags = raw_ep.get("tags") if isinstance(raw_ep.get("tags"), list) else []
            cleaned_episode = {
                "summary": ep_sum,
                "location_name": str(raw_ep.get("location_name") or "").strip()[:120],
                "participants": [str(x).strip()[:60] for x in ep_parts if str(x).strip()][:12],
                "tags": [str(x).strip()[:40] for x in ep_tags if str(x).strip()][:8],
            }

    cleaned_structures: list[dict[str, Any]] = []
    raw_structs = parsed.get("structures")
    if isinstance(raw_structs, list):
        for st_item in raw_structs[:6]:
            if not isinstance(st_item, dict):
                continue
            s_name = str(st_item.get("name") or "").strip()[:120]
            if not s_name:
                continue
            s_zones = []
            for z in (st_item.get("zones") or [])[:16]:
                if isinstance(z, dict) and str(z.get("name") or "").strip():
                    s_zones.append({
                        "name": str(z.get("name") or "").strip()[:100],
                        "floor": str(z.get("floor") or "").strip()[:60],
                        "description": str(z.get("description") or "").strip()[:320],
                        "features": str(z.get("features") or "").strip()[:240],
                    })
            s_edges = []
            for ze in (st_item.get("zone_edges") or [])[:24]:
                if not isinstance(ze, dict):
                    continue
                fz = str(ze.get("from_zone") or ze.get("from") or "").strip()[:100]
                tz = str(ze.get("to_zone") or ze.get("to") or "").strip()[:100]
                if fz and tz and fz.casefold() != tz.casefold():
                    s_edges.append({
                        "from_zone": fz,
                        "to_zone": tz,
                        "connection_type": str(ze.get("connection_type") or "проход").strip()[:50],
                        "is_locked": bool(ze.get("is_locked", False)),
                        "is_one_way": bool(ze.get("is_one_way", False)),
                        "note": str(ze.get("note") or "").strip()[:180],
                    })
            props_raw = st_item.get("properties")
            s_props = {str(k)[:60]: str(v)[:200] for k, v in props_raw.items()} if isinstance(props_raw, dict) else {}
            cleaned_structures.append({
                "location_name": str(st_item.get("location_name") or "").strip()[:120],
                "name": s_name,
                "type_key": str(st_item.get("type_key") or "").strip()[:64],
                "type_name": str(st_item.get("type_name") or "").strip()[:120],
                "description": str(st_item.get("description") or "").strip()[:480],
                "properties": s_props,
                "zones": s_zones,
                "zone_edges": s_edges,
            })

    cleaned_new_types: list[dict[str, Any]] = []
    raw_ntypes = parsed.get("new_structure_types")
    if isinstance(raw_ntypes, list):
        for nt in raw_ntypes[:3]:
            if not isinstance(nt, dict):
                continue
            nt_name = str(nt.get("name") or "").strip()[:100]
            if not nt_name:
                continue
            cleaned_new_types.append({
                "type_key": str(nt.get("type_key") or "").strip()[:64],
                "name": nt_name,
                "category": str(nt.get("category") or "custom").strip()[:40],
                "description": str(nt.get("description") or "").strip()[:400],
                "fixed_traits": nt.get("fixed_traits") if isinstance(nt.get("fixed_traits"), dict) else {},
                "default_zones": nt.get("default_zones") if isinstance(nt.get("default_zones"), list) else [],
                "default_edges": nt.get("default_edges") if isinstance(nt.get("default_edges"), list) else [],
            })

    cleaned_delete_structures: list[dict[str, str]] = []
    raw_del_st = parsed.get("delete_structures")
    if isinstance(raw_del_st, list):
        for ds in raw_del_st[:6]:
            if isinstance(ds, str) and ds.strip():
                cleaned_delete_structures.append({
                    "name": ds.strip()[:120],
                    "location_name": "",
                    "reason": "",
                })
            elif isinstance(ds, dict):
                ds_name = str(ds.get("name") or "").strip()[:120]
                if ds_name:
                    cleaned_delete_structures.append({
                        "name": ds_name,
                        "location_name": str(ds.get("location_name") or "").strip()[:120],
                        "reason": str(ds.get("reason") or "").strip()[:200],
                    })

    return {
        "characters": cleaned,
        "character_edges": cleaned_edges,
        "locations": cleaned_locs,
        "location_edges": cleaned_loc_edges,
        "structures": cleaned_structures,
        "new_structure_types": cleaned_new_types,
        "delete_structures": cleaned_delete_structures,
        "clock": cleaned_clock,
        "secrets": cleaned_secrets,
        "plot_threads": cleaned_threads,
        "items": cleaned_items,
        "episode": cleaned_episode,
        "current_scene": new_scene,
        "world_setting": new_world,
        "protagonist_profile": new_protag,
        "story_summary_append": summary_append,
        "illustration": _parse_illustration_block(parsed.get("illustration")),
    }



STORY_SUMMARY_MAX_CHARS = 5500


def append_story_summary(
    existing: str,
    addition: str,
    max_chars: int = STORY_SUMMARY_MAX_CHARS,
) -> str:
    """Добавляет новую запись в хронику сюжета с дедупликацией и скользящим окном по хвосту."""
    old = (existing or "").strip()
    add = (addition or "").strip()
    if not add:
        return old
    if old and add in old:
        return old
    combined = f"{old}\n{add}" if old else add
    if max_chars <= 0 or len(combined) <= max_chars:
        return combined

    tail = combined[-max_chars:]
    boundary_limit = min(400, len(tail) // 3)
    nl_idx = tail.find("\n", 0, boundary_limit)
    if nl_idx != -1:
        tail = tail[nl_idx + 1 :]
    else:
        sent_idx = tail.find(". ", 0, boundary_limit)
        if sent_idx != -1:
            tail = tail[sent_idx + 2 :]
        else:
            ws_idx = tail.find(" ", 0, min(80, len(tail)))
            if ws_idx != -1:
                tail = tail[ws_idx + 1 :]
    return tail.lstrip()


async def summarize_story_chunk(
    llm: BaseLLMEngine,
    existing_summary: str,
    messages_to_compress: list[dict[str, Any]],
) -> str:
    """Сжимает старые сцены в краткую хронику сюжета для долгой памяти."""
    if not messages_to_compress:
        return existing_summary

    transcript = "\n".join(
        f"{'ГГ' if m['role'] == 'user' else 'Мир'}: {m['content']}"
        for m in messages_to_compress
    )

    prompt = (
        "Ты — летописец интерактивной романтической истории. "
        "Объедини прошлую хронику и новые сцены в один связный, компактный пересказ (1-2 абзаца, до 180 слов) на русском языке. "
        "Обязательно сохрани: ключевые события, места, данные обещания, тайны и то, как изменились отношения между героями. "
        "Без лишней воды."
    )
    body = (
        f"Прошлая хроника:\n{existing_summary or '(пока пусто)'}\n\n"
        f"Новые сцены для добавления в хронику:\n{transcript}"
    )
    result = await llm.complete_once(
        [
            {"role": "system", "content": prompt},
            {"role": "user", "content": body},
        ],
        temperature=0.3,
        max_tokens=450,
        top_p=0.9,
        enable_thinking=False,
    )
    cleaned = re.sub(r"<think>[\s\S]*?</think>", "", result).strip()
    return cleaned or existing_summary


async def narrate_graph_changes(
    llm: BaseLLMEngine,
    *,
    chat: dict[str, Any],
    graph_type: str,
    changes: list[str],
    characters: list[dict[str, Any]],
    locations: list[dict[str, Any]],
    clock: dict[str, Any] | None = None,
    recent_messages: list[dict[str, Any]] | None = None,
) -> str:
    """Художественно вписывает ручные правки графа персонажей или локаций в события мира."""
    clean_changes = [str(c).strip() for c in (changes or []) if str(c).strip()][:30]
    if not clean_changes:
        return ""

    graph_label = "графе локаций и маршрутов" if graph_type == "locations" else "графе персонажей и отношений"

    clock_line = ""
    if clock:
        clock_line = (
            f"Текущее время мира: День {clock.get('day_number', 1)}, "
            f"{clock.get('time_of_day', '')} ({clock.get('clock_time', '')}), "
            f"погода: {clock.get('weather', 'ясно')}, сезон: {clock.get('season', '')}."
        )

    chars_lines = []
    for c in (characters or [])[:18]:
        status = "жив(а)" if c.get("is_alive", True) else "погиб(ла)"
        loc = f", локация: {c.get('location_name')}" if c.get("location_name") else ""
        role = f" ({c.get('role')})" if c.get("role") else ""
        chars_lines.append(f"- {c.get('name', '?')}{role} — {status}{loc}")

    loc_lines = [
        f"- {l.get('name', '?')}" + (f" ({l.get('atmosphere')})" if l.get("atmosphere") else "")
        for l in (locations or [])[:16]
    ]

    recent_text = ""
    if recent_messages:
        snippet = []
        for m in recent_messages[-4:]:
            who = "ГГ" if m.get("role") == "user" else "Мир"
            txt = (m.get("content") or "").strip()
            if len(txt) > 350:
                txt = txt[:350] + "…"
            snippet.append(f"{who}: {txt}")
        recent_text = "\n".join(snippet)

    changes_block = "\n".join(f"- {c}" for c in clean_changes)

    system_prompt = (
        "Ты — талантливый рассказчик и мастер мира интерактивной романтической и драматической истории. "
        "Пользователь играет за главную героиню [ГГ].\n"
        f"В мире только что произошли структурные перемены ({graph_label}). "
        "Твоя задача — художественно, логично и правдоподобно ОБЪЯСНИТЬ и вписать КАЖДОЕ изменение в события истории: "
        "почему и как погиб или появился персонаж, из-за чего изменились отношения или чувства, почему персонаж сменил место, "
        "образ или состояние, из-за чего пропала, разрушилась или открылась локация, почему появился или перекрылся путь.\n"
        "ЖЁСТКИЕ ПРАВИЛА:\n"
        "1. Пиши строго на русском языке, в стиле художественного повествования этой истории (1–3 цельных абзаца).\n"
        "2. Обязательно логично обыграй ВСЕ перечисленные изменения — не пропускай ни одного.\n"
        "3. НЕ пиши от лица [ГГ], НЕ приписывай [ГГ] реплики, решения, действия или мысли — описывай только события мира, "
        "слухи, вести, поступки других персонажей и то, что [ГГ] видит или узнаёт со стороны.\n"
        "4. НИКАКИХ мета-комментариев вроде «граф обновлён», «пользователь изменил», списков или системных тегов — только живой текст мира."
    )

    world_parts = []
    if chat.get("story_world"):
        world_parts.append(f"Мир и сеттинг: {chat['story_world'][:600]}")
    if chat.get("story_summary"):
        world_parts.append(f"Хроника событий: {chat['story_summary'][:500]}")
    if clock_line:
        world_parts.append(clock_line)
    if chars_lines:
        world_parts.append("Актуальные персонажи:\n" + "\n".join(chars_lines))
    if loc_lines:
        world_parts.append("Актуальные локации:\n" + "\n".join(loc_lines))
    if recent_text:
        world_parts.append("Недавние события сцены:\n" + recent_text)

    user_prompt = (
        "Контекст истории:\n"
        + "\n\n".join(world_parts)
        + "\n\nСПИСОК ИЗМЕНЕНИЙ, КОТОРЫЕ НУЖНО ЕСТЕСТВЕННО ОБЪЯСНИТЬ И ОПИСАТЬ В МИРЕ:\n"
        + changes_block
        + "\n\nНапиши связный художественный фрагмент-хронику, объясняющий, как и почему всё это произошло в мире."
    )

    result = await llm.complete_once(
        [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        temperature=0.75,
        max_tokens=700,
        top_p=0.92,
        enable_thinking=False,
    )
    cleaned = re.sub(r"<think>[\s\S]*?</think>", "", result).strip()
    return cleaned

