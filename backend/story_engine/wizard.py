from __future__ import annotations

import re
from typing import Any

from ..llm_engine import BaseLLMEngine
from .characters import (
    ORIENTATION_LABELS,
    RELATIONSHIP_SCALE_GUIDE,
    _enforce_orientation_tag,
    _extract_protagonist_name,
    _is_location_like_entity,
    _pick_proper_character_name,
    _reconcile_relationship_score,
    _sort_protagonist_first,
    normalize_character_tag,
    normalize_orientation,
    orientation_prompt_rule,
    relationship_label_for,
)
from .json_utils import _extract_json_object, _strip_trailing_json_leak
from .world_state import _parse_hhmm, _time_of_day_for_hour


DRAMA_LEVEL_LABELS: dict[int, str] = {
    1: "1/5 — Лёгкая романтика, чувственность и минимум тяжёлых конфликтов",
    2: "2/5 — Умеренная интрига, лёгкая ревность и эмоциональное притяжение",
    3: "3/5 — Накал страстей, острые диалоги, соперничество и тайны",
    4: "4/5 — Высокая драма, сложные моральные выборы, секреты и риск",
    5: "5/5 — Предельный накал, роковые страсти, предательства и борьба за любовь",
}


async def generate_wizard_suggestions(llm: BaseLLMEngine) -> dict[str, list[str]]:
    """Генерирует свежие разнообразные варианты романтических сеттингов и мужских архетипов."""
    prompt = (
        "Ты — редактор романтических, любовных и чувственных историй, где главная героиня — девушка.\n"
        "Придумай свежий список ОБОБЩЁННЫХ, глобальных жанров/сеттингов истории и широких типажей главного героя мужчины строго на русском языке.\n"
        "Верни ТОЛЬКО валидный JSON-объект без пояснений:\n"
        "{\n"
        '  "plot_settings": ["7 разных обобщённых романтических жанров или крупных сеттингов (2-3 слова), например: Мафиозная романтика, Королевский брак, Контракт с миллиардером, Элитарный университет, Тёмное фэнтези, Аристократическая романтика"],\n'
        '  "male_archetypes": ["6 разных обобщённых типажей мужчины (2-4 слова), например: Властный альфа, Холодный аристократ, Опасный собственник, Харизматичный искуситель"]\n'
        "}\n"
        "НЕ пиши узкие микро-сцены — только широкие, узнаваемые жанры и архетипы."
    )
    raw = await llm.complete_once(
        [
            {"role": "system", "content": prompt},
            {"role": "user", "content": "Сгенерируй новую подборку вариантов для романтической истории."},
        ],
        temperature=0.95,
        max_tokens=550,
        top_p=0.95,
        enable_thinking=False,
    )
    parsed = _extract_json_object(raw) or {}
    plots = [
        str(x).strip()[:80]
        for x in (parsed.get("plot_settings") or [])
        if str(x).strip()
    ][:7]
    archetypes = [
        str(x).strip()[:80]
        for x in (parsed.get("male_archetypes") or [])
        if str(x).strip()
    ][:6]
    return {
        "plot_settings": plots,
        "male_archetypes": archetypes,
    }


async def enhance_story_setup(
    llm: BaseLLMEngine,
    raw_idea: str = "",
    *,
    source_work: str = "",
    source_work_context: str = "",
    existing_world: str = "",
    existing_protagonist: str = "",
    plot_setting: str = "",
    male_lead_archetype: str = "",
    initial_relations: list[str] | None = None,
    drama_level: int = 3,
    romance_arc: str = "",
    extra_wishes: str = "",
    protagonist_orientation: str = "men",
    auto_generate_characters: bool = True,
    manual_characters: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Создаёт проработанный мир, анкету главной героини-девушки, персонажей и завязку по настройкам мастера."""
    rels = [str(r).strip() for r in (initial_relations or []) if str(r).strip()]
    drama_clamped = max(1, min(5, int(drama_level or 3)))
    drama_desc = DRAMA_LEVEL_LABELS.get(drama_clamped, DRAMA_LEVEL_LABELS[3])
    manual_list = manual_characters or []

    clean_source_work = (source_work or "").strip()
    clean_source_ctx = (source_work_context or "").strip()
    has_structured = any([
        clean_source_work,
        plot_setting.strip(),
        male_lead_archetype.strip(),
        rels,
        romance_arc.strip(),
        extra_wishes.strip(),
    ])
    if not has_structured and not (raw_idea or "").strip() and not existing_world.strip():
        raise ValueError("Выберите произведение-источник, основу сюжета или заполните параметры истории.")

    if clean_source_work:
        char_rule = (
            f"- В массив \"characters\" ОБЯЗАТЕЛЬНО включи 4-6 РЕАЛЬНЫХ КАНОНИЧНЫХ персонажей из произведения «{clean_source_work}»:\n"
            f"  1) ПЕРВЫМ элементом ВСЕГДА должна быть главная героиня (роль игрока) с \"tag\": \"protagonist\" — используй каноничную женскую героиню из «{clean_source_work}» (если пользователь не попросил оригинальную героиню), либо героиню с именем, органичным для культуры и эпохи «{clean_source_work}», с тем же именем, что и в protagonist_profile.\n"
            f"  2) ВСЕ остальные NPC (любовные интересы, супруг/жених, враги/соперники, друзья, семья) ОБЯЗАНЫ быть РЕАЛЬНЫМИ КАНОНИЧНЫМИ ПЕРСОНАЖАМИ из «{clean_source_work}» с их настоящими каноничными именами и фамилиями! Подбирай среди каноничных героев тех, кто лучше всего соответствует выбранной ориентации героини, типажу главного героя и исходным отношениям. КАТЕГОРИЧЕСКИ ЗАПРЕЩЕНО придумывать случайных посторонних NPC вместо персонажей «{clean_source_work}»!\n"
            "  3) Каждому персонажу строго задай поле \"tag\" из списка: \"protagonist\", \"love_interest\", \"spouse\", \"enemy\", \"family\", \"friend\", \"other\".\n"
            if auto_generate_characters
            else f"- Пользователь отключил автогенерацию новых персонажей: включи в \"characters\" ТОЛЬКО карточку главной героини из мира «{clean_source_work}» с \"tag\": \"protagonist\" (если её ещё нет среди добавленных вручную).\n"
        )
        name_schema_hint = f'"Настоящее каноничное имя персонажа из произведения «{clean_source_work}» (НЕ роль и НЕ вымышленное постороннее имя!)"'
        name_rule = (
            f"- ИМЕНА ПЕРСОНАЖЕЙ (СТРОГИЙ КАНОН «{clean_source_work}»): для ВСЕХ NPC используй ТОЛЬКО настоящие каноничные имена и фамилии персонажей из «{clean_source_work}» в их общепринятой русской транскрипции/переводе! "
            "КАТЕГОРИЧЕСКИ ЗАПРЕЩЕНО подменять каноничных персонажей выдуманными посторонними именами, а также писать в поле \"name\" роли или общие слова («Босс», «Героиня», «Отец», «Муж», «Незнакомец», «Подруга») — роль указывай ТОЛЬКО в поле \"role\"! В world_setting, protagonist_profile и opening_scene используй эти же каноничные имена.\n"
        )
        source_work_rule = (
            f'- ПРОИЗВЕДЕНИЕ-ИСТОЧНИК СЕТТИНГА (ВЫСШИЙ ПРИОРИТЕТ, ГЛОБАЛЬНЫЙ КАНОН): ВСЯ история ОБЯЗАТЕЛЬНО строится во вселенной произведения «{clean_source_work}». '
            'Опирайся на предоставленную справку из интернета (особенно на имена каноничных персонажей!) и на свои глубокие знания канона этого произведения: его мир, эпоху, законы/магию/технологии, фракции, географию, реальные каноничные локации и РЕАЛЬНЫХ КАНОНИЧНЫХ ПЕРСОНАЖЕЙ с их настоящими именами и характерами. '
            f'В поле "world_setting" обязательно явно укажи, что действие разворачивается во вселенной «{clean_source_work}», и раскрой ключевые каноничные правила этого мира. '
            'Все локации, структуры, NPC, связи между ними и первая сцена должны принадлежать канону этого произведения; выбранные пользователем основа сюжета, типаж и романтическая линия задают угол и динамику отношений МЕЖДУ КАНОНИЧНЫМИ ПЕРСОНАЖАМИ этого произведения, а НЕ заменяют их выдуманными людьми.\n'
        )
    else:
        char_rule = (
            "- В массив \"characters\" ОБЯЗАТЕЛЬНО включи ВСЕХ значимых персонажей сюжета (обычно 3-6 персонажей):\n"
            "  1) ПЕРВЫМ элементом ВСЕГДА должна быть сама главная героиня (роль игрока) с \"tag\": \"protagonist\", с тем же именем и образом, что и в protagonist_profile.\n"
            "  2) Все остальные значимые герои сюжета: главный мужчина / муж / жених (\"spouse\" или \"love_interest\"), потенциальные любовные интересы (\"love_interest\"), враги и соперники (\"enemy\"), значимые члены семьи (\"family\"), близкие друзья/союзники (\"friend\") — все, кто играет заметную роль в завязке.\n"
            "  3) Каждому персонажу строго задай поле \"tag\" из списка: \"protagonist\", \"love_interest\", \"spouse\", \"enemy\", \"family\", \"friend\", \"other\".\n"
            if auto_generate_characters
            else "- Пользователь отключил автогенерацию новых персонажей: включи в \"characters\" ТОЛЬКО карточку самой главной героини с \"tag\": \"protagonist\" (если её ещё нет среди добавленных вручную).\n"
        )
        name_schema_hint = '"Настоящее личное имя (например: Алина, Виктор Морозов, Даниэль — НЕ роль и НЕ титул!)"'
        name_rule = (
            "- ИМЕНА ПЕРСОНАЖЕЙ: у КАЖДОГО персонажа (включая ГГ и всех NPC) в поле \"name\" ОБЯЗАТЕЛЬНО должно быть настоящее личное имя (или имя и фамилия, например «Алина», «Виктор», «Даниэль Корсо»). "
            "КАТЕГОРИЧЕСКИ ЗАПРЕЩЕНО писать в поле \"name\" роли, титулы или прозвища («Босс», «Мафиозный босс», «Героиня», «Главная героиня», «Отец», «Муж», «Незнакомец», «Подруга») — роль указывай ТОЛЬКО в поле \"role\"! В тексте world_setting, protagonist_profile и opening_scene используй эти же настоящие имена.\n"
        )
        source_work_rule = ""

    system_prompt = (
        "Ты — опытный автор и редактор интерактивных романтических, любовных и чувственных/эротических историй.\n"
        "Главная героиня истории — ВСЕГДА девушка (роль игрока). Всё повествование и завязка строятся вокруг неё.\n"
        "Твоя задача — на основе выбранных пользователем параметров создать глубоко проработанный, атмосферный и живой старт истории строго на русском языке.\n"
        "Верни ТОЛЬКО валидный JSON-объект без лишних пояснений следующего вида:\n"
        "{\n"
        '  "title": "Короткое атмосферное название истории (2-5 слов)",\n'
        '  "world_setting": "Детальное описание мира/локации, атмосферы, исходной ситуации, уровня драматичности, правил развития романтической линии и скрытого конфликта (5-7 предложений)",\n'
        '  "protagonist_profile": "Проработанный образ главной героини-девушки (роль игрока): её положение в истории, характер, сильные стороны, притягательность и личная цель (3-5 предложений)",\n'
        '  "opening_scene": "Первая живая вводная сцена, погружающая главную героиню-девушку в начало истории от 2-го лица (женский род: «ты...»), с атмосферой, интригой и естественной паузой для её первого шага (3-5 предложений, без реплик и решений за героиню)",\n'
        '  "clock": {\n'
        '    "day_number": 1,\n'
        '    "weekday": "Пятница",\n'
        '    "time_of_day": "вечер",\n'
        '    "exact_time": "19:30",\n'
        '    "weather": "прохладный дождь",\n'
        '    "season": "осень"\n'
        '  },\n'
        '  "locations": [\n'
        '    {\n'
        '      "name": "Короткое название стартовой локации (где начинается первая сцена)",\n'
        '      "description": "Краткое описание места (1-2 предложения)",\n'
        '      "atmosphere": "Атмосфера (2-4 слова)"\n'
        '    }\n'
        '  ],\n'
        '  "location_edges": [\n'
        '    {"from_location": "Локация A", "to_location": "Локация B", "travel_note": "как пройти/доехать"}\n'
        '  ],\n'
        '  "structures": [\n'
        '    {"location_name": "Локация из locations", "name": "Название структуры", "type_key": "building_house | mansion_castle | street_quarter | forest_park | tavern_venue | transport_vehicle", "description": "1 короткое предложение"}\n'
        '  ],\n'
        '  "characters": [\n'
        "    {\n"
        f'      "name": {name_schema_hint},\n'
        '      "tag": "protagonist | love_interest | spouse | enemy | family | friend | other",\n'
        '      "location_name": "Точное название локации из массива locations, где персонаж находится в начале",\n'
        '      "structure_name": "Точное название структуры из массива structures, где персонаж находится в начале",\n'
        '      "zone_name": "Точное название зоны/комнаты внутри этой структуры, где персонаж находится в начале",\n'
        '      "role": "Роль в сюжете",\n'
        '      "mood": "Стартовое настроение",\n'
        '      "relationship": "<индивидуальное целое число 0..100 строго по отношению этого персонажа к ГГ>",\n'
        '      "traits": ["черта 1", "черта 2", "черта 3", "черта 4"],\n'
        '      "notes": "Внешность, харизма, манера речи, отношение к героине, связи с другими персонажами и личная тайна (1-2 предложения)"\n'
        "    }\n"
        "  ],\n"
        '  "character_edges": [\n'
        '    {"source_name": "Имя NPC 1", "target_name": "Имя NPC 2", "weight": 65, "relation_label": "родственники / соперники / доверенные лица", "notes": "суть их связи"}\n'
        '  ]\n'
        "}\n"
        "Правила:\n"
        f"{source_work_rule}"
        f"{char_rule}"
        f"- {orientation_prompt_rule(protagonist_orientation)}\n"
        f"{name_rule}"
        f"- {RELATIONSHIP_SCALE_GUIDE}\n"
        "- Обязательно учти уровень драматичности, исходные отношения и выбранный вектор развития романтической линии.\n"
        "- Если пользователь выбрал СРАЗУ НЕСКОЛЬКО вариантов в каком-либо пункте (несколько жанров/сеттингов, несколько типажей/черт главного героя, несколько типов отношений или линий развития романа) — ОБЯЗАТЕЛЬНО органично объедини и учти КАЖДЫЙ выбранный вариант в описании мира, персонажах и первой сцене, не пропуская ни одного.\n"
        "- ЛОКАЦИИ (\"locations\" и \"location_edges\"): ОБЯЗАТЕЛЬНО создай 3-5 ключевых локаций мира и 2-5 логичных переходов между ними. Первой в списке поставь локацию, где происходит opening_scene. Каждому персонажу (и ГГ в первую очередь!) укажи location_name строго из созданных локаций.\n"
        "- ВНУТРЕННИЕ СТРУКТУРЫ (\"structures\"): ОБЯЗАТЕЛЬНО укажи 2-4 ключевые стартовые структуры внутри созданных локаций (первой — где начинается opening_scene) КОМПАКТНО через готовый type_key из библиотеки (building_house, mansion_castle, street_quarter, forest_park, tavern_venue, transport_vehicle) — зоны и проходы подставятся из шаблона автоматически! Персонажам укажи structure_name из этого списка (и при желании zone_name, например «Гостиная», «Холл», «Спальня», «Общий зал»).\n"
        "- СВЯЗИ МЕЖДУ NPC (\"character_edges\"): ОБЯЗАТЕЛЬНО создай 2-6 связей МЕЖДУ самими NPC (не дублируя связь с ГГ — отношения с ГГ уже в поле relationship), чтобы герои жили в одном мире: знали друг друга, враждовали, дружили, служили, состояли в семье или имели общие тайны.\n"
        "- ВРЕМЯ И ПОГОДА (\"clock\"): задай логичное стартовое время (exact_time в формате ЧЧ:ММ), время суток, день недели, погоду и сезон, которые совпадают с opening_scene и сеттингом.\n"
        "- Пиши строго на грамотном литературном русском языке."
    )

    orient = normalize_orientation(protagonist_orientation)
    user_parts: list[str] = []
    if clean_source_work:
        user_parts.append(
            f"ГЛОБАЛЬНОЕ ПРОИЗВЕДЕНИЕ-ИСТОЧНИК СЕТТИНГА (ОБЯЗАТЕЛЬНАЯ ОСНОВА ВСЕЙ ИСТОРИИ): «{clean_source_work}»."
        )
        if clean_source_ctx:
            user_parts.append(
                f"Справка о произведении «{clean_source_work}» из интернета (используй вместе со своими знаниями канона):\n{clean_source_ctx}"
            )
        else:
            user_parts.append(
                f"Опирайся на свои подробные знания произведения «{clean_source_work}» — его лор, сеттинг, локации, правила мира и каноничных персонажей."
            )
    user_parts.append(
        f"Главная героиня (игрок): девушка. Ориентация главной героини (любовные интересы): {ORIENTATION_LABELS[orient]}."
    )
    if plot_setting.strip():
        user_parts.append(f"Основа сюжета: {plot_setting.strip()}")
    if male_lead_archetype.strip():
        lead_lbl = (
            "Характер главного героя мужчины"
            if orient == "men"
            else ("Характер главной любовной интереса (девушки)" if orient == "women" else "Характер главного любовного интереса")
        )
        user_parts.append(f"{lead_lbl}: {male_lead_archetype.strip()}")
    if rels:
        user_parts.append(f"Отношения в начале истории: {', '.join(rels)}")
    user_parts.append(f"Уровень драматичности: {drama_desc}")
    if romance_arc.strip():
        user_parts.append(f"Развитие романтической линии: {romance_arc.strip()}")
    if extra_wishes.strip():
        user_parts.append(f"Дополнительные пожелания пользователя:\n{extra_wishes.strip()}")
    if manual_list:
        compact_manual = [
            f"{c.get('name', '')} ({c.get('role', '')}) — {c.get('notes', '')}"
            for c in manual_list
            if c.get("name")
        ]
        if compact_manual:
            user_parts.append("Уже добавленные пользователем персонажи:\n- " + "\n- ".join(compact_manual))
    if (raw_idea or "").strip():
        user_parts.append(f"Дополнительная идея:\n{raw_idea.strip()}")
    if existing_world.strip():
        user_parts.append(f"Текущее описание мира:\n{existing_world.strip()}")
    if existing_protagonist.strip():
        user_parts.append(f"Текущая анкета главной героини:\n{existing_protagonist.strip()}")

    raw = await llm.complete_once(
        [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": "\n\n".join(user_parts)},
        ],
        temperature=0.55 if clean_source_work else 0.72,
        max_tokens=3200,
        top_p=0.9,
        enable_thinking=False,
    )
    parsed = _extract_json_object(raw) or {}

    title = _strip_trailing_json_leak(str(parsed.get("title") or ""))[:100]
    world_setting = _strip_trailing_json_leak(str(parsed.get("world_setting") or ""))[:5500]
    protagonist_profile = _strip_trailing_json_leak(str(parsed.get("protagonist_profile") or ""))[:2800]
    opening_scene = _strip_trailing_json_leak(str(parsed.get("opening_scene") or ""))[:2000]

    # Предварительно собираем названия локаций и структур, чтобы они не попали в characters при генерации истории
    setup_places_cf: set[str] = set()
    if isinstance(parsed.get("locations"), list):
        for _loc in parsed.get("locations"):
            if isinstance(_loc, dict):
                _ln = str(_loc.get("name") or "").strip()
                if _ln:
                    setup_places_cf.add(_ln.casefold())
    if isinstance(parsed.get("structures"), list):
        for _st in parsed.get("structures"):
            if isinstance(_st, dict):
                _sn = str(_st.get("name") or "").strip()
                _sln = str(_st.get("location_name") or "").strip()
                if _sn:
                    setup_places_cf.add(_sn.casefold())
                if _sln:
                    setup_places_cf.add(_sln.casefold())

    characters: list[dict[str, Any]] = []
    used_gen_names: set[str] = {(c.get("name") or "").strip().casefold() for c in manual_list if c.get("name")}
    raw_name_map: dict[str, str] = {}
    raw_chars = parsed.get("characters")
    if isinstance(raw_chars, list):
        limit = 7 if auto_generate_characters else 1
        for item in raw_chars[:limit]:
            if not isinstance(item, dict):
                continue
            raw_nm = str(item.get("name") or "").strip()[:60]
            if not raw_nm:
                continue
            role_val = str(item.get("role") or "").strip()[:120]
            notes_val = str(item.get("notes") or "").strip()[:350]
            mood_val = str(item.get("mood") or "").strip()[:60]
            tag_val = normalize_character_tag(item.get("tag"), role_val, notes_val)
            if tag_val != "protagonist" and _is_location_like_entity(raw_nm, role_val, setup_places_cf):
                continue
            tag_val = _enforce_orientation_tag(tag_val, raw_nm, role_val, mood_val, notes_val, protagonist_orientation)
            if not auto_generate_characters and tag_val != "protagonist":
                continue
            name, role_val = _pick_proper_character_name(
                raw_nm, tag_val, role_val, notes_val, used_gen_names, protagonist_orientation
            )
            raw_name_map[raw_nm.casefold()] = name
            rel = _reconcile_relationship_score(
                item.get("relationship"),
                tag_val,
                role_val,
                mood_val,
                notes_val,
                is_initial=True,
            )
            raw_traits = item.get("traits") or []
            if isinstance(raw_traits, str):
                traits = [t.strip() for t in raw_traits.split(",") if t.strip()][:6]
            elif isinstance(raw_traits, list):
                traits = [str(t).strip() for t in raw_traits if str(t).strip()][:6]
            else:
                traits = []
            loc_name_val = str(item.get("location_name") or "").strip()[:80]
            struct_name_val = str(item.get("structure_name") or "").strip()[:120]
            zone_name_val = str(item.get("zone_name") or "").strip()[:100]
            characters.append(
                {
                    "name": name,
                    "tag": tag_val,
                    "location_name": loc_name_val,
                    "structure_name": struct_name_val,
                    "zone_name": zone_name_val,
                    "role": role_val,
                    "mood": mood_val,
                    "relationship": rel,
                    "relationship_label": "" if tag_val == "protagonist" else relationship_label_for(rel),
                    "traits": traits,
                    "notes": notes_val,
                }
            )

    # Гарантируем, что главная героиня (ГГ) всегда есть среди персонажей и стоит первой
    has_manual_protag = any(c.get("tag") == "protagonist" for c in manual_list)
    has_gen_protag = any(c.get("tag") == "protagonist" for c in characters)
    if not has_gen_protag and not has_manual_protag and protagonist_profile:
        characters.insert(
            0,
            {
                "name": _extract_protagonist_name(protagonist_profile),
                "tag": "protagonist",
                "role": "Главная героиня (вы)",
                "mood": "настороженная",
                "relationship": 100,
                "relationship_label": "",
                "traits": ["главная героиня"],
                "notes": protagonist_profile[:320],
            },
        )
    characters = _sort_protagonist_first(characters)

    if not world_setting and not protagonist_profile and not opening_scene:
        cleaned_raw = re.sub(r"<think>[\s\S]*?</think>", "", raw).strip()
        world_setting = cleaned_raw[:2000] or plot_setting.strip() or raw_idea.strip()

    # Parse initial locations
    locations: list[dict[str, Any]] = []
    seen_locs: set[str] = set()
    raw_locs = parsed.get("locations")
    if isinstance(raw_locs, list):
        for loc in raw_locs[:8]:
            if not isinstance(loc, dict):
                continue
            lname = str(loc.get("name") or "").strip()[:80]
            if not lname or lname.casefold() in seen_locs:
                continue
            seen_locs.add(lname.casefold())
            locations.append(
                {
                    "name": lname,
                    "description": str(loc.get("description") or "").strip()[:400],
                    "atmosphere": str(loc.get("atmosphere") or "").strip()[:120],
                }
            )
    # Also include any location_name referenced by characters if missing
    for ch in characters:
        cloc = (ch.get("location_name") or "").strip()[:80]
        if cloc and cloc.casefold() not in seen_locs:
            seen_locs.add(cloc.casefold())
            locations.append({"name": cloc, "description": "", "atmosphere": ""})
    if not locations:
        locations.append({"name": "Главная локация", "description": "", "atmosphere": ""})
    primary_loc = locations[0]["name"]
    for ch in characters:
        if not (ch.get("location_name") or "").strip():
            ch["location_name"] = primary_loc

    # Parse initial location_edges
    location_edges: list[dict[str, Any]] = []
    seen_ledges: set[tuple[str, str]] = set()
    raw_ledges = parsed.get("location_edges")
    if isinstance(raw_ledges, list):
        for le in raw_ledges[:12]:
            if not isinstance(le, dict):
                continue
            fl = str(le.get("from_location") or "").strip()[:80]
            tl = str(le.get("to_location") or "").strip()[:80]
            if not fl or not tl or fl.casefold() == tl.casefold():
                continue
            pair = tuple(sorted((fl.casefold(), tl.casefold())))
            if pair in seen_ledges:
                continue
            seen_ledges.add(pair)
            location_edges.append(
                {
                    "from_location": fl,
                    "to_location": tl,
                    "travel_note": str(le.get("travel_note") or "").strip()[:140],
                }
            )
    # Ensure at least basic connectivity between generated locations if LLM omitted edges
    if not location_edges and len(locations) >= 2:
        for idx in range(1, len(locations)):
            location_edges.append(
                {
                    "from_location": locations[0]["name"],
                    "to_location": locations[idx]["name"],
                    "travel_note": "переход",
                }
            )

    # Parse initial character_edges (NPC <-> NPC)
    character_edges: list[dict[str, Any]] = []
    char_names_cf = {c["name"].casefold(): c["name"] for c in characters if c.get("name")}
    protag_cf = {c["name"].casefold() for c in characters if c.get("tag") == "protagonist"}
    seen_cedges: set[tuple[str, str]] = set()
    raw_cedges = parsed.get("character_edges")
    if isinstance(raw_cedges, list):
        for ce in raw_cedges[:16]:
            if not isinstance(ce, dict):
                continue
            sn = str(ce.get("source_name") or "").strip()[:60]
            tn = str(ce.get("target_name") or "").strip()[:60]
            if not sn or not tn or sn.casefold() == tn.casefold():
                continue
            sn_canon = raw_name_map.get(sn.casefold()) or char_names_cf.get(sn.casefold(), "")
            tn_canon = raw_name_map.get(tn.casefold()) or char_names_cf.get(tn.casefold(), "")
            if not sn_canon or not tn_canon:
                continue
            if sn_canon.casefold() in seen_locs or tn_canon.casefold() in seen_locs:
                continue
            # Skip protagonist edges if duplicated; focus on NPC-to-NPC
            if sn_canon.casefold() in protag_cf or tn_canon.casefold() in protag_cf:
                continue
            pair = tuple(sorted((sn_canon.casefold(), tn_canon.casefold())))
            if pair in seen_cedges:
                continue
            seen_cedges.add(pair)
            try:
                w = max(0, min(100, int(ce.get("weight", 50))))
            except (TypeError, ValueError):
                w = 50
            character_edges.append(
                {
                    "source_name": sn_canon,
                    "target_name": tn_canon,
                    "weight": w,
                    "relation_label": str(ce.get("relation_label") or "").strip()[:80] or relationship_label_for(w),
                    "notes": str(ce.get("notes") or "").strip()[:240],
                }
            )

    # Parse initial clock with sensible defaults
    raw_clk = parsed.get("clock") if isinstance(parsed.get("clock"), dict) else {}
    try:
        clk_day = max(1, int(raw_clk.get("day_number") or 1))
    except (TypeError, ValueError):
        clk_day = 1
    clk_hm = _parse_hhmm(raw_clk.get("exact_time")) or (19, 30)
    clk_exact = f"{clk_hm[0]:02d}:{clk_hm[1]:02d}"
    clk_tod = str(raw_clk.get("time_of_day") or "").strip()[:40] or _time_of_day_for_hour(clk_hm[0])
    clk_weekday = str(raw_clk.get("weekday") or "").strip()[:30] or "Пятница"
    clk_weather = str(raw_clk.get("weather") or "").strip()[:80] or "ясно"
    clk_season = str(raw_clk.get("season") or "").strip()[:40] or "осень"
    clock = {
        "day_number": clk_day,
        "weekday": clk_weekday,
        "time_of_day": clk_tod,
        "exact_time": clk_exact,
        "weather": clk_weather,
        "season": clk_season,
    }

    # Parse initial structures (2-4 key structures inside locations)
    init_structures: list[dict[str, Any]] = []
    raw_init_structs = parsed.get("structures")
    if isinstance(raw_init_structs, list):
        for st_item in raw_init_structs[:6]:
            if not isinstance(st_item, dict):
                continue
            s_name = str(st_item.get("name") or "").strip()[:120]
            if not s_name:
                continue
            s_zones = []
            for z in (st_item.get("zones") or [])[:12]:
                if isinstance(z, dict) and str(z.get("name") or "").strip():
                    s_zones.append({
                        "name": str(z.get("name") or "").strip()[:100],
                        "floor": str(z.get("floor") or "").strip()[:60],
                        "description": str(z.get("description") or "").strip()[:320],
                        "features": str(z.get("features") or "").strip()[:240],
                    })
            s_edges = []
            for ze in (st_item.get("zone_edges") or [])[:18]:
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
            s_loc = str(st_item.get("location_name") or "").strip()[:120]
            if not s_loc and locations:
                s_loc = locations[0]["name"]
            init_structures.append({
                "location_name": s_loc,
                "name": s_name,
                "type_key": str(st_item.get("type_key") or "").strip()[:64],
                "type_name": str(st_item.get("type_name") or "").strip()[:120],
                "description": str(st_item.get("description") or "").strip()[:480],
                "properties": s_props,
                "zones": s_zones,
                "zone_edges": s_edges,
            })

    init_new_types: list[dict[str, Any]] = []
    raw_init_nt = parsed.get("new_structure_types")
    if isinstance(raw_init_nt, list):
        for nt in raw_init_nt[:3]:
            if not isinstance(nt, dict):
                continue
            nt_name = str(nt.get("name") or "").strip()[:100]
            if not nt_name:
                continue
            init_new_types.append({
                "type_key": str(nt.get("type_key") or "").strip()[:64],
                "name": nt_name,
                "category": str(nt.get("category") or "custom").strip()[:40],
                "description": str(nt.get("description") or "").strip()[:400],
                "fixed_traits": nt.get("fixed_traits") if isinstance(nt.get("fixed_traits"), dict) else {},
                "default_zones": nt.get("default_zones") if isinstance(nt.get("default_zones"), list) else [],
                "default_edges": nt.get("default_edges") if isinstance(nt.get("default_edges"), list) else [],
            })

    return {
        "title": title,
        "world_setting": world_setting,
        "protagonist_profile": protagonist_profile,
        "opening_scene": opening_scene,
        "characters": characters,
        "locations": locations,
        "location_edges": location_edges,
        "character_edges": character_edges,
        "structures": init_structures,
        "new_structure_types": init_new_types,
        "clock": clock,
    }


async def regenerate_characters_and_opening(
    llm: BaseLLMEngine,
    *,
    source_work: str = "",
    source_work_context: str = "",
    title: str = "",
    world_setting: str = "",
    protagonist_profile: str = "",
    protagonist_orientation: str = "men",
    auto_generate_characters: bool = True,
    manual_characters: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Перегенерирует ТОЛЬКО персонажей и первую сцену строго по финальным отредактированным полям мира и анкеты ГГ."""
    world = (world_setting or "").strip()
    protag = (protagonist_profile or "").strip()
    clean_source_work = (source_work or "").strip()
    clean_source_ctx = (source_work_context or "").strip()
    if not world and not protag:
        raise ValueError("Заполните «Мир и сеттинг» или «Анкету главной героини» перед обновлением.")

    manual_list = manual_characters or []
    if clean_source_work:
        char_rule = (
            f"- В массив \"characters\" ОБЯЗАТЕЛЬНО включи 4-6 РЕАЛЬНЫХ КАНОНИЧНЫХ персонажей из произведения «{clean_source_work}», соответствующих отредактированному миру и анкете героини:\n"
            "  1) ПЕРВЫМ элементом ВСЕГДА должна быть главная героиня (роль игрока) с \"tag\": \"protagonist\", с точным именем и деталями из анкеты главной героини.\n"
            f"  2) ВСЕ остальные NPC ОБЯЗАНЫ быть реальными каноничными персонажами произведения «{clean_source_work}» с их настоящими каноничными именами! Не выдумывай посторонних людей, если пользователь явно не вписал их в анкету/мир.\n"
            "  3) Каждому персонажу строго задай поле \"tag\" из списка: \"protagonist\", \"love_interest\", \"spouse\", \"enemy\", \"family\", \"friend\", \"other\".\n"
            if auto_generate_characters
            else "- Пользователь отключил автогенерацию новых персонажей: включи в \"characters\" ТОЛЬКО карточку самой главной героини с \"tag\": \"protagonist\" по её анкете (если её ещё нет среди добавленных вручную).\n"
        )
        regen_name_hint = f'"Настоящее каноничное имя персонажа из «{clean_source_work}» (НЕ роль и НЕ вымышленное постороннее имя!)"'
        regen_name_rule = (
            f"- ИМЕНА ПЕРСОНАЖЕЙ (КАНОН «{clean_source_work}»): используй настоящие каноничные имена и фамилии персонажей «{clean_source_work}» (и все имена, явно указанные пользователем в отредактированных полях). "
            "КАТЕГОРИЧЕСКИ ЗАПРЕЩЕНО писать в поле \"name\" роли, титулы или прозвища («Босс», «Героиня», «Отец», «Муж», «Незнакомец», «Подруга») — роль указывай ТОЛЬКО в поле \"role\"!\n"
        )
    else:
        char_rule = (
            "- В массив \"characters\" ОБЯЗАТЕЛЬНО включи ВСЕХ значимых персонажей, упомянутых или вытекающих из отредактированного мира и анкеты героини (обычно 3-6 персонажей):\n"
            "  1) ПЕРВЫМ элементом ВСЕГДА должна быть сама главная героиня (роль игрока) с \"tag\": \"protagonist\", с точным именем и деталями из анкеты главной героини.\n"
            "  2) Все остальные значимые герои (муж/жених, любовные и потенциальные любовные интересы, враги/соперники, семья, друзья) — строго с учётом всех правок пользователя.\n"
            "  3) Каждому персонажу строго задай поле \"tag\" из списка: \"protagonist\", \"love_interest\", \"spouse\", \"enemy\", \"family\", \"friend\", \"other\".\n"
            if auto_generate_characters
            else "- Пользователь отключил автогенерацию новых персонажей: включи в \"characters\" ТОЛЬКО карточку самой главной героини с \"tag\": \"protagonist\" по её анкете (если её ещё нет среди добавленных вручную).\n"
        )
        regen_name_hint = '"Настоящее личное имя (например: Алина, Виктор Морозов, Даниэль — НЕ роль и НЕ титул!)"'
        regen_name_rule = (
            "- ИМЕНА ПЕРСОНАЖЕЙ: у КАЖДОГО персонажа (включая ГГ и всех NPC) в поле \"name\" ОБЯЗАТЕЛЬНО должно быть настоящее личное имя (или имя и фамилия, например «Алина», «Виктор», «Даниэль Корсо»). "
            "КАТЕГОРИЧЕСКИ ЗАПРЕЩЕНО писать в поле \"name\" роли, титулы или прозвища («Босс», «Мафиозный босс», «Героиня», «Главная героиня», «Отец», «Муж», «Незнакомец», «Подруга») — роль указывай ТОЛЬКО в поле \"role\"! В тексте world_setting, protagonist_profile и opening_scene используй эти же настоящие имена.\n"
        )

    system_prompt = (
        "Ты — опытный автор и редактор интерактивных романтических, любовных и чувственных/эротических историй.\n"
        "Пользователь вручную отредактировал описание мира и/или анкету главной героини (девушки — роль игрока).\n"
        "Твоя задача — строго опираясь на ЭТИ ФИНАЛЬНЫЕ ОТРЕДАКТИРОВАННЫЕ ТЕКСТЫ (не противоречь им, сохрани все имена, титулы, детали и конфликты!), "
        "заново сгенерировать актуальный список персонажей и первую вводную сцену на русском языке.\n"
        "Верни ТОЛЬКО валидный JSON-объект без пояснений следующего вида:\n"
        "{\n"
        '  "opening_scene": "Первая живая вводная сцена от 2-го лица (женский род: «ты...»), полностью соответствующая отредактированному миру, анкете героини и обновлённым персонажам (3-5 предложений, без реплик и решений за героиню)",\n'
        '  "characters": [\n'
        "    {\n"
        f'      "name": {regen_name_hint},\n'
        '      "tag": "protagonist | love_interest | spouse | enemy | family | friend | other",\n'
        '      "role": "Роль в сюжете",\n'
        '      "mood": "Стартовое настроение",\n'
        '      "relationship": "<индивидуальное целое число 0..100 строго по отношению этого персонажа к ГГ>",\n'
        '      "traits": ["черта 1", "черта 2", "черта 3", "черта 4"],\n'
        '      "notes": "Внешность, харизма, отношение к героине, связи с другими персонажами и личная тайна (1-2 предложения)"\n'
        "    }\n"
        "  ]\n"
        "}\n"
        "Правила:\n"
        f"{char_rule}"
        f"- {orientation_prompt_rule(protagonist_orientation)}\n"
        f"{regen_name_rule}"
        f"- {RELATIONSHIP_SCALE_GUIDE}\n"
        "- Строго соблюдай все имена и факты из отредактированных полей пользователя.\n"
        "- Пиши строго на грамотном литературном русском языке без опечаток."
    )

    orient = normalize_orientation(protagonist_orientation)
    user_parts: list[str] = []
    if clean_source_work:
        user_parts.append(f"ГЛОБАЛЬНОЕ ПРОИЗВЕДЕНИЕ-ИСТОЧНИК СЕТТИНГА (КАНОН): «{clean_source_work}».")
        if clean_source_ctx:
            user_parts.append(f"Справка о произведении «{clean_source_work}» и его каноничных персонажах:\n{clean_source_ctx}")
    user_parts.append(f"Ориентация главной героини (любовные интересы): {ORIENTATION_LABELS[orient]}.")
    if title.strip():
        user_parts.append(f"Название истории: {title.strip()}")
    if world:
        user_parts.append(f"Финальный «Мир и сеттинг»:\n{world}")
    if protag:
        user_parts.append(f"Финальная «Анкета главной героини» (роль игрока):\n{protag}")
    if manual_list:
        compact_manual = [
            f"{c.get('name', '')} ({c.get('role', '')}) — {c.get('notes', '')}"
            for c in manual_list
            if c.get("name")
        ]
        if compact_manual:
            user_parts.append("Уже добавленные пользователем персонажи:\n- " + "\n- ".join(compact_manual))

    raw = await llm.complete_once(
        [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": "\n\n".join(user_parts)},
        ],
        temperature=0.52 if clean_source_work else 0.68,
        max_tokens=2200,
        top_p=0.9,
        enable_thinking=False,
    )
    parsed = _extract_json_object(raw) or {}
    opening_scene = _strip_trailing_json_leak(str(parsed.get("opening_scene") or ""))[:2000]

    characters: list[dict[str, Any]] = []
    used_regen_names: set[str] = {(c.get("name") or "").strip().casefold() for c in manual_list if c.get("name")}
    raw_chars = parsed.get("characters")
    if isinstance(raw_chars, list):
        limit = 7 if auto_generate_characters else 1
        for item in raw_chars[:limit]:
            if not isinstance(item, dict):
                continue
            raw_nm = str(item.get("name") or "").strip()[:60]
            if not raw_nm:
                continue
            role_val = str(item.get("role") or "").strip()[:120]
            notes_val = str(item.get("notes") or "").strip()[:350]
            mood_val = str(item.get("mood") or "").strip()[:60]
            tag_val = normalize_character_tag(item.get("tag"), role_val, notes_val)
            tag_val = _enforce_orientation_tag(tag_val, raw_nm, role_val, mood_val, notes_val, protagonist_orientation)
            if not auto_generate_characters and tag_val != "protagonist":
                continue
            name, role_val = _pick_proper_character_name(
                raw_nm, tag_val, role_val, notes_val, used_regen_names, protagonist_orientation
            )
            rel = _reconcile_relationship_score(
                item.get("relationship"),
                tag_val,
                role_val,
                mood_val,
                notes_val,
                is_initial=True,
            )
            raw_traits = item.get("traits") or []
            if isinstance(raw_traits, str):
                traits = [t.strip() for t in raw_traits.split(",") if t.strip()][:6]
            elif isinstance(raw_traits, list):
                traits = [str(t).strip() for t in raw_traits if str(t).strip()][:6]
            else:
                traits = []
            characters.append(
                {
                    "name": name,
                    "tag": tag_val,
                    "role": role_val,
                    "mood": mood_val,
                    "relationship": rel,
                    "relationship_label": "" if tag_val == "protagonist" else relationship_label_for(rel),
                    "traits": traits,
                    "notes": notes_val,
                }
            )

    has_manual_protag = any(c.get("tag") == "protagonist" for c in manual_list)
    has_gen_protag = any(c.get("tag") == "protagonist" for c in characters)
    if not has_gen_protag and not has_manual_protag and protag:
        characters.insert(
            0,
            {
                "name": _extract_protagonist_name(protag),
                "tag": "protagonist",
                "role": "Главная героиня (вы)",
                "mood": "собранная",
                "relationship": 100,
                "relationship_label": "",
                "traits": ["главная героиня"],
                "notes": protag[:320],
            },
        )
    characters = _sort_protagonist_first(characters)

    return {
        "opening_scene": opening_scene,
        "characters": characters,
    }


async def extract_story_from_import(
    llm: BaseLLMEngine,
    messages: list[dict[str, str]],
    existing_title: str = "",
    protagonist_orientation: str = "men",
) -> dict[str, Any]:
    """Анализирует импортированную переписку и восстанавливает мир, ГГ, текущую сцену, хронику и персонажей с тегами."""
    orient = normalize_orientation(protagonist_orientation)
    if not messages:
        return {
            "title": existing_title,
            "world_setting": "",
            "protagonist_profile": "",
            "current_scene": "",
            "story_summary": "",
            "characters": [],
        }

    formatted_lines: list[str] = []
    for m in messages:
        speaker = "Главная героиня (ГГ)" if m.get("role") == "user" else "Рассказчик"
        body = (m.get("content") or "").strip()
        if body:
            formatted_lines.append(f"{speaker}: {body}")

    full_transcript = "\n\n".join(formatted_lines)
    if len(full_transcript) > 10500:
        transcript_excerpt = (
            full_transcript[:3200]
            + "\n\n[... середина переписки сокращена для экономии контекста ...]\n\n"
            + full_transcript[-7000:]
        )
    else:
        transcript_excerpt = full_transcript

    recent_tail = "\n\n".join(formatted_lines[-4:])[:2600]

    if orient == "men":
        orient_rule = (
            "- Ориентация главной героини: СТРОГО мужчины. "
            "Теги love_interest и spouse можно давать ТОЛЬКО мужским персонажам; "
            "женским персонажам (соперницам, фавориткам, подругам, родственницам) НИКОГДА не ставь love_interest или spouse."
        )
    elif orient == "women":
        orient_rule = (
            "- Ориентация главной героини: СТРОГО женщины. "
            "Теги love_interest и spouse можно давать ТОЛЬКО женским персонажам; "
            "мужским персонажам НИКОГДА не ставь love_interest или spouse."
        )
    else:
        orient_rule = (
            "- Ориентация главной героини: все вместе (романтический интерес возможен к персонажам любого пола)."
        )

    system_prompt = (
        "Ты — аналитик интерактивных романтических и художественных историй. "
        "Пользователь (всегда играет за главную героиню — ГГ) импортировал существующий ролевой диалог. "
        "Извлеки из переписки полную структурированную память, чтобы историю можно было бесшовно продолжить.\n"
        "Верни СТРОГО валидный JSON-объект без пояснений и markdown-блоков:\n"
        "{\n"
        '  "title": "Короткое название истории (2-5 слов)",\n'
        '  "world_setting": "Сеттинг, локация, эпоха, атмосфера и ключевой конфликт (3-6 предложений)",\n'
        '  "protagonist_profile": "Всё известное о главной героине (имя, статус, внешность, характер, цели, 2-4 предложения)",\n'
        '  "current_scene": "Где прямо сейчас находится героиня в последних репликах, кто физически рядом, что происходит в эту секунду (2-4 предложения)",\n'
        '  "story_summary": "Связная хроника ключевых событий, договорённостей, связей между персонажами и поворотов до текущего момента (4-8 предложений)",\n'
        '  "characters": [\n'
        "    {\n"
        '      "name": "Имя персонажа",\n'
        '      "tag": "protagonist | love_interest | spouse | enemy | family | friend | other",\n'
        '      "role": "Роль в сюжете",\n'
        '      "mood": "Текущее настроение в последних сценах",\n'
        '      "relationship": "<целое число 0-100 по шкале ниже; для protagonist поставь 0>",\n'
        '      "traits": ["черта 1", "черта 2", "черта 3"],\n'
        '      "notes": "Важные факты, секреты, динамика отношений с ГГ и другими героями (1-2 предложения)"\n'
        "    }\n"
        "  ]\n"
        "}\n"
        "Обязательные правила:\n"
        "- ПЕРВЫМ в массиве characters ОБЯЗАТЕЛЬНО включи саму главную героиню с тегом \"protagonist\" (если её имя не названо в тексте — напиши \"Главная героиня\").\n"
        "- Извлеки всех значимых действующих персонажей (до 10 вместе с ГГ).\n"
        f"{orient_rule}\n"
        f"{RELATIONSHIP_SCALE_GUIDE}\n"
        "- Пиши строго на грамотном русском языке."
    )

    user_payload = (
        f"Импортированная переписка:\n\n{transcript_excerpt}\n\n"
        f"ПОСЛЕДНИЕ РЕПЛИКИ (для точного заполнения current_scene):\n{recent_tail}"
    )

    raw = await llm.complete_once(
        [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_payload},
        ],
        temperature=0.35,
        max_tokens=1900,
        top_p=0.9,
        enable_thinking=False,
    )
    parsed = _extract_json_object(raw) or {}

    title = str(parsed.get("title") or existing_title or "Импортированная история").strip()[:100]
    world_setting = str(parsed.get("world_setting") or "").strip()[:5500]
    protagonist_profile = str(parsed.get("protagonist_profile") or "").strip()[:2800]
    current_scene = str(parsed.get("current_scene") or "").strip()[:1800]
    story_summary = str(parsed.get("story_summary") or "").strip()[:5500]

    raw_chars = parsed.get("characters")
    characters: list[dict[str, Any]] = []
    if isinstance(raw_chars, list):
        for item in raw_chars[:10]:
            if not isinstance(item, dict):
                continue
            name = str(item.get("name") or "").strip()[:60]
            if not name:
                continue
            role_val = str(item.get("role") or "").strip()[:120]
            mood_val = str(item.get("mood") or "").strip()[:60]
            notes_val = str(item.get("notes") or "").strip()[:350]
            tag_val = normalize_character_tag(item.get("tag"), role_val, notes_val)
            tag_val = _enforce_orientation_tag(
                tag_val, name, role_val, mood_val, notes_val, orientation=orient
            )
            if tag_val == "protagonist":
                rel = 0
                rel_label = ""
            else:
                rel = _reconcile_relationship_score(
                    item.get("relationship"),
                    tag_val,
                    role_val,
                    mood_val,
                    notes_val,
                    is_initial=True,
                )
                rel_label = relationship_label_for(rel)
            raw_traits = item.get("traits") or []
            if isinstance(raw_traits, str):
                traits = [t.strip() for t in raw_traits.split(",") if t.strip()][:6]
            elif isinstance(raw_traits, list):
                traits = [str(t).strip() for t in raw_traits if str(t).strip()][:6]
            else:
                traits = []
            characters.append(
                {
                    "name": name,
                    "tag": tag_val,
                    "role": role_val,
                    "mood": mood_val,
                    "relationship": rel,
                    "relationship_label": rel_label,
                    "traits": traits,
                    "notes": notes_val,
                }
            )

    # Гарантируем, что карточка [ГГ] есть и стоит первой
    protag_idx = next((i for i, c in enumerate(characters) if c.get("tag") == "protagonist"), None)
    if protag_idx is None:
        characters.insert(
            0,
            {
                "name": "Главная героиня",
                "tag": "protagonist",
                "role": "Главная героиня (вы)",
                "mood": "",
                "relationship": 0,
                "relationship_label": "",
                "traits": [],
                "notes": protagonist_profile[:320] if protagonist_profile else "Вы играете за этого персонажа.",
            },
        )
    elif protag_idx > 0:
        characters.insert(0, characters.pop(protag_idx))

    return {
        "title": title,
        "world_setting": world_setting,
        "protagonist_profile": protagonist_profile,
        "current_scene": current_scene,
        "story_summary": story_summary,
        "characters": characters[:10],
    }



async def generate_graph_entity(
    llm: BaseLLMEngine,
    *,
    chat: dict[str, Any],
    entity_type: str,
    user_prompt: str,
    characters: list[dict[str, Any]],
    locations: list[dict[str, Any]],
    character_edges: list[dict[str, Any]] | None = None,
    location_edges: list[dict[str, Any]] | None = None,
    clock: dict[str, Any] | None = None,
    recent_messages: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Генерирует по промпту персонажа или локацию, органично вписанных в текущий сюжет."""
    etype = "location" if entity_type == "location" else "character"
    idea = (user_prompt or "").strip()

    clock_line = ""
    if clock:
        clock_line = (
            f"Текущее время мира: День {clock.get('day_number', 1)}, "
            f"{clock.get('time_of_day', '')} ({clock.get('clock_time', '')}), "
            f"погода: {clock.get('weather', 'ясно')}, сезон: {clock.get('season', '')}."
        )

    existing_char_names = [str(c.get("name") or "").strip() for c in (characters or []) if str(c.get("name") or "").strip()]
    existing_loc_names = [str(l.get("name") or "").strip() for l in (locations or []) if str(l.get("name") or "").strip()]

    chars_lines = []
    for c in (characters or [])[:18]:
        status = "жив(а)" if c.get("is_alive", True) else "погиб(ла)"
        loc = f", локация: {c.get('location_name')}" if c.get("location_name") else ""
        role = f" — {c.get('role')}" if c.get("role") else ""
        tag = c.get("tag") or "other"
        chars_lines.append(f"- {c.get('name', '?')} [{tag}]{role} ({status}{loc})")

    loc_lines = [
        f"- {l.get('name', '?')}"
        + (f" — {l.get('atmosphere')}" if l.get("atmosphere") else "")
        + (f": {str(l.get('description') or '')[:120]}" if l.get("description") else "")
        for l in (locations or [])[:16]
    ]

    recent_text = ""
    if recent_messages:
        snippet = []
        for m in recent_messages[-4:]:
            who = "ГГ" if m.get("role") == "user" else "Мир"
            txt = (m.get("content") or "").strip()
            if len(txt) > 320:
                txt = txt[:320] + "…"
            snippet.append(f"{who}: {txt}")
        recent_text = "\n".join(snippet)

    world_parts = []
    if chat.get("story_world"):
        world_parts.append(f"Мир и сеттинг: {chat['story_world'][:700]}")
    if chat.get("story_summary"):
        world_parts.append(f"Хроника событий: {chat['story_summary'][:550]}")
    if clock_line:
        world_parts.append(clock_line)
    if chars_lines:
        world_parts.append("Существующие персонажи:\n" + "\n".join(chars_lines))
    if loc_lines:
        world_parts.append("Существующие локации:\n" + "\n".join(loc_lines))
    if recent_text:
        world_parts.append("Недавние события сцены:\n" + recent_text)

    if etype == "character":
        system_prompt = (
            "Ты — мастер мира и сценарист интерактивной романтической и драматической истории. "
            "Пользователь играет за главную героиню [ГГ].\n"
            "Придумай ОДНОГО нового живого, яркого персонажа, который органично и правдоподобно впишется в текущий сюжет, "
            "сеттинг и расклад сил.\n"
            "ЖЁСТКИЕ ПРАВИЛА:\n"
            "1. Ответь СТРОГО одним валидным JSON-объектом без markdown-обёртки и лишнего текста.\n"
            "2. Имя персонажа НЕ должно совпадать ни с одним из существующих персонажей.\n"
            "3. Поле tag должно быть строго одним из: love_interest, spouse, enemy, family, friend, other (НИКОГДА не protagonist).\n"
            "4. Все текстовые поля строго на русском языке.\n"
            "5. В suggested_edges укажи 1–3 логичные связи с УЖЕ СУЩЕСТВУЮЩИМИ персонажами (используй их точные имена из списка).\n"
            "Формат JSON:\n"
            "{\n"
            '  "name": "Имя Фамилия",\n'
            '  "tag": "love_interest|spouse|enemy|family|friend|other",\n'
            '  "role": "Короткая роль в сюжете (3–7 слов)",\n'
            '  "mood": "текущее настроение",\n'
            '  "relationship": 50,\n'
            '  "traits": ["черта 1", "черта 2", "черта 3"],\n'
            '  "location_name": "Точное название существующей локации или пустая строка",\n'
            '  "appearance": "Внешность (1–2 предложения)",\n'
            '  "outfit": "Одежда и детали образа",\n'
            '  "hairstyle": "Причёска",\n'
            '  "physical_state": "Физическое состояние (например, бодр, напряжён)",\n'
            '  "notes": "Кто этот персонаж, его скрытая мотивация и как он органично входит в сюжет (2–3 предложения)",\n'
            '  "suggested_edges": [\n'
            '    {"target_name": "Точное имя существующего персонажа", "weight": 60, "relation_label": "Короткий тип связи", "notes": "Почему связаны"}\n'
            "  ]\n"
            "}"
        )
        req_line = (
            f"Пожелание пользователя к новому персонажу: {idea}"
            if idea
            else "Пользователь не задал конкретный промпт — придумай наиболее интригующего персонажа, который сейчас идеально усилит сюжет."
        )
    else:
        system_prompt = (
            "Ты — мастер мира и художник-декоратор интерактивной романтической и драматической истории.\n"
            "Придумай ОДНУ новую атмосферную локацию, которая органично впишется в текущий сеттинг, географию и сюжет.\n"
            "ЖЁСТКИЕ ПРАВИЛА:\n"
            "1. Ответь СТРОГО одним валидным JSON-объектом без markdown-обёртки и лишнего текста.\n"
            "2. Название локации НЕ должно совпадать ни с одной из существующих локаций.\n"
            "3. Все текстовые поля строго на русском языке.\n"
            "4. В suggested_edges укажи 1–3 логичных маршрута/перехода к УЖЕ СУЩЕСТВУЮЩИМ локациям (используй их точные названия из списка).\n"
            "Формат JSON:\n"
            "{\n"
            '  "name": "Название локации",\n'
            '  "atmosphere": "Атмосфера (2–5 слов, например: полумрак, аромат роз и тайны)",\n'
            '  "description": "Выразительное описание места, деталей обстановки и того, почему оно важно для сюжета (2–3 предложения)",\n'
            '  "suggested_edges": [\n'
            '    {"target_location": "Точное название существующей локации", "travel_note": "Как добраться (например, 10 минут пешком, потайной ход)"}\n'
            "  ]\n"
            "}"
        )
        req_line = (
            f"Пожелание пользователя к новой локации: {idea}"
            if idea
            else "Пользователь не задал конкретный промпт — придумай наиболее атмосферную новую локацию, которая органично расширит карту мира."
        )

    user_msg = (
        "Контекст истории:\n"
        + ("\n\n".join(world_parts) if world_parts else "Новая история без дополнительных деталей.")
        + "\n\n"
        + req_line
        + "\n\nВерни только JSON-объект."
    )

    raw = await llm.complete_once(
        [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_msg},
        ],
        temperature=0.82,
        max_tokens=900,
        top_p=0.92,
        enable_thinking=False,
    )
    parsed = _extract_json_object(raw) or {}

    if etype == "character":
        allowed_tags = {"love_interest", "spouse", "enemy", "family", "friend", "other"}
        raw_tag = str(parsed.get("tag") or "other").strip().lower()
        tag = raw_tag if raw_tag in allowed_tags else "other"

        name = str(parsed.get("name") or "").strip() or "Незнакомец"
        existing_low = {n.lower() for n in existing_char_names}
        if name.lower() in existing_low:
            name = f"{name} (новый)"

        try:
            rel_score = int(round(float(parsed.get("relationship", 50))))
        except (TypeError, ValueError):
            rel_score = 50
        rel_score = max(0, min(100, rel_score))

        raw_traits = parsed.get("traits")
        if isinstance(raw_traits, list):
            traits = [str(t).strip()[:40] for t in raw_traits if str(t).strip()][:6]
        elif isinstance(raw_traits, str):
            traits = [t.strip()[:40] for t in raw_traits.split(",") if t.strip()][:6]
        else:
            traits = []

        loc_map = {n.lower(): n for n in existing_loc_names}
        raw_loc = str(parsed.get("location_name") or "").strip()
        loc_name = loc_map.get(raw_loc.lower(), raw_loc) if raw_loc else ""

        entity = {
            "name": name[:80],
            "tag": tag,
            "role": str(parsed.get("role") or "").strip()[:120],
            "mood": str(parsed.get("mood") or "спокойное").strip()[:80],
            "relationship": rel_score,
            "traits": traits,
            "location_name": loc_name[:120],
            "appearance": str(parsed.get("appearance") or "").strip()[:400],
            "outfit": str(parsed.get("outfit") or "").strip()[:300],
            "hairstyle": str(parsed.get("hairstyle") or "").strip()[:200],
            "physical_state": str(parsed.get("physical_state") or "").strip()[:200],
            "notes": str(parsed.get("notes") or "").strip()[:600],
            "is_alive": True,
        }

        char_map = {n.lower(): n for n in existing_char_names}
        suggested_edges = []
        seen_targets: set[str] = set()
        for e in (parsed.get("suggested_edges") or [])[:5]:
            if not isinstance(e, dict):
                continue
            t_raw = str(e.get("target_name") or "").strip()
            t_canon = char_map.get(t_raw.lower())
            if not t_canon or t_canon.lower() in seen_targets:
                continue
            seen_targets.add(t_canon.lower())
            try:
                w = int(round(float(e.get("weight", rel_score))))
            except (TypeError, ValueError):
                w = rel_score
            w = max(0, min(100, w))
            suggested_edges.append({
                "target_name": t_canon,
                "weight": w,
                "relation_label": str(e.get("relation_label") or "").strip()[:80] or relationship_label_for(w),
                "notes": str(e.get("notes") or "").strip()[:240],
            })

        return {
            "entity_type": "character",
            "entity": entity,
            "suggested_edges": suggested_edges,
        }
    else:
        name = str(parsed.get("name") or "").strip() or "Новая локация"
        existing_low = {n.lower() for n in existing_loc_names}
        if name.lower() in existing_low:
            name = f"{name} (новая)"

        entity = {
            "name": name[:120],
            "atmosphere": str(parsed.get("atmosphere") or "").strip()[:160],
            "description": str(parsed.get("description") or "").strip()[:600],
        }

        loc_map = {n.lower(): n for n in existing_loc_names}
        suggested_edges = []
        seen_targets = set()
        for e in (parsed.get("suggested_edges") or [])[:5]:
            if not isinstance(e, dict):
                continue
            t_raw = str(e.get("target_location") or "").strip()
            t_canon = loc_map.get(t_raw.lower())
            if not t_canon or t_canon.lower() in seen_targets:
                continue
            seen_targets.add(t_canon.lower())
            suggested_edges.append({
                "target_location": t_canon,
                "travel_note": str(e.get("travel_note") or "").strip()[:120],
            })

        return {
            "entity_type": "location",
            "entity": entity,
            "suggested_edges": suggested_edges,
        }


async def generate_structure_type_with_ai(
    llm: BaseLLMEngine,
    *,
    type_name: str,
    user_prompt: str = "",
    world_setting: str = "",
) -> dict[str, Any]:
    """Генерирует формальный переиспользуемый тип структуры (постоянные характеристики, зоны и проходы)."""
    sys_prompt = (
        "Ты — архитектор пространственных структур для интерактивной истории.\n"
        "Создай формальное, переиспользуемое описание нового ТИПА структуры (например: «Подземный бункер», «Яхта», «Заброшенная оранжерея», «Больница», «Пещера»).\n"
        "Верни СТРОГО валидный JSON без пояснений и markdown:\n"
        "{\n"
        '  "type_key": "latin_snake_case_slug",\n'
        '  "name": "Человекочитаемое название типа на русском",\n'
        '  "category": "building | outdoor | venue | transport | custom",\n'
        '  "description": "Краткое описание типа структуры (1-2 предложения)",\n'
        '  "fixed_traits": {\n'
        '    "Этажей / уровней": "...",\n'
        '    "Входы и выходы": "...",\n'
        '    "Акустика": "...",\n'
        '    "Особенности планировки": "..."\n'
        "  },\n"
        '  "default_zones": [\n'
        '    {"name": "Название зоны/комнаты", "floor": "1 этаж / Уровень земли / Улица", "features": "окна, двери, укрытия", "description": "кратко"}\n'
        "  ],\n"
        '  "default_edges": [\n'
        '    {"from_zone": "Зона А", "to_zone": "Зона Б", "connection_type": "дверь | лестница | окно | тропа | выход | тайный ход", "is_locked": false, "is_one_way": false, "note": ""}\n'
        "  ]\n"
        "}\n"
        "Создай 4–7 логичных зон и связный граф проходов между ними (включая хотя бы один выход наружу или окно, если это здание/помещение)."
    )
    user_msg = (
        f"Название нового типа структуры: {type_name.strip()}\n"
        f"Пожелания пользователя: {(user_prompt or '').strip() or 'стандартная реалистичная планировка'}\n"
        f"Контекст мира (если важен): {(world_setting or '').strip()[:500] or 'не указан'}"
    )
    raw = await llm.complete_once(
        [
            {"role": "system", "content": sys_prompt},
            {"role": "user", "content": user_msg},
        ],
        temperature=0.5,
        max_tokens=1400,
        top_p=0.9,
        enable_thinking=False,
    )
    parsed = _extract_json_object(raw) or {}
    clean_name = str(parsed.get("name") or type_name).strip()[:100] or type_name.strip()[:100]
    raw_key = str(parsed.get("type_key") or "").strip().lower()
    clean_key = re.sub(r"[^a-z0-9_]+", "_", raw_key).strip("_")[:56]
    if not clean_key:
        clean_key = f"custom_{abs(hash(clean_name)) % 1000000}"

    fixed_traits = parsed.get("fixed_traits")
    if not isinstance(fixed_traits, dict) or not fixed_traits:
        fixed_traits = {
            "Планировка": (user_prompt or clean_name).strip()[:160],
            "Акустика": "Обычная речь слышна только в пределах одной зоны",
        }
    else:
        fixed_traits = {str(k)[:60]: str(v)[:220] for k, v in list(fixed_traits.items())[:10]}

    zones: list[dict[str, Any]] = []
    for idx, z in enumerate((parsed.get("default_zones") or [])[:10]):
        if not isinstance(z, dict):
            continue
        zn = str(z.get("name") or "").strip()[:100]
        if not zn:
            continue
        zones.append({
            "name": zn,
            "floor": str(z.get("floor") or "1 уровень").strip()[:50],
            "features": str(z.get("features") or "").strip()[:220],
            "description": str(z.get("description") or "").strip()[:260],
            "pos_x": 180 + (idx % 3) * 210,
            "pos_y": 110 + (idx // 3) * 155,
        })
    if not zones:
        zones = [
            {"name": "Входная зона", "floor": "1 уровень", "features": "Главный вход", "description": "Точка входа", "pos_x": 180, "pos_y": 180},
            {"name": "Центральная зона", "floor": "1 уровень", "features": "Основное пространство", "description": "Главная часть структуры", "pos_x": 400, "pos_y": 180},
            {"name": "Дальняя зона", "floor": "1 уровень", "features": "Укромный участок", "description": "Внутренняя часть", "pos_x": 620, "pos_y": 180},
        ]

    zone_names = {z["name"].casefold(): z["name"] for z in zones}
    edges: list[dict[str, Any]] = []
    for e in (parsed.get("default_edges") or [])[:18]:
        if not isinstance(e, dict):
            continue
        fz = zone_names.get(str(e.get("from_zone") or e.get("from") or "").strip().casefold())
        tz = zone_names.get(str(e.get("to_zone") or e.get("to") or "").strip().casefold())
        if fz and tz and fz != tz:
            edges.append({
                "from_zone": fz,
                "to_zone": tz,
                "connection_type": str(e.get("connection_type") or "проход").strip()[:50],
                "is_locked": bool(e.get("is_locked", False)),
                "is_one_way": bool(e.get("is_one_way", False)),
                "note": str(e.get("note") or "").strip()[:160],
            })
    if not edges and len(zones) >= 2:
        for i in range(len(zones) - 1):
            edges.append({
                "from_zone": zones[i]["name"],
                "to_zone": zones[i + 1]["name"],
                "connection_type": "проход",
                "is_locked": False,
                "is_one_way": False,
                "note": "",
            })

    return {
        "type_key": clean_key,
        "name": clean_name,
        "category": str(parsed.get("category") or "custom").strip()[:40],
        "description": str(parsed.get("description") or user_prompt or clean_name).strip()[:400],
        "fixed_traits": fixed_traits,
        "default_zones": zones,
        "default_edges": edges,
    }
