from __future__ import annotations

import re
from typing import Any


def relationship_label_for(score: int) -> str:
    if score <= 15:
        return "Враждебность"
    if score <= 34:
        return "Настороженность"
    if score <= 54:
        return "Нейтрально"
    if score <= 72:
        return "Симпатия"
    if score <= 87:
        return "Привязанность"
    return "Глубокая влюблённость"


RELATIONSHIP_SCALE_GUIDE = (
    "Шкала relationship (целое число 0..100, ОБЯЗАТЕЛЬНО разная для разных персонажей и строго соответствующая их тегу, настроению и заметкам — "
    "ЗАПРЕЩЕНО ставить всем одно и то же шаблонное число вроде 45 или 50!):\n"
    "  * 0–15: лютая вражда, ненависть, предательство, открытая угроза;\n"
    "  * 16–34: холодность, раздражение, пренебрежение, обида, неприязнь, фиктивный/принудительный союз без чувств, соперничество;\n"
    "  * 35–54: нейтрально, сдержанно, настороженность, формальные отношения, едва знакомы;\n"
    "  * 55–72: симпатия, дружба, тёплый интерес, флирт, искра, доверие;\n"
    "  * 73–87: сильная привязанность, влюблённость, верность, глубокое тепло;\n"
    "  * 88–100: страстная любовь, абсолютная преданность, неразрывная связь."
)

_STRONG_HOSTILE_CUES = (
    "ненавид", "вражд", "презир", "презрен", "уничтож", "месть", "мстит",
    "угроз", "лютая", "предател", "отвращ", "враг", "убить", "ненавист",
    "подстав", "интриг против", "хочет избавиться",
)
_COLD_TENSE_CUES = (
    "холодн", "раздраж", "пренебреж", "равнодуш", "любит другую", "фаворитк",
    "фиктивн", "принужд", "политическ", "не по любви", "соперниц", "соперник",
    "надмен", "жесток", "высокомер", "обижен", "недовер", "насторож", "злится",
    "властн", "контролирующ", "манипулят", "деспот", "суров",
)
_WARM_FRIENDLY_CUES = (
    "симпат", "дружб", "подруг", "лучший друг", "близкий друг", "дружелюб", "дружеск",
    "союзн", "тепл", "тёпл", "доверя", "забот", "интерес", "флирт", "влечен", "влечёт",
    "притяжен", "искра", "поддерж", "добр", "помога",
)
_DEEP_LOVE_CUES = (
    "влюблен", "влюблён", "обожа", "предан", "без ума", "страстно любит",
    "тайно любит", "глубоко любит", "любит её", "любит тебя", "любящ",
    "верн", "нежно любит", "одержим любовью",
)


def _infer_relationship_score(tag: str, role: str = "", mood: str = "", notes: str = "") -> int:
    """Подбирает логичный стартовый уровень отношений по тегу и описанию, если число не задано или шаблонно."""
    if tag == "protagonist":
        return 100
    blob = f"{role} {mood} {notes}".lower()
    has_hostile = any(k in blob for k in _STRONG_HOSTILE_CUES)
    has_cold = any(k in blob for k in _COLD_TENSE_CUES)
    has_love = any(k in blob for k in _DEEP_LOVE_CUES)
    has_warm = any(k in blob for k in _WARM_FRIENDLY_CUES)

    if tag == "enemy":
        return 12 if has_hostile else 22
    if has_hostile and not has_love:
        return 14
    if has_love and not has_hostile:
        return 82
    if tag == "friend":
        if has_cold:
            return 46
        return 70
    if tag == "family":
        if has_cold:
            return 28
        return 64
    if tag == "spouse":
        if has_cold and not has_warm:
            return 26
        if has_warm:
            return 66
        return 42
    if tag == "love_interest":
        if has_cold and not has_warm:
            return 30
        if has_warm:
            return 64
        return 52
    if has_cold and not has_warm:
        return 30
    if has_warm:
        return 62
    return 48


def _reconcile_relationship_score(
    raw_value: Any,
    tag: str,
    role: str = "",
    mood: str = "",
    notes: str = "",
    *,
    is_initial: bool = True,
) -> int:
    """Проверяет число отношений и исправляет явные логические противоречия (например, враг с 45/100)."""
    if tag == "protagonist":
        return 100

    parsed_rel: int | None = None
    if raw_value is not None and str(raw_value).strip() != "":
        try:
            parsed_rel = max(0, min(100, int(round(float(raw_value)))))
        except (TypeError, ValueError):
            parsed_rel = None

    if parsed_rel is None:
        return _infer_relationship_score(tag, role, mood, notes)

    if not is_initial:
        return parsed_rel

    blob = f"{role} {mood} {notes}".lower()
    has_hostile = any(k in blob for k in _STRONG_HOSTILE_CUES)
    has_cold = any(k in blob for k in _COLD_TENSE_CUES)
    has_love = any(k in blob for k in _DEEP_LOVE_CUES)
    has_warm = any(k in blob for k in _WARM_FRIENDLY_CUES)

    # Исправляем очевидные противоречия, когда локальная модель по привычке лепит 45/50
    if tag == "enemy" and parsed_rel > 32:
        return 14 if has_hostile else 24
    if has_hostile and not has_love and not has_warm and parsed_rel > 28:
        return 16
    if has_cold and not has_warm and not has_love and parsed_rel >= 40:
        return 26 if tag in {"spouse", "enemy"} else 30
    if has_love and not has_hostile and not has_cold and parsed_rel < 68:
        return 80
    if tag == "friend" and not has_hostile and not has_cold and parsed_rel < 56:
        return 68
    return parsed_rel


CHARACTER_TAGS: dict[str, str] = {
    "protagonist": "ГГ",
    "love_interest": "Любовный интерес",
    "spouse": "Муж / Жених",
    "enemy": "Враг / Соперник",
    "family": "Семья",
    "friend": "Друг / Союзник",
    "other": "Персонаж",
}

ORIENTATION_LABELS: dict[str, str] = {
    "men": "Только мужчины",
    "women": "Только женщины",
    "all": "Все вместе (и мужчины, и женщины)",
}

_FEMALE_GENDER_RE = re.compile(
    r"(?:^|[\s,.;:()—–\-«])("
    r"баронесс\w*|графин\w*|герцогин\w*|княгин\w*|королев\w*|принцесс\w*|императриц\w*|"
    r"фаворитк\w*|соперниц\w*|подруг\w*|сестр\w*|мать|матери|мачех\w*|свекров\w*|тёт\w*|тет\w*|дочь|дочер\w*|"
    r"служанк\w*|фрейлин\w*|горничн\w*|девушк\w*|женщин\w*|дам[аыуео]\w*|любовниц\w*|невест\w*|жен[аыуе]\b|"
    r"леди|мадам|мадемуазель|госпож\w*|ведьм\w*|колдунь\w*|актрис\w*|певиц\w*|модел\w*|"
    r"ассистентк\w*|секретарш\w*|наставниц\w*|хозяйк\w*|бывш(?:ая|ей|ую)|"
    r"она|её|ее|ней|неё|сама|своей|властн(?:ая|ой)|хитр(?:ая|ой)|красив(?:ая|ой)|опасн(?:ая|ой)|холодн(?:ая|ой)"
    r")(?=$|[\s,.;:()—–\-»])",
    re.IGNORECASE,
)

_MALE_GENDER_RE = re.compile(
    r"(?:^|[\s,.;:()—–\-«])("
    r"корол[ьяюе]\w*|принц\w*|герцог\w*|граф(?:а|у|ом|е)?\b|барон(?:а|у|ом|е)?\b|княз[ьяюе]\w*|император\w*|"
    r"мужчин\w*|парен\w*|парн\w*|юнош\w*|муж(?:а|у|ем|е)?\b|супруг(?:а|у|ом|е)?\b|жених\w*|"
    r"брат\w*|отец|отц\w*|дяд\w*|сын\w*|лорд\w*|сэр\w*|миллиардер\w*|босс\w*|мафиоз\w*|"
    r"капитан\w*|рыцар\w*|телохранител\w*|охранник\w*|дворецк\w*|советник\w*|альф\w*|"
    r"собственник\w*|аристократ\w*|искусител\w*|бывш(?:ий|его|ему)|"
    r"он|его|ему|ним|нём|нем|сам|своего|властн(?:ый|ого)|холодн(?:ый|ого)|опасн(?:ый|ого)"
    r")(?=$|[\s,.;:()—–\-»])",
    re.IGNORECASE,
)


def normalize_orientation(raw: Any) -> str:
    val = str(raw or "").strip().lower()
    if val in {"men", "male", "мужчины", "мужчина"}:
        return "men"
    if val in {"women", "female", "женщины", "женщина"}:
        return "women"
    if val in {"all", "both", "any", "все", "все вместе"}:
        return "all"
    return "men"


def orientation_prompt_rule(orientation: str) -> str:
    o = normalize_orientation(orientation)
    if o == "men":
        return (
            "ОРИЕНТАЦИЯ ГЛАВНОЙ ГЕРОИНИ: ТОЛЬКО МУЖЧИНЫ. "
            "ВСЕ любовные интересы, потенциальные любовные интересы и мужья/женихи (теги 'love_interest' и 'spouse') ДОЛЖНЫ быть ИСКЛЮЧИТЕЛЬНО МУЖЧИНАМИ. "
            "Женские персонажи (фаворитки, соперницы, подруги, родственницы, служанки, враги) НИКОГДА не должны получать тег 'love_interest' или 'spouse' — ставь им 'enemy', 'friend', 'family' или 'other', и не развивай романтическую линию ГГ с женщинами."
        )
    if o == "women":
        return (
            "ОРИЕНТАЦИЯ ГЛАВНОЙ ГЕРОИНИ: ТОЛЬКО ЖЕНЩИНЫ. "
            "ВСЕ любовные интересы, потенциальные любовные интересы и партнёрши (теги 'love_interest' и 'spouse') ДОЛЖНЫ быть ИСКЛЮЧИТЕЛЬНО ЖЕНЩИНАМИ. "
            "Мужские персонажи (враги, друзья, родственники, коллеги) НИКОГДА не должны получать тег 'love_interest' или 'spouse' — ставь им 'enemy', 'friend', 'family' или 'other', и не развивай романтическую линию ГГ с мужчинами."
        )
    return (
        "ОРИЕНТАЦИЯ ГЛАВНОЙ ГЕРОИНИ: ВСЕ ВМЕСТЕ (и мужчины, и женщины). "
        "Любовными интересами и партнёрами главной героини (теги 'love_interest' и 'spouse') могут быть как мужчины, так и женщины."
    )


def _detect_character_gender(name: str, role: str = "", mood: str = "", notes: str = "") -> str:
    """Возвращает 'female', 'male' или 'unknown' по тексту карточки персонажа."""
    text = f"{role} {mood} {notes}"
    f_hits = len(_FEMALE_GENDER_RE.findall(text))
    m_hits = len(_MALE_GENDER_RE.findall(text))
    # Проверяем также типичные титулы прямо в имени (например, «Баронесса Анна», «Король Леонард»)
    f_hits += 2 * len(_FEMALE_GENDER_RE.findall(name or ""))
    m_hits += 2 * len(_MALE_GENDER_RE.findall(name or ""))
    if f_hits > m_hits and f_hits > 0:
        return "female"
    if m_hits > f_hits and m_hits > 0:
        return "male"
    # Резервная проверка по первому слову имени (окончание на -а/-я, исключая редкие мужские имена)
    first_word = (name or "").strip().split()[0].lower() if (name or "").strip() else ""
    male_a_exceptions = {"никита", "илья", "лука", "фома", "кузьма", "савва", "данила", "гаврила", "миша", "саша", "женя", "ваня", "петя", "дима", "коля", "лёша", "леша", "серёжа", "сережа", "слава", "жора", "гоша"}
    if len(first_word) >= 3 and first_word.endswith(("а", "я")) and first_word not in male_a_exceptions:
        return "female"
    return "unknown"


def _enforce_orientation_tag(
    tag: str,
    name: str,
    role: str = "",
    mood: str = "",
    notes: str = "",
    orientation: str = "men",
) -> str:
    """Гарантирует, что персонаж несовместимого с ориентацией пола никогда не получит тег love_interest/spouse."""
    o = normalize_orientation(orientation)
    if o == "all" or tag not in {"love_interest", "spouse"}:
        return tag
    gender = _detect_character_gender(name, role, mood, notes)
    incompatible = (o == "men" and gender == "female") or (o == "women" and gender == "male")
    if not incompatible:
        return tag
    blob = f"{role} {mood} {notes}".lower()
    if any(k in blob for k in ("враг", "соперн", "антагон", "фаворитк", "любовниц", "интриг", "ненавид", "предател", "угроз")):
        return "enemy"
    if any(k in blob for k in ("сестр", "брат", "мать", "отец", "мачех", "свекров", "родств", "семь", "тёт", "тет", "дяд")):
        return "family"
    if any(k in blob for k in ("подруг", "друг", "союзн", "помощн", "наставн", "доверенн", "фрейлин")):
        return "friend"
    return "other"


def normalize_character_tag(raw_tag: Any = "", role: str = "", notes: str = "") -> str:
    t = str(raw_tag or "").strip().lower()
    if t in CHARACTER_TAGS:
        return t
    if any(k in t for k in ("гг", "главная героиня", "главный герой", "игрок", "protagonist", "mc", "heroine")):
        return "protagonist"
    if any(k in t for k in ("муж", "жених", "супруг", "spouse", "husband", "fiance")):
        return "spouse"
    if any(k in t for k in ("любов", "возлюблен", "фаворит", "романт", "love", "romantic")):
        return "love_interest"
    if any(k in t for k in ("враг", "соперн", "антагон", "недоброжел", "enemy", "rival", "villain")):
        return "enemy"
    if any(k in t for k in ("семь", "родств", "отец", "мать", "брат", "сестра", "дядя", "тётя", "тетя", "family")):
        return "family"
    if any(k in t for k in ("друг", "подруг", "союзн", "наставн", "помощн", "friend", "ally")):
        return "friend"

    # Эвристика по роли, если модель прислала пустой или нестандартный тег
    r = f"{role} {notes}".lower()
    if any(k in r for k in ("главная героиня", "роль игрока", "(гг)")):
        return "protagonist"
    if any(k in r for k in ("муж ", "супруг", "жених", "фиктивный муж", "бывший муж")):
        return "spouse"
    if any(k in r for k in ("любовн", "возлюблен", "главный герой мужчин", "поклонник", "фаворит")):
        return "love_interest"
    if any(k in r for k in ("враг", "соперниц", "соперник", "антагонист", "предатель")):
        return "enemy"
    if any(k in r for k in ("отец", "мать", "брат", "сестра", "мачех", "свекров", "родствен")):
        return "family"
    if any(k in r for k in ("подруга", "лучший друг", "союзник", "доверенн")):
        return "friend"
    return "other"


def _sort_protagonist_first(chars: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return sorted(chars, key=lambda c: 0 if c.get("tag") == "protagonist" else 1)


_GENERIC_CHAR_NAME_WORDS = {
    "гг", "героиня", "главная героиня", "главный герой", "герой", "игрок", "персонаж",
    "босс", "мафиозный босс", "глава мафии", "дон", "босс мафии", "криминальный босс",
    "отец", "папа", "мать", "мама", "родитель", "брат", "сестра", "дядя", "тётя", "тетя",
    "муж", "жена", "жених", "невеста", "супруг", "супруга", "любовник", "любовница",
    "друг", "подруга", "лучший друг", "лучшая подруга", "союзник", "враг", "соперник", "соперница",
    "незнакомец", "незнакомка", "мужчина", "женщина", "девушка", "парень", "юноша",
    "король", "королева", "принц", "принцесса", "герцог", "герцогиня", "князь", "княгиня",
    "граф", "графиня", "лорд", "леди", "император", "императрица",
    "директор", "начальник", "руководитель", "миллиардер", "бизнесмен", "охранник",
    "телохранитель", "водитель", "слуга", "служанка", "горничная", "врач", "доктор",
    "учитель", "преподаватель", "ректор", "декан", "инспектор", "детектив", "адвокат",
}

_FALLBACK_FEMALE_NAMES = [
    "Алина", "Валерия", "София", "Виктория", "Кира", "Елена", "Диана", "Амелия",
    "Марина", "Полина", "Вероника", "Камилла", "Таисия", "Оливия", "Элина",
]
_FALLBACK_MALE_NAMES = [
    "Виктор", "Даниэль", "Максим", "Артур", "Роман", "Александр", "Кирилл", "Демьян",
    "Марк", "Андрей", "Леон", "Матвей", "Глеб", "Станислав", "Эдвард",
]


def _is_generic_character_name(name: str) -> bool:
    clean = re.sub(r"[^a-zA-Zа-яА-ЯёЁ\s-]", "", (name or "")).strip().casefold()
    if not clean or len(clean) < 2:
        return True
    if clean in _GENERIC_CHAR_NAME_WORDS:
        return True
    # Phrases like "отец Алены", "мафиозный босс", "новый босс", "главная героиня", "подруга ГГ"
    tokens = clean.split()
    # Allow canonical titled names like «Отец Андерсон», «Брат Лоренцо», «Сестра Фрида»
    # when the second word is a real personal name (not a generic role/placeholder).
    titled_prefixes = {"отец", "мать", "брат", "сестра"}
    if len(tokens) >= 2 and tokens[0] in titled_prefixes:
        second = tokens[1]
        if second not in _GENERIC_CHAR_NAME_WORDS and second not in {"гг", "героини", "героя", "девушки", "игрока", "мафии", "семейства", "клана"}:
            return False
    generic_heads = {
        "босс", "героиня", "главная", "главный", "герой", "отец", "мать", "муж", "жена",
        "жених", "невеста", "брат", "сестра", "друг", "подруга", "враг", "соперник", "соперница",
        "незнакомец", "незнакомка", "охранник", "телохранитель", "директор", "начальник",
        "мафиозный", "таинственный", "загадочный", "неизвестный", "неизвестная", "слуга", "горничная",
    }
    if tokens and tokens[0] in generic_heads:
        return True
    if len(tokens) == 2 and tokens[1] in {"босс", "героиня", "герой", "гг", "незнакомец", "незнакомка", "охранник"}:
        return True
    return False


def _pick_proper_character_name(
    raw_name: str,
    tag: str,
    role: str,
    notes: str,
    used_names: set[str],
    orientation: str = "men",
) -> tuple[str, str]:
    """Гарантирует настоящее личное имя вместо роли («Босс», «Героиня», «Отец» и т.д.).
    Возвращает (proper_name, updated_role)."""
    clean_name = (raw_name or "").strip()[:60]
    clean_role = (role or "").strip()[:120]
    if clean_name and not _is_generic_character_name(clean_name):
        used_names.add(clean_name.casefold())
        return clean_name, clean_role

    # Preserve generic label inside role if role was empty
    if clean_name and not clean_role:
        clean_role = clean_name

    # Decide gender pool for fallback name
    hint = f"{clean_name} {clean_role} {notes}".casefold()
    female_markers = ("героиня", "девушка", "женщина", "мать", "мама", "сестра", "подруга", "жена", "невеста", "соперница", "королева", "принцесса", "герцогиня", "княгиня", "леди", "служанка", "горничная", "незнакомка")
    male_markers = ("босс", "отец", "папа", "муж", "жених", "брат", "друг", "соперник", "король", "принц", "герцог", "князь", "граф", "лорд", "император", "охранник", "телохранитель", "незнакомец", "мужчина", "парень", "директор", "начальник", "миллиардер")

    if tag == "protagonist":
        is_female = True
    elif any(w in hint for w in female_markers) and not any(w in hint for w in male_markers):
        is_female = True
    elif any(w in hint for w in male_markers):
        is_female = False
    elif tag in {"love_interest", "spouse"} and orientation == "women":
        is_female = True
    else:
        is_female = False

    pool = _FALLBACK_FEMALE_NAMES if is_female else _FALLBACK_MALE_NAMES
    for candidate in pool:
        if candidate.casefold() not in used_names:
            used_names.add(candidate.casefold())
            return candidate, clean_role
    fallback = f"{pool[0]} {len(used_names) + 1}"
    used_names.add(fallback.casefold())
    return fallback, clean_role


def _extract_protagonist_name(profile: str) -> str:
    m = re.search(
        r"(?:зовут|имя[^A-Za-zА-Яа-яЁё0-9]{1,6})([А-ЯЁ][а-яё]+)",
        profile or "",
    )
    if m and not _is_generic_character_name(m.group(1).strip()):
        return m.group(1).strip()
    m2 = re.match(r"^([А-ЯЁ][а-яё]{2,20})(?:[,\s—–-])", (profile or "").strip())
    if m2 and m2.group(1).lower() not in {"она", "девушка", "главная", "героиня", "молодая", "красивая"} and not _is_generic_character_name(m2.group(1).strip()):
        return m2.group(1).strip()
    return _FALLBACK_FEMALE_NAMES[0]



def _format_char_attributes(ch: dict[str, Any]) -> str:
    parts: list[str] = []
    if ch.get("location_name"):
        parts.append(f"локация: {ch['location_name']}")
    if ch.get("appearance"):
        parts.append(f"внешность: {ch['appearance']}")
    if ch.get("outfit"):
        parts.append(f"одежда: {ch['outfit']}")
    if ch.get("hairstyle"):
        parts.append(f"причёска: {ch['hairstyle']}")
    if ch.get("physical_state"):
        parts.append(f"состояние: {ch['physical_state']}")
    return "; ".join(parts)



_EXACT_PLACE_ROLES = {
    "локация", "место", "здание", "структура", "помещение", "комната",
    "территория", "район", "город", "улица", "заведение", "локация мира",
    "location", "place", "building", "room", "structure",
}

_PLACE_PREFIX_RE = re.compile(
    r"^(?:университет|академия|институт|колледж|школа|особняк|поместье|замок|дворец|"
    r"башня|крепость|храм|собор|церковь|монастырь|квартал|район|улица|площадь|парк|"
    r"сад|лес|роща|озеро|река|порт|вокзал|аэропорт|отель|гостиница|таверна|трактир|"
    r"кафе|ресторан|бар|клуб|казино|театр|музей|библиотека|больница|клиника|лаборатория|"
    r"кабинет|спальня|гостиная|кухня|столовая|коридор|холл|подвал|чердак|крыша|двор|"
    r"балкон|терраса|квартира|пентхаус|дом|дача|вилла|усадьба|офис|штаб|бункер|тюрьма|"
    r"камера|рынок|магазин|бутик|салон|зал|галерея|станция|переулок|проспект|мост)\b",
    re.IGNORECASE,
)


def _is_location_like_entity(name: str, role: str, known_places_cf: set[str]) -> bool:
    """Отсеивает локации, здания и комнаты, ошибочно попавшие от LLM в список characters."""
    n = (name or "").strip()
    if not n:
        return True
    n_cf = n.casefold()
    if n_cf in known_places_cf:
        return True
    r_cf = (role or "").strip().casefold()
    if r_cf in _EXACT_PLACE_ROLES:
        return True
    if _PLACE_PREFIX_RE.match(n):
        return True
    return False

