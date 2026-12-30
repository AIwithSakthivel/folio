from __future__ import annotations

import pytest

from test_api import make_client  # noqa: F401  (fixture)

START = "2026-12-01"


def add(c, title, *items):
    nid = c.post("/api/notes", json={"title": title}).json()["id"]
    body = {"items": [{"text": t, "due": d} for t, d in items]}
    return c.post(f"/api/notes/{nid}/actions?today={START}", json=body).json()


def cal(c, a="2026-12-01", b="2026-12-31", **extra):
    return c.get("/api/actions/calendar", params={"from": a, "to": b, **extra})


def test_groups_open_items_by_day(make_client):  # noqa: F811
    c = make_client()
    rag = add(c, "RAG", ("one", "2026-12-20"), ("undated", None), ("finished", "2026-12-20"), ("next month", "2027-01-01"))
    two = add(c, "Retro", ("two", "2026-12-20"), ("first", "2026-12-01"), ("last", "2026-12-31"))
    c.patch(f"/api/actions/{rag[2]['id']}", json={"done": True})

    r = cal(c).json()
    assert r["busy_threshold"] == 4
    assert {d: [i["text"] for i in items] for d, items in r["days"].items()} == {
        "2026-12-01": ["first"], "2026-12-20": ["two", "one"], "2026-12-31": ["last"],
    }
    assert r["days"]["2026-12-20"][1] == {"id": rag[0]["id"], "text": "one", "note_title": "RAG"}

    left = cal(c, exclude=two[0]["id"]).json()["days"]
    assert [i["text"] for i in left["2026-12-20"]] == ["one"]


@pytest.mark.parametrize(
    "a, b, status",
    [
        ("2026-12-20", "2026-12-20", 200),
        ("2026-12-01", "2027-01-31", 200),  # 62 days
        ("2026-12-01", "2027-02-01", 400),  # 63 days
        ("2026-12-21", "2026-12-20", 400),
        ("soon", "2026-12-20", 400),
        ("2026-12-01", "2026-02-30", 400),
        ("", "2026-12-20", 400),
    ],
)
def test_range_is_validated(make_client, a, b, status):  # noqa: F811
    assert cal(make_client(), a, b).status_code == status


def test_range_is_required(make_client):  # noqa: F811
    assert make_client().get("/api/actions/calendar").status_code == 400


def test_needs_sign_in(make_client):  # noqa: F811
    assert cal(make_client(password="s3cret")).status_code == 401


def test_busy_threshold_from_env(make_client, monkeypatch):  # noqa: F811
    monkeypatch.setenv("FOLIO_BUSY_DAY", "2")
    assert cal(make_client()).json()["busy_threshold"] == 2
    monkeypatch.setenv("FOLIO_BUSY_DAY", "")  # left blank in .env
    assert cal(make_client()).json()["busy_threshold"] == 4
