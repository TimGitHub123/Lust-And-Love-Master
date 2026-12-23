from __future__ import annotations

import asyncio
import json
import threading
import time
from abc import ABC, abstractmethod
from typing import Any, AsyncIterator

from .config import Settings

WEB_SEARCH_TOOL_SCHEMA: dict[str, Any] = {
    "type": "function",
    "function": {
        "name": "web_search",
        "description": (
            "Ищет актуальную информацию в интернете. Вызывай этот инструмент, "
            "если вопрос касается свежих новостей, текущих цен, курсов, погоды, "
            "событий после обучения модели, фактов, в которых ты не уверен, "
            "или конкретных сайтов/документации. Не вызывай для обычных задач "
            "на программирование, переводы, математику или общих бесед."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "Краткий и точный поисковый запрос",
                }
            },
            "required": ["query"],
        },
    },
}


class BaseLLMEngine(ABC):
    """Базовый интерфейс для локального движка LLM."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.is_loaded = False
        self._load_lock = threading.Lock()

    @abstractmethod
    def load(self) -> None:
        """Загружает модель в память (если требуется движком)."""

    @abstractmethod
    async def stream_generate(
        self,
        messages: list[dict[str, Any]],
        *,
        temperature: float,
        max_tokens: int,
        top_p: float,
        enable_thinking: bool | None = None,
        cancel_event: asyncio.Event | None = None,
    ) -> AsyncIterator[str]:
        """Асинхронно отдаёт фрагменты сгенерированного текста."""
        yield ""  # pragma: no cover

    async def complete_once(
        self,
        messages: list[dict[str, Any]],
        *,
        temperature: float = 0.2,
        max_tokens: int = 512,
        top_p: float = 0.9,
        enable_thinking: bool | None = False,
    ) -> str:
        """Вспомогательный не-потоковый вызов (для анализа персонажей и хроники сюжета)."""
        parts: list[str] = []
        async for chunk in self.stream_generate(
            messages,
            temperature=temperature,
            max_tokens=max_tokens,
            top_p=top_p,
            enable_thinking=enable_thinking,
        ):
            parts.append(chunk)
        return "".join(parts).strip()

    async def decide_web_search(
        self,
        messages: list[dict[str, Any]],
        *,
        temperature: float,
        max_tokens: int,
        top_p: float,
        enable_thinking: bool | None = None,
    ) -> dict[str, Any]:
        return {"action": "fallback"}

    def info(self) -> dict[str, Any]:
        return {
            "backend": self.settings.llm_backend,
            "model": self.settings.model_name,
            "loaded": self.is_loaded,
            "device": self.settings.device,
        }


class TransformersEngine(BaseLLMEngine):
    def __init__(self, settings: Settings) -> None:
        super().__init__(settings)
        self.tokenizer: Any = None
        self.model: Any = None
        self.resolved_device: str = settings.device

    def load(self) -> None:
        if self.is_loaded:
            return
        with self._load_lock:
            if self.is_loaded:
                return

            import torch
            from transformers import AutoModelForCausalLM, AutoTokenizer

            model_name = self.settings.model_name
            self.tokenizer = AutoTokenizer.from_pretrained(model_name)

            model_kwargs: dict[str, Any] = {}

            if self.settings.load_in_4bit:
                from transformers import BitsAndBytesConfig

                model_kwargs["quantization_config"] = BitsAndBytesConfig(
                    load_in_4bit=True,
                    bnb_4bit_compute_dtype=torch.float16,
                    bnb_4bit_quant_type="nf4",
                    bnb_4bit_use_double_quant=True,
                )
                model_kwargs["device_map"] = "auto"
                self.resolved_device = "cuda (4-bit)"
            elif self.settings.device == "auto":
                if torch.cuda.is_available():
                    model_kwargs["torch_dtype"] = "auto"
                    model_kwargs["device_map"] = "auto"
                    self.resolved_device = f"cuda ({torch.cuda.get_device_name(0)})"
                elif hasattr(torch.backends, "mps") and torch.backends.mps.is_available():
                    model_kwargs["torch_dtype"] = torch.float16
                    self.resolved_device = "mps"
                else:
                    model_kwargs["torch_dtype"] = torch.float32
                    self.resolved_device = "cpu"
            else:
                self.resolved_device = self.settings.device
                if self.settings.device == "cuda":
                    model_kwargs["torch_dtype"] = "auto"
                    model_kwargs["device_map"] = "auto"
                elif self.settings.device == "mps":
                    model_kwargs["torch_dtype"] = torch.float16
                else:
                    model_kwargs["torch_dtype"] = torch.float32

            self.model = AutoModelForCausalLM.from_pretrained(
                model_name, **model_kwargs
            )
            if "device_map" not in model_kwargs:
                self.model.to(self.resolved_device)
            self.model.eval()
            self.is_loaded = True

    def info(self) -> dict[str, Any]:
        data = super().info()
        data["device"] = self.resolved_device
        return data

    async def stream_generate(
        self,
        messages: list[dict[str, Any]],
        *,
        temperature: float,
        max_tokens: int,
        top_p: float,
        enable_thinking: bool | None = None,
        cancel_event: asyncio.Event | None = None,
    ) -> AsyncIterator[str]:
        if not self.is_loaded:
            await asyncio.to_thread(self.load)

        from transformers import (
            StoppingCriteria,
            StoppingCriteriaList,
            TextIteratorStreamer,
        )

        stop_flag = threading.Event()

        class _CancelStoppingCriteria(StoppingCriteria):
            def __call__(self, input_ids: Any, scores: Any, **kwargs: Any) -> bool:
                return stop_flag.is_set()

        if hasattr(self.tokenizer, "apply_chat_template") and self.tokenizer.chat_template:
            tpl_kwargs: dict[str, Any] = {
                "tokenize": False,
                "add_generation_prompt": True,
            }
            if enable_thinking is not None:
                tpl_kwargs["enable_thinking"] = enable_thinking
            try:
                prompt_text = self.tokenizer.apply_chat_template(messages, **tpl_kwargs)
            except TypeError:
                tpl_kwargs.pop("enable_thinking", None)
                prompt_text = self.tokenizer.apply_chat_template(messages, **tpl_kwargs)
        else:
            prompt_text = "\n".join(
                f"{m['role'].capitalize()}: {m['content']}" for m in messages
            ) + "\nAssistant:"

        inputs = self.tokenizer([prompt_text], return_tensors="pt").to(self.model.device)
        streamer = TextIteratorStreamer(
            self.tokenizer,
            skip_prompt=True,
            skip_special_tokens=True,
        )

        gen_kwargs: dict[str, Any] = {
            **inputs,
            "streamer": streamer,
            "max_new_tokens": max_tokens,
            "stopping_criteria": StoppingCriteriaList([_CancelStoppingCriteria()]),
        }
        if temperature > 0:
            gen_kwargs.update(
                {
                    "do_sample": True,
                    "temperature": temperature,
                    "top_p": top_p,
                }
            )
        else:
            gen_kwargs["do_sample"] = False

        loop = asyncio.get_running_loop()
        queue: asyncio.Queue[tuple[str, Any]] = asyncio.Queue()

        def _run_generation() -> None:
            try:
                self.model.generate(**gen_kwargs)
            except Exception as exc:
                loop.call_soon_threadsafe(queue.put_nowait, ("error", exc))

        def _consume_streamer() -> None:
            try:
                for chunk in streamer:
                    if stop_flag.is_set():
                        break
                    if chunk:
                        loop.call_soon_threadsafe(queue.put_nowait, ("token", chunk))
            except Exception as exc:
                loop.call_soon_threadsafe(queue.put_nowait, ("error", exc))
            finally:
                loop.call_soon_threadsafe(queue.put_nowait, ("done", None))

        threading.Thread(target=_run_generation, daemon=True).start()
        threading.Thread(target=_consume_streamer, daemon=True).start()

        try:
            while True:
                if cancel_event and cancel_event.is_set():
                    stop_flag.set()
                    break
                try:
                    kind, payload = await asyncio.wait_for(queue.get(), timeout=0.1)
                except asyncio.TimeoutError:
                    continue
                if kind == "token":
                    yield payload
                elif kind == "error":
                    raise payload
                elif kind == "done":
                    break
        finally:
            stop_flag.set()


class LlamaCppEngine(BaseLLMEngine):
    def __init__(self, settings: Settings) -> None:
        super().__init__(settings)
        self.llm: Any = None

    def load(self) -> None:
        if self.is_loaded:
            return
        with self._load_lock:
            if self.is_loaded:
                return
            if not self.settings.gguf_model_path:
                raise ValueError(
                    "Не задан GGUF_MODEL_PATH в .env для движка llama_cpp."
                )

            from llama_cpp import Llama

            self.llm = Llama(
                model_path=self.settings.gguf_model_path,
                n_ctx=self.settings.gguf_n_ctx,
                n_gpu_layers=self.settings.gguf_n_gpu_layers,
                verbose=False,
            )
            self.is_loaded = True

    def info(self) -> dict[str, Any]:
        return {
            "backend": "llama_cpp",
            "model": self.settings.gguf_model_path or self.settings.model_name,
            "loaded": self.is_loaded,
            "device": f"n_gpu_layers={self.settings.gguf_n_gpu_layers}",
        }

    async def stream_generate(
        self,
        messages: list[dict[str, Any]],
        *,
        temperature: float,
        max_tokens: int,
        top_p: float,
        enable_thinking: bool | None = None,
        cancel_event: asyncio.Event | None = None,
    ) -> AsyncIterator[str]:
        if not self.is_loaded:
            await asyncio.to_thread(self.load)

        loop = asyncio.get_running_loop()
        queue: asyncio.Queue[tuple[str, Any]] = asyncio.Queue()
        stop_flag = threading.Event()

        def _worker() -> None:
            try:
                stream = self.llm.create_chat_completion(
                    messages=messages,
                    temperature=temperature,
                    max_tokens=max_tokens,
                    top_p=top_p,
                    stream=True,
                )
                for chunk in stream:
                    if stop_flag.is_set():
                        break
                    delta = chunk["choices"][0].get("delta", {})
                    content = delta.get("content")
                    if content:
                        loop.call_soon_threadsafe(queue.put_nowait, ("token", content))
            except Exception as exc:
                loop.call_soon_threadsafe(queue.put_nowait, ("error", exc))
            finally:
                loop.call_soon_threadsafe(queue.put_nowait, ("done", None))

        threading.Thread(target=_worker, daemon=True).start()

        try:
            while True:
                if cancel_event and cancel_event.is_set():
                    stop_flag.set()
                    break
                try:
                    kind, payload = await asyncio.wait_for(queue.get(), timeout=0.1)
                except asyncio.TimeoutError:
                    continue
                if kind == "token":
                    yield payload
                elif kind == "error":
                    raise payload
                elif kind == "done":
                    break
        finally:
            stop_flag.set()



# GBNF-грамматика для llama-server: разрешает только печатный ASCII (английский, цифры,
# пунктуация, код, Markdown, теги <think>), русскую кириллицу (А-Я, а-я, Ё, ё) и базовую
# русскую типографику («»–—…№). Физически блокирует украинские буквы (і, ї, є, ґ),
# китайские иероглифы и прочие алфавиты на уровне сэмплера.
RU_EN_GBNF_GRAMMAR = (
    r"root ::= [\x20-\x7E\t\n\r\u0410-\u044F\u0401\u0451"
    r"\u00AB\u00BB\u2013\u2014\u2026\u2116\u2018\u2019\u201C\u201D\u2022]+"
)


def _normalize_messages_for_strict_templates(
    messages: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """
    Приводит историю сообщений к строгому формату [system?, user, assistant, user, ...],
    необходимому для Gemma 2/3, Mistral и других моделей со строгим Jinja-шаблоном чата.
    """
    system_parts: list[str] = []
    convo: list[dict[str, Any]] = []

    for m in messages or []:
        role = str(m.get("role") or "user").strip().lower()
        content = str(m.get("content") or "")
        if role == "system":
            if content.strip():
                system_parts.append(content.strip())
            continue
        if role not in {"user", "assistant"}:
            role = "user"
        if not content.strip():
            continue
        if convo and convo[-1]["role"] == role:
            convo[-1] = {
                "role": role,
                "content": f"{convo[-1]['content']}\n\n{content}",
            }
        else:
            convo.append({"role": role, "content": content})

    # В моделях Gemma 3 / Mistral первое сообщение после system обязано быть от user
    if convo and convo[0]["role"] == "assistant":
        convo.insert(0, {"role": "user", "content": "Начни историю."})
    elif not convo:
        convo.append({"role": "user", "content": "Продолжи."})

    normalized: list[dict[str, Any]] = []
    if system_parts:
        normalized.append({"role": "system", "content": "\n\n".join(system_parts)})
    normalized.extend(convo)
    return normalized


class OpenAICompatEngine(BaseLLMEngine):
    """
    Подключение к локальному OpenAI-совместимому серверу (llama-server, Ollama, vLLM, LM Studio).
    """

    def load(self) -> None:
        self.is_loaded = True

    def info(self) -> dict[str, Any]:
        return {
            "backend": "openai_compat",
            "model": self.settings.model_name,
            "loaded": True,
            "device": self.settings.openai_base_url,
        }

    async def complete_once(
        self,
        messages: list[dict[str, Any]],
        *,
        temperature: float = 0.2,
        max_tokens: int = 512,
        top_p: float = 0.9,
        enable_thinking: bool | None = False,
    ) -> str:
        import httpx

        url = f"{self.settings.openai_base_url}/chat/completions"
        headers = {
            "Authorization": f"Bearer {self.settings.openai_api_key}",
            "Content-Type": "application/json",
        }
        norm_messages = _normalize_messages_for_strict_templates(messages)
        payload: dict[str, Any] = {
            "model": self.settings.model_name,
            "messages": norm_messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
            "top_p": top_p,
            "stream": False,
        }
        if enable_thinking is not None:
            payload["chat_template_kwargs"] = {"enable_thinking": enable_thinking}
        if self.settings.default_min_p > 0:
            payload["min_p"] = self.settings.default_min_p
        if self.settings.enforce_ru_en_only:
            payload["grammar"] = RU_EN_GBNF_GRAMMAR

        async with httpx.AsyncClient(timeout=None, trust_env=False) as client:
            deadline = time.monotonic() + 75.0
            while True:
                resp = await client.post(url, headers=headers, json=payload)
                if resp.status_code == 503 and any(
                    k in (resp.text or "").lower()
                    for k in ("loading model", "loading_model", "unavailable_error")
                ):
                    if time.monotonic() < deadline:
                        await asyncio.sleep(1.5)
                        continue
                    raise RuntimeError(
                        "Локальная модель всё ещё загружается в память (HTTP 503). Подождите немного и повторите запрос."
                    )
                break
            if resp.status_code in (400, 422) and any(
                k in payload for k in ("grammar", "min_p", "chat_template_kwargs")
            ):
                payload.pop("grammar", None)
                payload.pop("min_p", None)
                payload.pop("chat_template_kwargs", None)
                resp = await client.post(url, headers=headers, json=payload)
            if resp.status_code >= 400:
                detail = (resp.text or "").strip()[:400]
                raise RuntimeError(f"HTTP {resp.status_code}: {detail or resp.reason_phrase}")
            data = resp.json()
        choices = data.get("choices") or []
        if not choices:
            return ""
        msg = choices[0].get("message") or {}
        return str(msg.get("content") or "").strip()

    async def decide_web_search(
        self,
        messages: list[dict[str, Any]],
        *,
        temperature: float,
        max_tokens: int,
        top_p: float,
        enable_thinking: bool | None = None,
    ) -> dict[str, Any]:
        import httpx

        url = f"{self.settings.openai_base_url}/chat/completions"
        headers = {
            "Authorization": f"Bearer {self.settings.openai_api_key}",
            "Content-Type": "application/json",
        }
        payload: dict[str, Any] = {
            "model": self.settings.model_name,
            "messages": _normalize_messages_for_strict_templates(messages),
            "tools": [WEB_SEARCH_TOOL_SCHEMA],
            "tool_choice": "auto",
            "temperature": temperature,
            "max_tokens": max_tokens,
            "top_p": top_p,
            "stream": False,
        }
        if enable_thinking is not None:
            payload["chat_template_kwargs"] = {"enable_thinking": enable_thinking}

        try:
            async with httpx.AsyncClient(timeout=None, trust_env=False) as client:
                resp = await client.post(url, headers=headers, json=payload)
                if resp.status_code >= 400:
                    return {"action": "fallback"}
                data = resp.json()
        except Exception:
            return {"action": "fallback"}

        choices = data.get("choices") or []
        if not choices:
            return {"action": "fallback"}

        msg = choices[0].get("message") or {}
        tool_calls = msg.get("tool_calls") or []
        for tc in tool_calls:
            fn = tc.get("function") or {}
            if fn.get("name") == "web_search":
                raw_args = fn.get("arguments") or "{}"
                try:
                    parsed = json.loads(raw_args) if isinstance(raw_args, str) else raw_args
                except json.JSONDecodeError:
                    parsed = {}
                query = str(parsed.get("query") or "").strip()
                if query:
                    return {"action": "search", "query": query}

        content = (msg.get("content") or "").strip()
        reasoning = (msg.get("reasoning_content") or "").strip()
        if content or reasoning:
            return {"action": "answer", "content": content, "reasoning": reasoning}
        return {"action": "fallback"}

    async def stream_generate(
        self,
        messages: list[dict[str, Any]],
        *,
        temperature: float,
        max_tokens: int,
        top_p: float,
        enable_thinking: bool | None = None,
        cancel_event: asyncio.Event | None = None,
    ) -> AsyncIterator[str]:
        import httpx

        url = f"{self.settings.openai_base_url}/chat/completions"
        headers = {
            "Authorization": f"Bearer {self.settings.openai_api_key}",
            "Content-Type": "application/json",
        }
        norm_messages = _normalize_messages_for_strict_templates(messages)
        payload: dict[str, Any] = {
            "model": self.settings.model_name,
            "messages": norm_messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
            "top_p": top_p,
            "repeat_penalty": 1.08,
            "presence_penalty": 0.2,
            "stream": True,
        }
        if enable_thinking is not None:
            payload["chat_template_kwargs"] = {"enable_thinking": enable_thinking}
        if self.settings.default_min_p > 0:
            payload["min_p"] = self.settings.default_min_p
        if self.settings.enforce_ru_en_only:
            payload["grammar"] = RU_EN_GBNF_GRAMMAR

        in_thinking = False

        async with httpx.AsyncClient(timeout=None, trust_env=False) as client:
            # Если сервер не поддерживает grammar/min_p/chat_template_kwargs,
            # аккуратно повторим запрос без этих полей.
            async def _open_stream(req_payload: dict[str, Any]):
                return client.stream("POST", url, headers=headers, json=req_payload)

            deadline = time.monotonic() + 75.0
            stream_cm = await _open_stream(payload)
            resp = await stream_cm.__aenter__()
            try:
                while resp.status_code == 503:
                    raw_503 = (await resp.aread()).decode("utf-8", errors="replace").strip()
                    low_503 = raw_503.lower()
                    if any(k in low_503 for k in ("loading model", "loading_model", "unavailable_error")):
                        if cancel_event and cancel_event.is_set():
                            return
                        if time.monotonic() < deadline:
                            await stream_cm.__aexit__(None, None, None)
                            await asyncio.sleep(1.5)
                            stream_cm = await _open_stream(payload)
                            resp = await stream_cm.__aenter__()
                            continue
                        raise RuntimeError(
                            "Локальная модель всё ещё загружается в память (HTTP 503). Подождите немного и повторите отправку."
                        )
                    raise RuntimeError(f"HTTP 503: {raw_503[:400] or resp.reason_phrase}")
                if resp.status_code in (400, 422) and any(
                    k in payload for k in ("grammar", "min_p", "chat_template_kwargs", "repeat_penalty", "presence_penalty")
                ):
                    await stream_cm.__aexit__(None, None, None)
                    payload.pop("grammar", None)
                    payload.pop("min_p", None)
                    payload.pop("chat_template_kwargs", None)
                    payload.pop("repeat_penalty", None)
                    payload.pop("presence_penalty", None)
                    stream_cm = await _open_stream(payload)
                    resp = await stream_cm.__aenter__()
                if resp.status_code >= 400:
                    raw_err = (await resp.aread()).decode("utf-8", errors="replace").strip()[:400]
                    raise RuntimeError(f"HTTP {resp.status_code}: {raw_err or resp.reason_phrase}")
                async for line in resp.aiter_lines():
                    if cancel_event and cancel_event.is_set():
                        break
                    if not line or not line.startswith("data:"):
                        continue
                    data_str = line[5:].strip()
                    if data_str == "[DONE]":
                        break
                    try:
                        chunk = json.loads(data_str)
                    except json.JSONDecodeError:
                        continue
                    choices = chunk.get("choices") or []
                    if not choices:
                        continue
                    delta = choices[0].get("delta") or {}

                    reasoning = delta.get("reasoning_content")
                    content = delta.get("content")

                    if reasoning:
                        if not in_thinking:
                            in_thinking = True
                            yield "<think>\n"
                        yield reasoning

                    if content:
                        if in_thinking:
                            in_thinking = False
                            yield "\n</think>\n\n"
                        yield content
            finally:
                await stream_cm.__aexit__(None, None, None)

        if in_thinking:
            yield "\n</think>\n"


class MockEngine(BaseLLMEngine):
    def load(self) -> None:
        self.is_loaded = True

    def info(self) -> dict[str, Any]:
        return {
            "backend": "mock",
            "model": f"{self.settings.model_name} (mock)",
            "loaded": True,
            "device": "cpu (demo)",
        }

    async def complete_once(
        self,
        messages: list[dict[str, Any]],
        *,
        temperature: float = 0.2,
        max_tokens: int = 512,
        top_p: float = 0.9,
        enable_thinking: bool | None = False,
    ) -> str:
        sys_text = messages[0]["content"] if messages else ""
        if "трекер состояния" in sys_text:
            return json.dumps(
                {
                    "characters": [
                        {
                            "name": "Александр",
                            "role": "Таинственный незнакомец",
                            "mood": "Заинтригован",
                            "relationship": 58,
                            "traits": ["сдержанный", "внимательный", "теплеет к ГГ"],
                            "notes": "Заинтересовался главным героем после разговора.",
                        }
                    ]
                },
                ensure_ascii=False,
            )
        return "Главный герой встретил Александра, и между ними завязался тёплый разговор."

    async def stream_generate(
        self,
        messages: list[dict[str, Any]],
        *,
        temperature: float,
        max_tokens: int,
        top_p: float,
        enable_thinking: bool | None = None,
        cancel_event: asyncio.Event | None = None,
    ) -> AsyncIterator[str]:
        last_user = next(
            (m["content"] for m in reversed(messages) if m["role"] == "user"),
            "",
        )
        reply = (
            f"*Александр медленно поднимает взгляд от чашки кофе и слегка улыбается.*\n\n"
            f"— Я ждал, что ты скажешь нечто подобное на «{last_user}»."
        )
        for token in reply.split(" "):
            if cancel_event and cancel_event.is_set():
                break
            yield token + " "
            await asyncio.sleep(0.015)


def create_engine(settings: Settings) -> BaseLLMEngine:
    backend = settings.llm_backend
    if backend == "transformers":
        return TransformersEngine(settings)
    if backend == "llama_cpp":
        return LlamaCppEngine(settings)
    if backend == "openai_compat":
        return OpenAICompatEngine(settings)
    if backend == "mock":
        return MockEngine(settings)
    raise ValueError(
        f"Неизвестный LLM_BACKEND: '{backend}'. "
        "Доступные значения: transformers, llama_cpp, openai_compat, mock."
    )
