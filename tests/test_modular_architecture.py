from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from backend.config import Settings
from backend.main import create_app
from backend.version import APP_VERSION


def test_story_engine_package_exports_and_image_prompt() -> None:
    import backend.story_engine as se
    from backend.story_engine import characters, json_utils, prompts, turns, wizard, world_state

    # Все публичные символы из __all__ доступны в корневом пакете
    for symbol in se.__all__:
        assert hasattr(se, symbol), f"Missing export: {symbol}"

    # Подмодули доступны напрямую
    assert json_utils._extract_json_object('```json\n{"a": 1}\n```') == {"a": 1}
    assert characters.relationship_label_for(80) == "Привязанность"
    assert turns.parse_story_user_segments('*смотрю* "Привет" (тише)') == [
        ("action", "смотрю"),
        ("speech", "Привет"),
        ("director", "тише"),
    ]
    assert world_state.append_story_summary("A", "B") == "A\nB"
    assert callable(wizard.enhance_story_setup)

    # Проверка относительного импорта ..services.image_gen внутри build_story_image_prompt
    img_prompt = prompts.build_story_image_prompt(
        chat={"title": "Test"},
        characters=[
            {
                "name": "Алина",
                "tag": "protagonist",
                "location_name": "Библиотека",
                "appearance": "brown eyes",
                "outfit": "navy coat",
            }
        ],
        world_graph={"clock": {"time_of_day": "evening", "weather": "rain"}},
        assistant_text="A quiet evening scene.",
        scene_focus="Candlelit library",
        style_preset="cinematic_book",
    )
    assert "Candlelit library" in img_prompt
    assert "navy coat" in img_prompt
    assert "cinematic book illustration" in img_prompt


def test_frontend_es_modules_served_with_version(tmp_path: Path) -> None:
    cfg = Settings(
        llm_backend="mock",
        db_path=tmp_path / "static_check.db",
        encrypt_data_at_rest=False,
    )
    app = create_app(app_settings=cfg)
    assert app.version == APP_VERSION

    with TestClient(app) as client:
        index_resp = client.get("/")
        assert index_resp.status_code == 200
        html = index_resp.text
        assert f"/static/js/main.js?v={APP_VERSION}" in html
        assert f"/static/changelog.js?v={APP_VERSION}" in html
        assert f"/static/app.js?v={APP_VERSION}" in html

        for asset in (
            "/static/app.js",
            "/static/changelog.js",
            "/static/js/main.js",
            "/static/js/ui/viewport.js",
            "/static/js/ui/markdown.js",
            "/static/js/ui/dialogs.js",
            "/static/js/ui/lightbox.js",
            "/static/js/ui/changelog_modal.js",
            "/static/js/ui/toast.js",
            "/static/js/ui/splash.js",
        ):
            r = client.get(asset)
            assert r.status_code == 200, f"Failed to serve {asset}: {r.status_code}"
