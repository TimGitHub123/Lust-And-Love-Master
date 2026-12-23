from __future__ import annotations

import html as html_lib
import json
import re
from html.parser import HTMLParser
from typing import Any
from urllib.parse import urlparse

import httpx

# Регулярка для заголовков ролей при копипасте из ChatGPT или текстовых логов
_USER_LABELS = (
    r"вы сказали|вы|игрок|главная героиня|главный герой|гг|пользователь|"
    r"you said|you|user|human|player|me"
)
_ASSISTANT_LABELS = (
    r"chatgpt сказал|chatgpt said|chatgpt|gpt-4o|gpt-4|gpt-5|gpt|"
    r"assistant|ai|ассистент|модель|мастер|рассказчик|ведущий|narrator|gm|dm|claude|gemini"
)

_ROLE_LINE_RE = re.compile(
    rf"^\s*(?:[#>*_`\-]+\s*)?(?P<label>{_USER_LABELS}|{_ASSISTANT_LABELS})(?:\s*[*_`]+)?\s*(?::|：)?\s*(?P<rest>.*)$",
    re.IGNORECASE,
)

_USER_LABEL_CHECK_RE = re.compile(rf"^(?:{_USER_LABELS})$", re.IGNORECASE)


def _clean_text(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\r", "\n").strip()


def _extract_chatgpt_mapping_messages(conv: dict[str, Any]) -> list[dict[str, str]]:
    """Восстанавливает линейную цепочку сообщений из древовидного mapping или linear_conversation ChatGPT."""
    linear = conv.get("linear_conversation")
    if isinstance(linear, list) and linear:
        chain = [n for n in linear if isinstance(n, dict)]
    else:
        mapping = conv.get("mapping")
        if not isinstance(mapping, dict) or not mapping:
            return []

        current_node = conv.get("current_node")
        chain = []

        if current_node and current_node in mapping:
            seen: set[str] = set()
            node_id: str | None = current_node
            while node_id and node_id in mapping and node_id not in seen:
                seen.add(node_id)
                node = mapping[node_id]
                if isinstance(node, dict):
                    chain.append(node)
                    node_id = node.get("parent")
                else:
                    break
            chain.reverse()
        else:
            nodes = [n for n in mapping.values() if isinstance(n, dict)]
            nodes.sort(
                key=lambda n: float(((n.get("message") or {}).get("create_time") or 0.0))
            )
            chain = nodes

    messages: list[dict[str, str]] = []
    for node in chain:
        msg = node.get("message")
        if not isinstance(msg, dict):
            continue
        author = msg.get("author") or {}
        role = str(author.get("role") or "").strip().lower()
        if role not in {"user", "assistant"}:
            continue
        meta = msg.get("metadata") or {}
        if meta.get("is_visually_hidden_from_conversation"):
            continue
        content_obj = msg.get("content") or {}
        parts = content_obj.get("parts")
        text_chunks: list[str] = []
        if isinstance(parts, list):
            for p in parts:
                if isinstance(p, str) and p.strip():
                    text_chunks.append(p.strip())
                elif isinstance(p, dict) and isinstance(p.get("text"), str) and p["text"].strip():
                    text_chunks.append(p["text"].strip())
        elif isinstance(content_obj.get("text"), str) and content_obj["text"].strip():
            text_chunks.append(content_obj["text"].strip())

        body = "\n".join(text_chunks).strip()
        if not body:
            continue
        messages.append({"role": role, "content": body})

    return messages


def _normalize_message_list(raw_list: list[Any]) -> list[dict[str, str]]:
    out: list[dict[str, str]] = []
    for item in raw_list:
        if not isinstance(item, dict):
            continue
        raw_role = str(item.get("role") or item.get("sender") or item.get("author") or "").strip().lower()
        if raw_role in {"user", "human", "player", "me", "вы", "игрок", "гг"}:
            role = "user"
        elif raw_role in {"assistant", "ai", "model", "gpt", "chatgpt", "narrator", "gm", "мастер", "ассистент", "рассказчик"}:
            role = "assistant"
        else:
            continue
        raw_content = item.get("content")
        if raw_content is None:
            raw_content = item.get("text")
        if isinstance(raw_content, list):
            raw_content = "\n".join(
                str(x.get("text") if isinstance(x, dict) else x)
                for x in raw_content
                if x
            )
        content = _clean_text(str(raw_content or ""))
        if not content:
            continue
        out.append({"role": role, "content": content})
    return out


def _make_conv_entry(
    title: str,
    messages: list[dict[str, str]],
    source: dict[str, Any] | None = None,
) -> dict[str, Any]:
    src = source if isinstance(source, dict) else {}
    return {
        "title": (title or "Импортированная история").strip()[:110],
        "messages": messages,
        "world_setting": str(src.get("world_setting") or "").strip(),
        "protagonist_profile": str(src.get("protagonist_profile") or "").strip(),
        "current_scene": str(src.get("current_scene") or "").strip(),
        "story_summary": str(src.get("story_summary") or "").strip(),
        "characters": src.get("characters") if isinstance(src.get("characters"), list) else [],
    }


def _parse_json_data(data: Any) -> list[dict[str, Any]]:
    conversations: list[dict[str, Any]] = []

    if isinstance(data, list):
        if data and isinstance(data[0], dict) and (
            "mapping" in data[0] or "linear_conversation" in data[0] or "messages" in data[0]
        ):
            for idx, item in enumerate(data):
                if not isinstance(item, dict):
                    continue
                if "mapping" in item or "linear_conversation" in item:
                    msgs = _extract_chatgpt_mapping_messages(item)
                else:
                    msgs = _normalize_message_list(item.get("messages") or [])
                if not msgs:
                    continue
                title = str(item.get("title") or f"Импорт #{idx + 1}").strip()[:110]
                conversations.append(_make_conv_entry(title, msgs, item))
        else:
            msgs = _normalize_message_list(data)
            if msgs:
                conversations.append(_make_conv_entry("Импортированная история", msgs))
    elif isinstance(data, dict):
        if "mapping" in data or "linear_conversation" in data:
            msgs = _extract_chatgpt_mapping_messages(data)
            if msgs:
                conversations.append(
                    _make_conv_entry(str(data.get("title") or "История из ChatGPT"), msgs, data)
                )
        elif isinstance(data.get("conversations"), list):
            return _parse_json_data(data["conversations"])
        elif isinstance(data.get("messages"), list):
            msgs = _normalize_message_list(data["messages"])
            if msgs:
                conversations.append(
                    _make_conv_entry(str(data.get("title") or "Импортированная история"), msgs, data)
                )

    return conversations


def _resolve_turbo_value(arr: list[Any], val: Any, depth: int = 0) -> Any:
    """Разыменовывает React Router / Remix turbo-stream массив из страниц chatgpt.com/share/..."""
    if depth > 14:
        return None
    if isinstance(val, int):
        if 0 <= val < len(arr):
            return _resolve_turbo_value(arr, arr[val], depth + 1)
        return val
    if isinstance(val, list):
        # Иногда turbo-stream кодирует специальные типы как ["Map", ...] или просто список индексов
        return [_resolve_turbo_value(arr, item, depth + 1) for item in val]
    if isinstance(val, dict):
        resolved: dict[str, Any] = {}
        for k, v in val.items():
            if isinstance(k, str) and k.startswith("_") and k[1:].isdigit():
                key_idx = int(k[1:])
                real_key = arr[key_idx] if 0 <= key_idx < len(arr) else k
                if isinstance(real_key, str):
                    resolved[real_key] = _resolve_turbo_value(arr, v, depth + 1)
            else:
                resolved[str(k)] = _resolve_turbo_value(arr, v, depth + 1)
        return resolved
    return val


def _find_conversation_dict(obj: Any, depth: int = 0) -> dict[str, Any] | None:
    if depth > 12:
        return None
    if isinstance(obj, dict):
        if isinstance(obj.get("linear_conversation"), list) or isinstance(obj.get("mapping"), dict):
            return obj
        for v in obj.values():
            found = _find_conversation_dict(v, depth + 1)
            if found:
                return found
    elif isinstance(obj, list):
        for item in obj:
            found = _find_conversation_dict(item, depth + 1)
            if found:
                return found
    return None


def _extract_chatgpt_share_json_from_html(raw_html: str) -> list[dict[str, Any]]:
    """Пытается достать диалог из встроенных скриптов ChatGPT (__NEXT_DATA__ или React Router stream)."""
    # 1. __NEXT_DATA__ (классический формат share-страниц)
    next_m = re.search(
        r'<script[^>]+id=["\']__NEXT_DATA__["\'][^>]*>([\s\S]*?)</script>',
        raw_html,
        flags=re.IGNORECASE,
    )
    if next_m:
        try:
            next_data = json.loads(next_m.group(1))
            conv = _find_conversation_dict(next_data)
            if conv:
                msgs = _extract_chatgpt_mapping_messages(conv)
                if msgs:
                    return [_make_conv_entry(str(conv.get("title") or "История из ChatGPT"), msgs)]
        except Exception:
            pass

    # 2. React Router v7 / Remix streamController.enqueue("...") (современный chatgpt.com/share/...)
    enqueue_matches = re.findall(
        r'streamController\.enqueue\(\s*("(?:\\.|[^"\\])*")\s*\)',
        raw_html,
    )
    for encoded_str in enqueue_matches:
        try:
            inner_json_str = json.loads(encoded_str)
            if not isinstance(inner_json_str, str):
                continue
            arr = json.loads(inner_json_str)
            if not isinstance(arr, list) or len(arr) < 5:
                continue
            # Ищем индекс ключа "linear_conversation" или "mapping" прямо в плоском массиве
            for item in arr:
                if not isinstance(item, dict):
                    continue
                keys_resolved = set()
                for k in item.keys():
                    if isinstance(k, str) and k.startswith("_") and k[1:].isdigit():
                        idx = int(k[1:])
                        if 0 <= idx < len(arr) and isinstance(arr[idx], str):
                            keys_resolved.add(arr[idx])
                    else:
                        keys_resolved.add(str(k))
                if "linear_conversation" in keys_resolved or "mapping" in keys_resolved:
                    conv = _resolve_turbo_value(arr, item, depth=0)
                    if isinstance(conv, dict):
                        msgs = _extract_chatgpt_mapping_messages(conv)
                        if msgs:
                            title = str(conv.get("title") or "История из ChatGPT").strip()
                            return [_make_conv_entry(title, msgs)]
        except Exception:
            continue

    return []


class _ChatGPTDomParser(HTMLParser):
    """Извлекает сообщения из сохранённой HTML-страницы ChatGPT по атрибуту data-message-author-role."""

    _BLOCK_TAGS = {"p", "div", "li", "br", "h1", "h2", "h3", "h4", "h5", "h6", "pre", "blockquote"}
    _SKIP_TAGS = {"script", "style", "noscript", "svg", "button", "nav", "header", "footer"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.messages: list[dict[str, str]] = []
        self.page_title: str = ""
        self._in_title = False
        self._skip_depth = 0
        self._active_role: str | None = None
        self._role_depth = 0
        self._buf: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        if t == "title":
            self._in_title = True
            return
        if self._skip_depth > 0:
            if t not in {"br", "hr", "img", "input", "meta", "link"}:
                self._skip_depth += 1
            return
        if t in self._SKIP_TAGS:
            self._skip_depth = 1
            return

        attr_map = {k.lower(): (v or "") for k, v in attrs}
        role_attr = attr_map.get("data-message-author-role", "").strip().lower()
        if self._active_role is None and role_attr in {"user", "assistant"}:
            self._active_role = role_attr
            self._role_depth = 1
            self._buf = []
            return

        if self._active_role is not None:
            if t not in {"br", "hr", "img", "input", "meta", "link"}:
                self._role_depth += 1
            if t == "br":
                self._buf.append("\n")

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t == "title":
            self._in_title = False
            return
        if self._skip_depth > 0:
            self._skip_depth -= 1
            return
        if self._active_role is not None:
            if t in self._BLOCK_TAGS:
                self._buf.append("\n")
            self._role_depth -= 1
            if self._role_depth <= 0:
                text = re.sub(r"\n{3,}", "\n\n", "".join(self._buf)).strip()
                if text:
                    self.messages.append({"role": self._active_role, "content": text})
                self._active_role = None
                self._role_depth = 0
                self._buf = []

    def handle_data(self, data: str) -> None:
        if self._in_title:
            self.page_title += data
            return
        if self._skip_depth > 0:
            return
        if self._active_role is not None:
            self._buf.append(data)


def _extract_chatgpt_dom_from_html(raw_html: str) -> list[dict[str, Any]]:
    if "data-message-author-role" not in raw_html:
        return []
    parser = _ChatGPTDomParser()
    try:
        parser.feed(raw_html)
        parser.close()
    except Exception:
        return []
    if not parser.messages:
        return []
    title = re.sub(r"\s*[|\-–—]\s*ChatGPT\s*$", "", parser.page_title.strip(), flags=re.IGNORECASE).strip()
    if not title or title.lower() == "chatgpt":
        title = "История из ChatGPT"
    return [_make_conv_entry(title, parser.messages)]


def _parse_plain_text_dialogue(text: str, filename: str = "") -> list[dict[str, Any]]:
    clean = _clean_text(text)
    if not clean:
        return []

    lines = clean.split("\n")
    messages: list[dict[str, str]] = []
    cur_role: str | None = None
    cur_buf: list[str] = []

    def flush() -> None:
        nonlocal cur_role, cur_buf
        if cur_role and cur_buf:
            body = "\n".join(cur_buf).strip()
            if body:
                messages.append({"role": cur_role, "content": body})
        cur_buf = []

    for line in lines:
        m = _ROLE_LINE_RE.match(line)
        if m:
            label = m.group("label").strip()
            rest = m.group("rest").strip()
            has_colon = ":" in line or "：" in line
            is_exact_header = not rest and len(line.strip()) <= 32
            if has_colon or is_exact_header:
                flush()
                cur_role = "user" if _USER_LABEL_CHECK_RE.match(label) else "assistant"
                if rest:
                    cur_buf.append(rest)
                continue
        cur_buf.append(line)

    if cur_role is None:
        body = "\n".join(cur_buf).strip()
        if body:
            messages.append({"role": "assistant", "content": body})
    else:
        flush()

    if not messages:
        return []

    default_title = "Импортированная история"
    if filename:
        stem = re.sub(r"\.[^.]+$", "", filename.strip())
        if stem:
            default_title = stem[:100]

    return [_make_conv_entry(default_title, messages)]


def parse_import_payload(content: str, filename: str = "") -> list[dict[str, Any]]:
    """Универсальный парсер для ChatGPT share/chat HTML, conversations.json, JSON, TXT и Markdown."""
    raw = (content or "").strip()
    if not raw:
        return []

    # 1. Пробуем как чистый JSON
    if raw.startswith("{") or raw.startswith("["):
        try:
            data = json.loads(raw)
            parsed = _parse_json_data(data)
            if parsed:
                return parsed
        except json.JSONDecodeError:
            pass

    # 2. HTML-страницы (официальный экспорт chat.html, сохранённая страница ChatGPT, share-ссылка)
    head_lower = raw[:4000].lower()
    if "<html" in head_lower or "<!doctype html" in head_lower or "jsondata" in head_lower or "data-message-author-role" in raw:
        # 2a. Официальный экспорт chat.html (var jsonData = [...])
        m = re.search(r"var\s+jsonData\s*=\s*(\[[\s\S]*?\]);", raw)
        if m:
            try:
                data = json.loads(m.group(1))
                parsed = _parse_json_data(data)
                if parsed:
                    return parsed
            except json.JSONDecodeError:
                pass

        # 2b. Встроенные данные ChatGPT share (__NEXT_DATA__ / React Router stream)
        share_parsed = _extract_chatgpt_share_json_from_html(raw)
        if share_parsed:
            return share_parsed

        # 2c. Сохранённая страница ChatGPT (DOM с data-message-author-role)
        dom_parsed = _extract_chatgpt_dom_from_html(raw)
        if dom_parsed:
            return dom_parsed

        # 2d. Обычный HTML — снимаем теги и разбираем как текст
        stripped = re.sub(r"<script[\s\S]*?</script>", "", raw, flags=re.IGNORECASE)
        stripped = re.sub(r"<style[\s\S]*?</style>", "", stripped, flags=re.IGNORECASE)
        stripped = re.sub(r"<br\s*/?>", "\n", stripped, flags=re.IGNORECASE)
        stripped = re.sub(r"</p>|</div>|</li>|</h[1-6]>", "\n", stripped, flags=re.IGNORECASE)
        stripped = html_lib.unescape(re.sub(r"<[^>]+>", "", stripped))
        return _parse_plain_text_dialogue(stripped, filename=filename)

    # 3. Обычный текст / Markdown / копипаста из ChatGPT
    return _parse_plain_text_dialogue(raw, filename=filename)


def validate_chatgpt_share_url(url: str) -> str:
    clean = (url or "").strip()
    if not clean:
        raise ValueError("Вставьте публичную ссылку на чат ChatGPT (https://chatgpt.com/share/...).")
    if not clean.startswith(("http://", "https://")):
        clean = "https://" + clean
    parsed = urlparse(clean)
    host = (parsed.hostname or "").lower()
    path = parsed.path or ""
    if host not in {"chatgpt.com", "www.chatgpt.com", "chat.openai.com"}:
        raise ValueError("Поддерживаются только ссылки с chatgpt.com или chat.openai.com.")
    if path.startswith("/c/"):
        raise ValueError(
            "Обычные приватные ссылки chatgpt.com/c/... закрыты авторизацией OpenAI. "
            "Нажмите в ChatGPT «Поделиться» → «Создать ссылку» и вставьте публичную ссылку вида chatgpt.com/share/..."
        )
    if not re.match(r"^/share/[A-Za-z0-9\-_]+", path):
        raise ValueError(
            "Нужна публичная ссылка вида https://chatgpt.com/share/... "
            "(создаётся в ChatGPT через кнопку «Поделиться» → «Создать ссылку»)."
        )
    return clean


async def fetch_chatgpt_share_url(url: str) -> list[dict[str, Any]]:
    """Загружает публичную share-ссылку ChatGPT и извлекает диалог."""
    clean_url = validate_chatgpt_share_url(url)

    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/131.0.0.0 Safari/537.36"
        ),
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "ru-RU,ru;q=0.9,en-US;q=0.8,en;q=0.7",
    }

    status_code = 0
    html_text = ""

    # Пробуем curl_cffi (если установлен в окружении — гораздо лучше проходит Cloudflare)
    used_curl_cffi = False
    try:
        from curl_cffi.requests import AsyncSession as CurlAsyncSession  # type: ignore

        async with CurlAsyncSession(impersonate="chrome", timeout=25) as session:
            resp = await session.get(clean_url, headers=headers, allow_redirects=True)
            status_code = resp.status_code
            html_text = resp.text or ""
            used_curl_cffi = True
    except ImportError:
        pass
    except Exception:
        pass

    if not used_curl_cffi:
        try:
            async with httpx.AsyncClient(follow_redirects=True, timeout=25.0) as client:
                resp = await client.get(clean_url, headers=headers)
                status_code = resp.status_code
                html_text = resp.text or ""
        except httpx.HTTPError as exc:
            raise ValueError(f"Не удалось подключиться к ChatGPT: {exc}") from exc

    lower_head = html_text[:6000].lower()
    is_cloudflare = (
        status_code in {403, 503}
        or "just a moment" in lower_head
        or "cf-mitigated" in lower_head
        or "challenge-platform" in lower_head
    )
    if is_cloudflare:
        raise ValueError(
            "OpenAI (Cloudflare) заблокировал прямой запрос к ссылке. "
            "Обход за 5 секунд: откройте эту ссылку в браузере → нажмите Ctrl+S (сохранить как .html) "
            "и загрузите сохранённый файл во вкладке «Из файла» (или скопируйте текст Ctrl+A → Ctrl+C во вкладку «Вставить текст»)."
        )

    if status_code == 404:
        raise ValueError("Ссылка не найдена (404). Проверьте, что ссылка «Поделиться» не была удалена в ChatGPT.")
    if status_code >= 400:
        raise ValueError(f"ChatGPT вернул ошибку HTTP {status_code}. Попробуйте сохранить страницу через Ctrl+S и загрузить во вкладке «Из файла».")

    convs = parse_import_payload(html_text, filename="chatgpt-share.html")
    if not convs or not convs[0].get("messages"):
        raise ValueError(
            "Не удалось извлечь сообщения со страницы ChatGPT (возможно, изменился формат или страница требует входа). "
            "Откройте ссылку в браузере, сохраните её через Ctrl+S и загрузите во вкладке «Из файла»."
        )
    return convs
