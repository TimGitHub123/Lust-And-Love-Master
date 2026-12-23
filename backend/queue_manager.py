from __future__ import annotations

import asyncio
from collections import deque
from dataclasses import dataclass
from typing import Any


class QueueFullError(Exception):
    """Очередь запросов к модели переполнена."""


@dataclass
class _Waiter:
    future: asyncio.Future[None]
    label: str = "ответом локальной модели"
    granted: bool = False


class GenerationQueue:
    """
    FIFO-очередь генерации для защиты видеокарты (VRAM) от перегрузки.
    Позволяет отслеживать позицию каждого запроса в очереди и снимать
    отменённые запросы без занятия GPU.
    """

    def __init__(self, max_concurrent: int = 1, max_queue_size: int = 10) -> None:
        self.max_concurrent = max(1, max_concurrent)
        self.max_queue_size = max(0, max_queue_size)
        self._active = 0
        self._active_task = ""
        self._waiters: deque[_Waiter] = deque()

    def stats(self) -> dict[str, Any]:
        return {
            "active": self._active,
            "queued": len(self._waiters),
            "max_concurrent": self.max_concurrent,
            "max_queue_size": self.max_queue_size,
            "active_task": self._active_task,
        }

    def position_of(self, waiter: _Waiter) -> int:
        for idx, item in enumerate(self._waiters, start=1):
            if item is waiter:
                return idx
        return 0

    def enqueue(self, label: str = "ответом локальной модели") -> tuple[bool, _Waiter | None]:
        """
        Пытается сразу занять слот GPU.
        Возвращает (acquired_immediately, waiter).
        Если слот занят — ставит запрос в очередь или бросает QueueFullError.
        """
        clean_label = (label or "ответом локальной модели").strip()
        if self._active < self.max_concurrent:
            self._active += 1
            self._active_task = clean_label
            return True, None

        if len(self._waiters) >= self.max_queue_size:
            raise QueueFullError(
                f"Очередь генерации переполнена ({self.max_queue_size}). Попробуйте через несколько секунд."
            )

        loop = asyncio.get_running_loop()
        waiter = _Waiter(future=loop.create_future(), label=clean_label)
        self._waiters.append(waiter)
        return False, waiter

    def cancel_waiter(self, waiter: _Waiter) -> None:
        """Отменяет ожидание, пока вызывающий код ещё не принял слот."""
        if waiter.granted:
            # release() уже передал слот, но ожидающую задачу отменили до
            # возобновления await. Вернём слот ровно один раз.
            waiter.granted = False
            self.release()
            return
        try:
            self._waiters.remove(waiter)
        except ValueError:
            pass
        if not waiter.future.done():
            waiter.future.cancel()

    def release(self) -> None:
        """Освобождает слот GPU и передаёт его следующему живому запросу в очереди."""
        while self._waiters:
            nxt = self._waiters.popleft()
            if not nxt.future.done():
                self._active_task = nxt.label
                nxt.granted = True
                nxt.future.set_result(None)
                return
        self._active = max(0, self._active - 1)
        if self._active == 0:
            self._active_task = ""
