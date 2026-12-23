from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.config import Settings
from backend.main import create_app
from backend.routers.deps import SESSION_COOKIE


@pytest.fixture
def story(tmp_path: Path):
    app = create_app(Settings(llm_backend="mock", db_path=tmp_path / "story.db"))
    db = app.state.ctx.db
    user_id = db.create_user("editor@example.com", "password")["id"]
    chat_id = db.create_chat(user_id, "Мир", "", story_mode=True)["id"]
    client = TestClient(app)
    client.cookies.set(SESSION_COOKIE, db.create_session(user_id))
    try:
        yield client, db, chat_id, user_id
    finally:
        client.close()


def test_reading_graph_keeps_characters_with_place_names(story) -> None:
    client, db, cid, _ = story
    db.upsert_location(cid, name="Аврора")
    db.upsert_character(cid, name="Аврора", role="Капитан")
    db.upsert_character(cid, name="Парк Мин", role="Доктор")
    edge = db.upsert_character_edge(cid, source_name="Аврора", target_name="Парк Мин", weight=72)
    db.upsert_character(cid, name="Лена")
    db.upsert_character_edge(cid, source_name="Аврора", target_name="Лена")
    lena = next(ch for ch in db.list_characters(cid) if ch["name"] == "Лена")
    db.delete_character(cid, lena["id"])

    for _ in range(2):
        response = client.get(f"/api/chats/{cid}/world-graph")
        assert response.status_code == 200
        assert response.json()["character_edges"] == [edge]
        assert {ch["name"] for ch in db.list_characters(cid)} == {"Аврора", "Парк Мин"}


def test_edit_location_preserves_ids_and_renames_references(story) -> None:
    client, db, cid, user_id = story
    loc = db.upsert_location(cid, name="Арка", description="Старая", atmosphere="Туман")
    edge = db.upsert_location_edge(cid, from_location="Арка", to_location="Мост", travel_note="Пешком")
    db.upsert_character(cid, name="Алла", location_name="АРКА")
    db.upsert_structure(cid, name="Дом", location_name="арка")
    db.upsert_story_item(cid, name="Ключ", owner_type="location", owner_name="Арка")
    db.upsert_story_item(cid, name="Фонарик", owner_type="character", owner_name="Арка")
    db.add_story_episode(cid, summary="Прибытие", location_name="Арка")
    other = db.create_chat(user_id, "Другой мир", "", story_mode=True)["id"]
    db.upsert_location_edge(other, from_location="Арка", to_location="Мост")

    renamed = client.put(
        f"/api/chats/{cid}/locations/{loc['id']}",
        json={"name": "Ярмарка", "description": "", "atmosphere": "Праздник"},
    )
    assert renamed.status_code == 200
    assert renamed.json()["id"] == loc["id"]
    assert renamed.json()["description"] == ""
    assert renamed.json()["atmosphere"] == "Праздник"
    assert {row["name"] for row in db.list_locations(cid)} == {"Ярмарка", "Мост"}
    # The editor submits all edges again. The pair still has to be in canonical order.
    saved = db.upsert_location_edge(cid, from_location="Ярмарка", to_location="Мост")
    assert saved["id"] == edge["id"]
    assert saved["travel_note"] == "Пешком"
    assert len(db.list_location_edges(cid)) == 1
    assert db.list_characters(cid)[0]["location_name"] == "Ярмарка"
    assert db.list_structures(cid)[0]["location_name"] == "Ярмарка"
    assert db.list_story_episodes(cid)[0]["location_name"] == "Ярмарка"
    owners = {item["name"]: item["owner_name"] for item in db.list_story_items(cid)}
    assert owners == {"Ключ": "Ярмарка", "Фонарик": "Арка"}
    assert db.list_location_edges(other)[0]["from_location"] == "Арка"


def test_location_conflict_and_missing_id_leave_graph_intact(story) -> None:
    client, db, cid, user_id = story
    loc = db.upsert_location(cid, name="Маяк")
    edge = db.upsert_location_edge(cid, from_location="Маяк", to_location="Порт")
    url = f"/api/chats/{cid}/locations/{loc['id']}"
    assert client.put(url, json={"name": " ПОРТ "}).status_code == 409
    assert client.put(url, json={"name": "  "}).status_code == 400
    other = db.create_chat(user_id, "Другой мир", "", story_mode=True)["id"]
    assert client.put(f"/api/chats/{other}/locations/{loc['id']}", json={"name": "Зал"}).status_code == 404
    assert db.list_location_edges(cid) == [edge]
    assert db.list_locations(other) == []


def test_deleting_location_removes_routes_with_different_cyrillic_case(story) -> None:
    client, db, cid, _ = story
    db.upsert_location_edge(cid, from_location="Маяк", to_location="Порт")
    loc = db.upsert_location(cid, name="МАЯК")
    assert client.delete(f"/api/chats/{cid}/locations/{loc['id']}").status_code == 200
    assert db.list_location_edges(cid) == []
