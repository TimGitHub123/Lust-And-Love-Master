from __future__ import annotations

import json
import re
from typing import Any


def _try_parse_json_dict(candidate: str) -> dict[str, Any] | None:
    if not candidate:
        return None
    attempts = [
        candidate,
        re.sub(r",\s*([}\]])", r"\1", candidate),
    ]
    for attempt in attempts:
        try:
            parsed = json.loads(attempt, strict=False)
            if isinstance(parsed, dict):
                return parsed
        except json.JSONDecodeError:
            pass
    return None


def _repair_truncated_json(text: str) -> dict[str, Any] | None:
    """Пытается аккуратно закрыть оборванный JSON-объект (если ответ модели уткнулся в лимит токенов)."""
    start = text.find("{")
    if start == -1:
        return None
    s = text[start:].strip()
    in_str = False
    escape = False
    stack: list[str] = []
    for ch in s:
        if in_str:
            if escape:
                escape = False
            elif ch == "\\":
                escape = True
            elif ch == '"':
                in_str = False
        else:
            if ch == '"':
                in_str = True
            elif ch == "{":
                stack.append("}")
            elif ch == "[":
                stack.append("]")
            elif ch in ("}", "]") and stack and stack[-1] == ch:
                stack.pop()
    repaired = s
    if in_str:
        if repaired.endswith("\\"):
            repaired = repaired[:-1]
        repaired += '"'
    repaired = re.sub(r",\s*$", "", repaired)
    repaired += "".join(reversed(stack))
    return _try_parse_json_dict(repaired)


_TRAILING_JSON_LEAK_RE = re.compile(
    r'(?:"|\\")?\s*,\s*"(?:clock|locations|location_edges|structures|characters|social_edges|secrets|threads|items|opening_scene|story_summary|current_scene|world_setting|protagonist_profile)"\s*:\s*[\[{"\d][\s\S]*$'
)


def _strip_trailing_json_leak(text: str) -> str:
    """Очищает случайный хвост JSON (например, `", "clock": {...}`), если модель оборвала вывод на середине структуры."""
    clean = (text or "").strip()
    if not clean:
        return ""
    clean = _TRAILING_JSON_LEAK_RE.sub("", clean).strip()
    return clean


def _extract_story_fields_regex(text: str) -> dict[str, Any] | None:
    """Резервное извлечение полей истории из почти-JSON (например, при обрыве или неэкранированных кавычках внутри строк)."""
    keys = ("title", "world_setting", "protagonist_profile", "opening_scene", "story_summary")
    result: dict[str, Any] = {}
    for k in keys:
        m = re.search(
            rf'"{k}"\s*:\s*"([\s\S]*?)"\s*(?:,\s*"[a-zA-Z_][a-zA-Z0-9_]*"\s*:|\s*}}|$)',
            text,
        )
        if m:
            val = _strip_trailing_json_leak(m.group(1).replace("\\n", "\n").replace('\\"', '"'))
            if val:
                result[k] = val

    # Попытка вытащить массив characters, если он присутствует
    cm = re.search(r'"characters"\s*:\s*(\[[\s\S]*)', text)
    if cm:
        arr_raw = cm.group(1)
        # Вырезаем отдельные объекты персонажей { ... }
        chars: list[dict[str, Any]] = []
        for obj_m in re.finditer(r"\{[^{}]*\}", arr_raw):
            obj = _try_parse_json_dict(obj_m.group(0))
            if obj and obj.get("name"):
                chars.append(obj)
        if chars:
            result["characters"] = chars

    # Попытка вытащить объект clock (даже если он слегка оборван в конце)
    clm = re.search(r'"clock"\s*:\s*(\{[\s\S]*)', text)
    if clm:
        clock_obj = _try_parse_json_dict(clm.group(1)) or _repair_truncated_json(clm.group(1))
        if isinstance(clock_obj, dict) and clock_obj:
            result["clock"] = clock_obj

    return result if result else None


def _extract_json_object(raw: str) -> dict[str, Any] | None:
    """Надёжно извлекает JSON-объект из ответа модели (устойчив к markdown, запятым, обрыву и лишним кавычкам)."""
    text = raw.strip()
    text = re.sub(r"<think>[\s\S]*?</think>", "", text).strip()
    fenced = re.search(r"```(?:json)?\s*([\s\S]*?)```", text)
    if fenced:
        text = fenced.group(1).strip()
    else:
        text = re.sub(r"^```(?:json)?\s*", "", text).strip()

    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end > start:
        parsed = _try_parse_json_dict(text[start : end + 1])
        if parsed is not None:
            return parsed

    repaired = _repair_truncated_json(text)
    if repaired is not None:
        return repaired

    return _extract_story_fields_regex(text)

