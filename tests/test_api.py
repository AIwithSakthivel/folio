from __future__ import annotations

import dataclasses

import pytest
from fastapi.testclient import TestClient

from folio import llm
from folio.config import load_settings
from folio.main import create_app


@pytest.fixture
def make_client(tmp_path, monkeypatch):
    monkeypatch.setenv("FOLIO_DATA_DIR", str(tmp_path))
    for k in ("FOLIO_PASSWORD", "FOLIO_LLM_PROVIDER", "FOLIO_LLM_MODEL"):
        monkeypatch.delenv(k, raising=False)

    def _make(**overrides):
        settings = dataclasses.replace(load_settings(), **overrides)
        return TestClient(create_app(settings))

    return _make


def test_crud_search_and_filters(make_client):
    c = make_client()
    r = c.post("/api/notes", json={"title": "November release", "body": "## Wins\nShipped schema caching", "tags": ["Release", "#q4"], "note_date": "2026-11-28"})
    assert r.status_code == 201
    n = r.json()
    assert n["tags"] == ["q4", "release"]

    c.post("/api/notes", json={"title": "Weekend", "body": "coconut groves", "category": "personal", "note_date": "2026-10-01"})

    assert [x["title"] for x in c.get("/api/notes", params={"q": "cach"}).json()] == ["November release"]
    assert len(c.get("/api/notes", params={"category": "personal"}).json()) == 1
    assert len(c.get("/api/notes", params={"tag": "release"}).json()) == 1
    assert len(c.get("/api/notes", params={"date_from": "2026-11-01"}).json()) == 1
    assert c.get("/api/notes", params={"q": '"); DROP'}).status_code == 200  # FTS input is sanitised

    r = c.patch(f"/api/notes/{n['id']}", json={"body": "now about latency", "tags": ["perf"]})
    assert r.json()["tags"] == ["perf"]
    assert c.get("/api/notes", params={"q": "caching"}).json() == []
    assert len(c.get("/api/notes", params={"q": "latency"}).json()) == 1

    meta = c.get("/api/meta").json()
    assert meta["stats"]["total_notes"] == 2

    assert c.delete(f"/api/notes/{n['id']}").status_code == 200
    assert c.get(f"/api/notes/{n['id']}").status_code == 404
    assert c.post("/api/notes", json={"title": "x", "note_date": "nope"}).status_code == 422


def test_actions_and_export_import(make_client, tmp_path):
    c = make_client()
    nid = c.post("/api/notes", json={"title": "Retro"}).json()["id"]
    items = c.post(f"/api/notes/{nid}/actions?today=2026-12-01", json={"items": [{"text": "Write wiki"}, {"text": "Ping DBA", "due": "2026-12-20"}]}).json()
    assert len(items) == 2
    c.patch(f"/api/actions/{items[0]['id']}", json={"done": True})
    assert [a["text"] for a in c.get("/api/actions").json()] == ["Ping DBA"]
    assert len(c.get("/api/actions", params={"all": True}).json()) == 2

    dump = c.get("/api/export").content
    other = tmp_path / "other"
    other.mkdir()
    c2 = make_client(data_dir=other)
    r = c2.post("/api/import", files={"file": ("e.json", dump, "application/json")})
    assert r.json()["imported"] == 1
    assert c2.get("/api/meta").json()["stats"]["open_actions"] == 1


def test_password_gate(make_client):
    c = make_client(password="s3cret")
    assert c.get("/api/me").json()["signed_in"] is False
    assert c.get("/api/notes").status_code == 401
    assert c.post("/api/login", json={"password": "nope"}).status_code == 401
    assert c.post("/api/login", json={"password": "s3cret"}).status_code == 200
    assert c.get("/api/notes").status_code == 200
    c.post("/api/logout")
    assert c.get("/api/notes").status_code == 401


def test_ai_disabled_gives_clear_error(make_client):
    c = make_client()
    nid = c.post("/api/notes", json={"title": "x", "body": "y"}).json()["id"]
    r = c.post(f"/api/notes/{nid}/ai/actions")
    assert r.status_code == 400 and "not configured" in r.json()["detail"]


def test_ai_summary_and_actions_with_stub(make_client, monkeypatch):
    c = make_client(llm_provider="openai", llm_model="stub")
    calls = []

    async def fake_complete(settings, prompt, max_tokens=1800):
        calls.append(prompt)
        if "JSON array" in prompt:
            return 'Sure!\n```json\n[{"text": "Share caching design", "due": "2026-12-20"}, {"text": "bad", "due": "soon"}, 5]\n```'
        return "## Highlights\n- Shipped"

    monkeypatch.setattr(llm, "complete", fake_complete)
    nid = c.post("/api/notes", json={"title": "Release", "body": "Need to share caching design", "note_date": "2026-11-28"}).json()["id"]

    r = c.post("/api/ai/summary", json={"style": "appraisal", "date_from": "2026-11-01"})
    assert r.status_code == 200 and r.json()["note_count"] == 1
    assert "2026-11-28 — Release" in calls[0]

    items = c.post(f"/api/notes/{nid}/ai/actions?today=2026-12-20").json()
    assert items == [{"text": "Share caching design", "due": "2026-12-20"}, {"text": "bad", "due": None}]
    items = c.post(f"/api/notes/{nid}/ai/actions?today=2026-12-21").json()
    assert items[0]["due"] is None  # already past


def test_parse_action_items_tolerates_noise():
    assert llm.parse_action_items("no json here") == []
    assert llm.parse_action_items('["Do it"]') == [{"text": "Do it", "due": None}]
