from __future__ import annotations

import asyncio

from backend.queue_manager import GenerationQueue


def test_cancel_after_handoff_passes_slot_to_next_waiter_once() -> None:
    async def run() -> None:
        queue = GenerationQueue(max_concurrent=1, max_queue_size=3)
        assert queue.enqueue("initial") == (True, None)
        _, abandoned = queue.enqueue("abandoned")
        _, next_waiter = queue.enqueue("next")
        _, last = queue.enqueue("last")
        assert abandoned and next_waiter and last

        # Both the grant and disconnect can arrive before the awaiting task resumes.
        queue.release()
        assert abandoned.future.done()
        queue.cancel_waiter(abandoned)
        queue.cancel_waiter(abandoned)
        assert next_waiter.future.done() and not next_waiter.future.cancelled()
        assert not last.future.done()
        assert queue.position_of(last) == 1
        assert queue.stats()["active_task"] == "next"
        queue.release()
        assert last.future.done()
        queue.release()
        assert queue.stats()["active"] == 0

    asyncio.run(run())


def test_task_cancelled_after_queue_release_returns_gpu_slot() -> None:
    async def run() -> None:
        queue = GenerationQueue()
        assert queue.enqueue() == (True, None)
        _, waiter = queue.enqueue()
        assert waiter is not None

        async def acquire() -> None:
            try:
                await waiter.future
            except asyncio.CancelledError:
                queue.cancel_waiter(waiter)
                raise

        task = asyncio.create_task(acquire())
        await asyncio.sleep(0)
        queue.release()
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        assert task.cancelled()
        assert queue.stats()["active"] == 0
        assert queue.stats()["queued"] == 0
        assert queue.enqueue() == (True, None)
        queue.release()

    asyncio.run(run())
