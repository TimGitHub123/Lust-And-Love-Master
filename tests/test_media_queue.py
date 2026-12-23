from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

from backend.queue_manager import GenerationQueue
from backend.services.image_gen import ImageGenManager
from backend.services.video_gen import VideoGenManager


@pytest.mark.parametrize("kind", ["image", "video"])
@pytest.mark.parametrize("after_handoff", [False, True])
@pytest.mark.parametrize("cancel_via", ["event", "task", "task_without_event"])
def test_cancel_waiting_media_job_returns_gpu_slot(
    tmp_path: Path, kind: str, after_handoff: bool, cancel_via: str
) -> None:
    async def run() -> None:
        queue = GenerationQueue(max_concurrent=1, max_queue_size=3)
        images = ImageGenManager(tmp_path, tmp_path / "data", gen_queue=queue)
        videos = VideoGenManager(images, tmp_path / "data")
        generate = images.generate_image if kind == "image" else videos.generate_video

        assert queue.enqueue("first") == (True, None)
        cancel_event = None if cancel_via == "task_without_event" else asyncio.Event()
        job = asyncio.create_task(
            generate("test", tmp_path / "unused", allow_when_disabled=True, cancel_event=cancel_event)
        )
        await asyncio.sleep(0)
        assert queue.stats()["queued"] == 1
        _, successor = queue.enqueue("next")
        assert successor is not None

        # A slot can be handed over before the cancelled task gets CPU time.
        if after_handoff:
            queue.release()
        if cancel_via == "event":
            cancel_event.set()
            with pytest.raises(RuntimeError, match="отменена"):
                await job
        else:
            job.cancel()
            with pytest.raises(asyncio.CancelledError):
                await job

        if not after_handoff:
            assert queue.position_of(successor) == 1
            assert not successor.future.done()
            queue.release()
        assert successor.future.done() and not successor.future.cancelled()
        assert queue.stats()["active"] == 1
        assert queue.stats()["queued"] == 0
        queue.release()
        assert queue.stats()["active"] == 0

    asyncio.run(run())
