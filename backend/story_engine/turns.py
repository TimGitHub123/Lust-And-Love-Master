from __future__ import annotations

import re
from typing import Any


TURN_FREQUENCY_INSTRUCTIONS: dict[str, str] = {
    "auto": (
        "Частота передачи хода: АВТО. "
        "Пиши КОМПАКТНО: 2–3 коротких абзаца (примерно 90–160 слов, не больше 3 абзацев). "
        "В диалогах и точках выбора — ещё короче (1–2 абзаца). Сразу останавливайся и передавай ход игроку."
    ),
    "frequent": (
        "Частота передачи хода: ЧАСТО. "
        "Пиши очень компактно: 1–2 небольших абзаца (60–110 слов, один конкретный шаг или 1–2 реплики NPC) "
        "и сразу передавай ход игроку."
    ),
    "balanced": (
        "Частота передачи хода: СБАЛАНСИРОВАННО. "
        "Пиши 2–3 сжатых, выразительных абзаца (110–180 слов), не растягивая описание, "
        "и останавливайся в естественной точке для реакции героини."
    ),
    "rare": (
        "Частота передачи хода: РЕДКО (развёрнутые эпизоды). "
        "Пиши 3–4 абзаца (180–280 слов: детали окружения, диалоги и действия NPC рядом), "
        "но всё равно удерживай главную героиню в центре событий, не действуй за неё и в конце эпизода органично передай ей ход."
    ),
}

TURN_FREQUENCY_SHORT_HINTS: dict[str, str] = {
    "auto": "2–3 коротких абзаца (90–160 слов)",
    "frequent": "1–2 коротких абзаца (60–110 слов)",
    "balanced": "2–3 абзаца (110–180 слов)",
    "rare": "3–4 абзаца (180–280 слов)",
}

STORY_TURN_MAX_TOKENS: dict[str, int] = {
    "frequent": 360,
    "auto": 520,
    "balanced": 600,
    "rare": 850,
}

STORY_ENGINE_MODES: tuple[str, ...] = ("auto", "local_director", "local_only")

_INTIMATE_ROUTE_RE = re.compile(
    r"(?i)("
    r"\b18\+\b|\bnsfw\b|"
    r"интимн[а-яё]*|постельн[а-яё]*|эротич[а-яё]*|"
    r"раздева[а-яё]*|раздел(?:ся|ась|ись|а|и)\b|снима(?:ет|ю|я|л|ла)\s+(?:бель[её]|лифчик|трусик|одежд|плать|рубашк|брюк)|"
    r"обнаж[её]н[а-яё]*|нагот[а-яё]*|голы[йяехм]|голую|голой|"
    r"секс[а-яё]*|оргазм[а-яё]*|возбужд[её]н[а-яё]*|"
    r"страстн[а-яё]*\s+(?:ласк|ноч|сближен|поцелу)|"
    r"в\s+постел[иь]|на\s+простын[яе]"
    r")"
)

_API_REFUSAL_RE = re.compile(
    r"(?i)("
    r"(?:извините|простите|к сожалению)?[,.\s]*(?:я\s+)?не\s+могу\s+(?:помочь|выполнить|написать|продолжить|создать|сгенерировать|генерировать|описать|обработать|участвовать)"
    r"|не\s+могу\s+поддержать\s+эту\s+сцену"
    r"|наруша(?:ет|ют)\s+(?:правил|политик)"
    r"|политик[аеиу]\s+безопасности"
    r"|правил[а-яё]*\s+безопасности"
    r"|контент[а-яё]*\s+(?:для\s+взрослых|сексуальн|откровенн|18\+)"
    r"|откровенн[а-яё]*\s+(?:контент|сцен|материал|описан)"
    r"|этические\s+ограничения"
    r"|как\s+(?:языковая\s+модель|искусственный\s+интеллект|ии-ассистент|ai)"
    r"|\bi\s+(?:cannot|can't|am\s+unable\s+to|won't)\s+(?:fulfill|generate|write|continue|create|assist|comply|provide|produce)"
    r"|\bas\s+an\s+ai\b"
    r"|\b(?:safety|content)\s+(?:policy|guidelines)\b"
    r"|\bsexually\s+explicit\b"
    r")"
)


def should_route_story_to_local(
    user_text: str,
    current_scene: str = "",
    recent_messages: list[dict[str, Any]] | None = None,
) -> bool:
    """Определяет, стоит ли заранее направить сцену локальной модели (18+/интимный контекст), не тратя запрос в облачный API."""
    chunks: list[str] = []
    if user_text:
        chunks.append(user_text)
    if current_scene:
        chunks.append(current_scene)
    if recent_messages:
        for m in recent_messages[-2:]:
            txt = (m.get("content") or "").strip()
            if txt:
                chunks.append(txt[-400:])
    combined = "\n".join(chunks)
    if not combined.strip():
        return False
    return bool(_INTIMATE_ROUTE_RE.search(combined))


def looks_like_api_refusal(text: str) -> bool:
    """Проверяет начало ответа облачного API на системный отказ (фильтр контента), не путая с репликой персонажа в кавычках."""
    sample = (text or "").strip()[:400]
    if not sample:
        return False
    # Если это явно прямая речь персонажа в начале (кавычки/тире), не считаем отказом модели,
    # кроме явных мета-фраз про политику безопасности / ИИ.
    m = _API_REFUSAL_RE.search(sample)
    if not m:
        return False
    prefix = sample[: m.start()]
    # Проверяем, не находится ли совпадение внутри реплики персонажа в кавычках
    open_guil = prefix.count("«") - prefix.count("»")
    open_dq = prefix.count('"') % 2
    if open_guil > 0 or open_dq == 1:
        # Внутри кавычек считаем отказом только явные системные термины
        return bool(
            re.search(
                r"(?i)(политик[аеиу]\s+безопасности|как\s+языковая\s+модель|как\s+искусственный\s+интеллект|safety\s+guidelines|content\s+policy|as\s+an\s+ai)",
                m.group(0),
            )
        )
    return True


_STORY_USER_SEGMENT_RE = re.compile(
    r"(\([^()]*\S[^()]*\))|(\*[^*]*\S[^*]*\*)|(\"[^\"]*\S[^\"]*\"|«[^»]*\S[^»]*»|“[^”]*\S[^”]*”)"
)


def parse_story_user_segments(content: str, message_type: str = "normal") -> list[tuple[str, str]]:
    """Разбирает ход игрока на последовательность сегментов (director | action | speech | plain).

    Сохраняет полную обратную совместимость со старыми чатами, где тип задавался целиком через message_type.
    """
    clean = (content or "").strip()
    if not clean:
        return []

    matches = list(_STORY_USER_SEGMENT_RE.finditer(clean))
    if not matches:
        if message_type in ("action", "speech", "director"):
            return [(message_type, clean)]
        return [("plain", clean)]

    segments: list[tuple[str, str]] = []
    pos = 0
    for m in matches:
        if m.start() > pos:
            tail = clean[pos : m.start()].strip()
            if tail:
                fallback_kind = message_type if message_type in ("action", "speech", "director") else "plain"
                segments.append((fallback_kind, tail))
        if m.group(1) is not None:
            inner = m.group(1)[1:-1].strip()
            if inner:
                segments.append(("director", inner))
        elif m.group(2) is not None:
            inner = m.group(2)[1:-1].strip()
            if inner:
                segments.append(("action", inner))
        elif m.group(3) is not None:
            inner = m.group(3)[1:-1].strip()
            if inner:
                segments.append(("speech", inner))
        pos = m.end()
    if pos < len(clean):
        tail = clean[pos:].strip()
        if tail:
            fallback_kind = message_type if message_type in ("action", "speech", "director") else "plain"
            segments.append((fallback_kind, tail))
    return segments


_THOUGHT_HINT_RE = re.compile(
    r"(?i)\b(?:"
    r"дума[ею][тм]?|подумал[аи]?|размышля[ею][тм]?|мысл[иья]|в\s+мыслях|про\s+себя"
    r"|понима[ею][тм]?|понял[аи]?|осозна[еёю][тм]?|вспомина[ею][тм]?|вспомнил[аи]?"
    r"|бо[ия]т?ся|испугал[аи]?сь|наде[ею]т?ся|сомнева[ею]т?ся|чувству[ею][тм]?|почувствовал[аи]?"
    r"|решил[аи]?\s+про\s+себя|мысленно|внутри\s+(?:всё|все|себя)|сердце\s+(?:ёкнуло|екнуло|сжалось|замерло|колотится)"
    r")\b"
)
_PHYSICAL_HINT_RE = re.compile(
    r"(?i)\b(?:"
    r"кивнул[аи]?|кива[ею][тм]?|подошл[аи]?|подход[ия]т|шагнул[аи]?|сделал[аи]?\s+шаг|отошл[аи]?"
    r"|взял[аи]?|схватил[аи]?|отпустил[аи]?|толкнул[аи]?|ударил[аи]?|обнял[аи]?|поцеловал[аи]?|прижал[аи]?"
    r"|посмотрел[аи]?|смотр[ия]т|взглянул[аи]?|отвернул[аи]?сь|обернул[аи]?сь|улыбнул[аи]?сь|усмехнул[аи]?сь"
    r"|нахмурил[аи]?сь|вздохнул[аи]?|сел[аи]?|встал[аи]?|вышл[аи]?|вошл[аи]?|закрыл[аи]?|открыл[аи]?"
    r"|протянул[аи]?|убрал[аи]?|поднял[аи]?|опустил[аи]?|покачал[аи]?\s+головой|молча\s+стоит|стоит"
    r")\b"
)


def _looks_like_thought(text: str) -> bool:
    clean = (text or "").strip()
    if not clean:
        return False
    has_thought = bool(_THOUGHT_HINT_RE.search(clean))
    has_physical = bool(_PHYSICAL_HINT_RE.search(clean))
    return has_thought and not has_physical


def format_story_user_message(content: str, message_type: str = "normal", protag_name: str = "") -> str:
    """Форматирует составной ход игрока с явным субъектом (ГГ) и разделением мыслей, действий, реплик и приказов."""
    segments = parse_story_user_segments(content, message_type)
    if not segments:
        return ""
    who = (protag_name or "").strip() or "Главная героиня"
    parts: list[str] = []
    for kind, text in segments:
        if kind == "action":
            if _looks_like_thought(text):
                parts.append(f"[Внутренние мысли ГГ ({who}) — ТОЛЬКО в её голове, NPC НЕ слышат]: {text}")
            else:
                parts.append(f"[Физическое действие ГГ ({who}) — совершает сама героиня, видят NPC рядом]: {text}")
        elif kind == "speech":
            parts.append(f"[Реплика ГГ ({who}) вслух — говорит сама героиня]: «{text}»")
        elif kind == "director":
            parts.append(f"[Режиссёрский приказ ведущему — выполнить немедленно, не цитировать]: {text}")
        else:
            parts.append(f"[Ход ГГ ({who})]: {text}")
    return "\n".join(parts)


_STORY_META_LEAK_RE = re.compile(
    r"(?im)"
    r"(?:^|\n)\s*(?:[-*•]\s*)?(?:[*_`]*)"
    r"(?:"
    r"текст\s+в\s+зв[её]здочках"
    r"|«?текст\s+в\s+кавычках»?"
    r"|\[\s*(?:режисс[её]рск(?:ое\s+указание|ий\s+приказ)|продолжить\s+сцену|правило|действие\s+главной\s+героини|физическое\s+действие\s+гг|внутренние\s+мысли\s+гг|реплика\s+гг|ход\s+гг|словесная\s+реплика\s+главной\s+героини|бриф\s+режисс[её]ра)"
    r"|типы\s+сообщений\s+пользователя"
    r"|ж[её]сткая\s+граница\s+ответа"
    r"|план\s+сцены\s+на\s+этот\s+ход"
    r"|обязательные\s+правила\s+повествования"
    r"|##\s*(?:ж[её]сткая\s+граница|план\s+сцены|текущая\s+сцена|игровые\s+часы|живые\s+персонажи|граф\s+)"
    r"|\(\s*(?:обрати\s+внимание\s*:\s*не\s+пиши|напоминание\s*:\s*не\s+пиши)"
    r")"
)

_STRAY_FENCE_LINE_RE = re.compile(r"(?m)^\s*(?:```|~~~)[a-zA-Z0-9_-]*\s*$")


def has_story_meta_leak(text: str) -> bool:
    return bool(text and _STORY_META_LEAK_RE.search(text))


def sanitize_story_output(text: str) -> str:
    """Вырезает случайно просочившиеся строки системной инструкции, служебных тегов и мусорных ``` из ответа модели."""
    if not text:
        return ""
    cleaned = text
    m = _STORY_META_LEAK_RE.search(cleaned)
    if m:
        head = cleaned[: m.start()].rstrip()
        if head:
            cleaned = head
    cleaned = _STRAY_FENCE_LINE_RE.sub("", cleaned)
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    return cleaned.strip()


def _word_set(text: str) -> set[str]:
    return set(re.findall(r"[a-zA-Zа-яА-ЯёЁ0-9]{3,}", (text or "").casefold()))


def strip_echoed_prefix(reply: str, prev_assistant_text: str) -> str:
    """Убирает ведущие абзацы ответа, если модель дословно или почти дословно повторила прошлое сообщение."""
    clean_reply = (reply or "").strip()
    clean_prev = (prev_assistant_text or "").strip()
    if not clean_reply or not clean_prev:
        return clean_reply

    prev_paras = [p.strip() for p in re.split(r"\n\s*\n", clean_prev) if p.strip()]
    prev_word_sets = [_word_set(p) for p in prev_paras if len(_word_set(p)) >= 5]
    if not prev_word_sets:
        return clean_reply

    reply_paras = [p.strip() for p in re.split(r"\n\s*\n", clean_reply) if p.strip()]
    if len(reply_paras) <= 1:
        return clean_reply

    drop_count = 0
    for rp in reply_paras[:-1]:
        rwords = _word_set(rp)
        if len(rwords) < 5:
            break
        is_echo = False
        for pwords in prev_word_sets:
            overlap = len(rwords & pwords) / max(1, min(len(rwords), len(pwords)))
            if overlap >= 0.72:
                is_echo = True
                break
        if is_echo:
            drop_count += 1
        else:
            break

    if drop_count > 0:
        return "\n\n".join(reply_paras[drop_count:]).strip()
    return clean_reply


def is_full_echo_reply(reply: str, prev_assistant_text: str) -> bool:
    """Возвращает True, если весь ответ модели почти целиком повторяет предыдущий ответ."""
    rwords = _word_set(reply)
    pwords = _word_set(prev_assistant_text)
    if len(rwords) < 8 or len(pwords) < 8:
        return False
    overlap = len(rwords & pwords) / max(1, min(len(rwords), len(pwords)))
    return overlap >= 0.80




_IMPERSONATION_TY_RE = re.compile(
    r"\b(ты\s+(?:говоришь|сказала|произносишь|произнесла|отвечаешь|ответила|шепчешь|прошептала|кричишь|крикнула|"
    r"киваешь|кивнула|улыбаешься|улыбнулась|смеёшься|смеешься|рассмеялась|соглашаешься|согласилась|отказываешься|отказалась|"
    r"подходишь|подошла|идёшь|идешь|пошла|возвращаешься|вернулась|оборачиваешься|обернулась|"
    r"обнимаешь|обняла|целуешь|поцеловала|берёшь|берешь|взяла|встаёшь|встаешь|встала|уходишь|ушла|"
    r"решаешь|решила|думаешь|подумала|понимаешь|поняла|чувствуешь|почувствовала|"
    r"делаешь\s+глубокий|делаешь\s+шаг|надеваешь|надела|снимаешь|сняла|открываешь|открыла|закрываешь|закрыла|вздыхаешь|вздохнула))\b",
    re.IGNORECASE,
)

_DEAD_MEMORY_CONTEXT_RE = re.compile(
    r"(вспомн|память|могил|погиб|умер|мёртв|мертв|похорон|призрак|снит|во сне|когда-то|раньше|бывший|покойн)",
    re.IGNORECASE,
)


def validate_story_response(
    assistant_text: str,
    characters: list[dict[str, Any]],
) -> list[dict[str, str]]:
    """
    Лёгкий программный пост-валидатор ответа модели (без вызова LLM):
    1. Проверяет, не отыграла ли модель слова/действия за главную героиню [ГГ].
    2. Проверяет, не «воскресила» ли модель погибшего персонажа в активной сцене.
    """
    text = (assistant_text or "").strip()
    if not text:
        return []

    warnings: list[dict[str, str]] = []
    protag = next((c for c in (characters or []) if c.get("tag") == "protagonist"), None)
    protag_name = (protag.get("name") or "").strip() if protag else ""

    m_ty = _IMPERSONATION_TY_RE.search(text)
    if m_ty:
        warnings.append(
            {
                "code": "impersonation",
                "message": f"Модель могла отыграть действие или реплику за главную героиню («{m_ty.group(1)}»).",
                "match": m_ty.group(1),
            }
        )
    elif protag_name and len(protag_name) >= 2:
        p_esc = re.escape(protag_name)
        m_name = re.search(
            rf"\b{p_esc}\s+(?:сказала|ответила|прошептала|произнесла|кивнула|улыбнулась|подошла|пошла|подумала|решила|согласилась|понимает|чувствует|решает|оборачивается|произносит|говорит|отвечает|кивает|улыбается|идёт|идет|вздыхает|открывает|закрывает|подходит|возвращается)\b",
            text,
            re.IGNORECASE,
        )
        if m_name:
            warnings.append(
                {
                    "code": "impersonation",
                    "message": f"Модель могла описать действие или реплику от лица {protag_name} («{m_name.group(0)}»).",
                    "match": m_name.group(0),
                }
            )

    dead_npcs = [
        c for c in (characters or [])
        if c.get("tag") != "protagonist" and c.get("is_alive") is False and (c.get("name") or "").strip()
    ]
    for dead in dead_npcs:
        dname = dead["name"].strip()
        if len(dname) < 2:
            continue
        d_re = re.compile(rf"\b{re.escape(dname)}\b", re.IGNORECASE)
        for m in d_re.finditer(text):
            start = max(0, m.start() - 60)
            end = min(len(text), m.end() + 70)
            window = text[start:end]
            if _DEAD_MEMORY_CONTEXT_RE.search(window):
                continue
            if re.search(
                r"(?:—|«|сказал|ответил|вошёл|вошла|подошёл|подошла|улыбнул|посмотрел|произнёс|прошептал)",
                window,
                re.IGNORECASE,
            ):
                warnings.append(
                    {
                        "code": "dead_npc",
                        "message": f"Погибший персонаж «{dname}» упомянут как живой участник сцены.",
                        "match": dname,
                    }
                )
                break

    return warnings

