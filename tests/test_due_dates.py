from __future__ import annotations

import json
import sqlite3

import pytest

from folio.db import Store
from test_api import make_client  # noqa: F401  (fixture)

WED = "2026-12-16"  # a Wednesday; that week's Sunday is 2026-12-20
START = "2026-12-01"  # "today" for set-up steps, before every date used below
WHY = "Customer moved the review"


@pytest.fixture
def c(make_client):  # noqa: F811
    return make_client()


def add(c, text="Do it", due=None):
    nid = c.post("/api/notes", json={"title": "Retro"}).json()["id"]
    return c.post(f"/api/notes/{nid}/actions?today={START}", json={"items": [{"text": text, "due": due}]}).json()[0]


def patch(c, a, **body):
    return c.patch(f"/api/actions/{a['id']}", json={"today": START, **body})


def finish(c, a, day):
    return patch(c, a, done=True, today=day).json()


def stats(c, today=WED):
    return c.get("/api/meta", params={"today": today}).json()["stats"]


# ---------- Part A: due-date rules ----------
def test_first_due_date_is_free(c):
    a = add(c)
    r = patch(c, a, due="2026-12-20")
    assert r.status_code == 200
    a = r.json()
    assert (a["due"], a["original_due"], a["due_changes"], a["changes_left"], a["locked"]) == ("2026-12-20", "2026-12-20", 0, 3, False)
    assert c.get(f"/api/actions/{a['id']}/history").json() == []


def test_due_date_at_creation_is_free(c):
    a = add(c, due="2026-12-20")
    assert (a["original_due"], a["due_changes"]) == ("2026-12-20", 0)


@pytest.mark.parametrize("reason", [None, "", "too short", "  short    ", "x" * 501])
def test_change_needs_a_proper_reason(c, reason):
    a = add(c, due="2026-12-20")
    assert patch(c, a, due="2026-12-27", due_reason=reason).status_code == 400
    assert patch(c, a, due="2026-12-27").status_code == 400
    assert c.get("/api/actions").json()[0]["due"] == "2026-12-20"


def test_three_changes_then_locked(c):
    a = add(c, due="2026-12-20")
    for i, day in enumerate(["2026-12-21", "2026-12-22", "2026-12-23"], 1):
        r = patch(c, a, due=day, due_reason=f"  {WHY} {i} ")
        assert r.status_code == 200 and r.json()["changes_left"] == 3 - i
    assert r.json()["locked"] is True and r.json()["original_due"] == "2026-12-20"

    for body in ({"due_reason": WHY}, {}):  # locked wins over a missing reason
        r = patch(c, a, due="2026-12-24", **body)
        assert r.status_code == 409 and r.json()["detail"] == "Due date is locked after 3 changes."

    h = c.get(f"/api/actions/{a['id']}/history").json()
    assert [(x["old_due"], x["new_due"], x["reason"]) for x in h] == [
        ("2026-12-20", "2026-12-21", f"{WHY} 1"),
        ("2026-12-21", "2026-12-22", f"{WHY} 2"),
        ("2026-12-22", "2026-12-23", f"{WHY} 3"),
    ]
    # text and done stay editable
    assert patch(c, a, text="New text", done=True).status_code == 200
    assert patch(c, a, done=False).json()["done_on"] is None


def test_cannot_clear_or_repeat_a_due_date(c):
    a = add(c, due="2026-12-20")
    for due in (None, "", "2026-12-20", "20261220"):
        assert patch(c, a, due=due, due_reason=WHY).status_code == 400
    assert patch(c, a, due="nope", due_reason=WHY).status_code == 422
    now = c.get("/api/actions").json()[0]
    assert (now["due"], now["due_changes"]) == ("2026-12-20", 0)


def test_past_due_dates_are_refused(c):
    a = add(c)
    r = patch(c, a, due="2026-12-15", today=WED)
    assert r.status_code == 400 and r.json()["detail"] == "Pick today or a later date."
    assert patch(c, a, due=WED, today=WED).status_code == 200
    assert patch(c, a, due="2026-12-15", due_reason=WHY, today=WED).status_code == 400

    url = f"/api/notes/{a['note_id']}/actions?today={WED}"
    both = {"items": [{"text": "fine", "due": WED}, {"text": "past", "due": "2026-12-15"}]}
    assert c.post(url, json=both).status_code == 400
    assert len(c.get("/api/actions").json()) == 1  # nothing half-added
    # an item that is already past due can still be edited and finished
    assert patch(c, a, text="New", done=True, today="2026-12-25").status_code == 200


def test_history_of_unknown_action_is_404(c):
    assert c.get("/api/actions/99/history").status_code == 404


# ---------- Part B: buckets ----------
def test_buckets(c):
    for text, due in [("past", "2026-12-15"), ("today", WED), ("sunday", "2026-12-20"), ("monday", "2026-12-21"), ("none", None), ("done", "2026-12-15")]:
        a = add(c, text, due)
    finish(c, a, WED)
    got = {x["text"]: x["bucket"] for x in c.get("/api/actions", params={"all": True, "today": WED}).json()}
    assert got == {"past": "past_due", "today": "this_week", "sunday": "this_week", "monday": "future", "none": "no_date", "done": "completed"}
    on_sunday = {x["text"]: x["bucket"] for x in c.get("/api/actions", params={"today": "2026-12-20"}).json()}
    assert on_sunday["sunday"] == "this_week" and on_sunday["monday"] == "future"


def test_sorted_by_due_then_newest(c):
    for text, due in [("b-old", "2026-12-18"), ("b-new", "2026-12-18"), ("a", "2026-12-17"), ("none", None)]:
        add(c, text, due)
    assert [x["text"] for x in c.get("/api/actions", params={"today": WED}).json()] == ["a", "b-new", "b-old", "none"]


# ---------- Part C: on-time streak ----------
def test_streak_counts_on_time_items(c):
    for day in ("2026-12-10", "2026-12-11", "2026-12-12"):
        finish(c, add(c, due="2026-12-12"), day)
    finish(c, add(c), "2026-12-13")  # no due date: ignored
    assert (stats(c)["ontime_streak"], stats(c)["missed_this_month"]) == (3, 0)


def test_late_item_resets_streak(c):
    finish(c, add(c, due="2026-12-10"), "2026-12-10")
    finish(c, add(c, due="2026-12-10"), "2026-12-11")
    assert (stats(c)["ontime_streak"], stats(c)["missed_this_month"]) == (0, 1)
    finish(c, add(c, due="2026-12-12"), "2026-12-12")
    assert stats(c)["ontime_streak"] == 1


def test_open_past_due_breaks_streak_until_rescheduled(c):
    finish(c, add(c, due="2026-12-10"), "2026-12-10")
    a = add(c, due="2026-12-14")
    assert stats(c, "2026-12-14")["ontime_streak"] == 1  # still due today
    assert (stats(c)["ontime_streak"], stats(c)["missed_this_month"]) == (0, 1)
    patch(c, a, due="2026-12-18", due_reason=WHY)
    assert (stats(c)["ontime_streak"], stats(c)["missed_this_month"]) == (1, 0)


def test_locked_past_due_stays_missed(c):
    finish(c, add(c, due="2026-12-09"), "2026-12-09")
    a = add(c, due="2026-12-10")
    for day in ("2026-12-11", "2026-12-12", "2026-12-14"):
        patch(c, a, due=day, due_reason=WHY)
    assert stats(c)["ontime_streak"] == 0
    assert patch(c, a, due="2026-12-30", due_reason=WHY).status_code == 409
    finish(c, a, WED)  # completing it late is still a miss
    assert (stats(c)["ontime_streak"], stats(c)["missed_this_month"]) == (0, 1)


def test_done_on_uses_the_clients_date(c):
    a = finish(c, add(c, due=WED), WED)
    assert a["done_on"] == WED
    assert finish(c, a, "2026-12-25")["done_on"] == WED  # already done: unchanged


# ---------- storage ----------
V1_SCHEMA = """
CREATE TABLE notes (id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL, body TEXT NOT NULL DEFAULT '',
  category TEXT NOT NULL DEFAULT 'work', note_date TEXT NOT NULL, pinned INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
CREATE TABLE actions (id INTEGER PRIMARY KEY AUTOINCREMENT, note_id INTEGER REFERENCES notes(id) ON DELETE CASCADE,
  text TEXT NOT NULL, due TEXT, done INTEGER NOT NULL DEFAULT 0, source TEXT NOT NULL DEFAULT 'manual',
  created_at TEXT NOT NULL, done_at TEXT);
INSERT INTO notes VALUES (1, 'Old', 'body', 'work', '2026-12-01', 0, 'x', 'x');
INSERT INTO actions VALUES (1, 1, 'open', '2026-12-20', 0, 'ai', 'x', NULL);
INSERT INTO actions VALUES (2, 1, 'done', NULL, 1, 'manual', 'x', '2026-12-05T10:00:00+00:00');
"""


def test_migrates_a_v1_database(tmp_path, make_client):  # noqa: F811
    db = sqlite3.connect(tmp_path / "folio.db")
    db.executescript(V1_SCHEMA)
    db.close()
    c = make_client()
    Store(tmp_path / "folio.db")  # running it again is harmless
    open_, done = c.get("/api/actions", params={"all": True}).json()
    assert (open_["text"], open_["original_due"], open_["due_changes"], open_["source"]) == ("open", "2026-12-20", 0, "ai")
    assert (done["text"], done["original_due"], done["done_on"]) == ("done", None, "2026-12-05")
    assert c.get("/api/notes/1").json()["body"] == "body"
    assert patch(c, open_, due="2026-12-22", due_reason=WHY).status_code == 200
    assert len(c.get("/api/actions/1/history").json()) == 1


def reimport(make_client, folder, payload):  # noqa: F811
    folder.mkdir()
    c = make_client(data_dir=folder)
    r = c.post("/api/import", files={"file": ("e.json", json.dumps(payload), "application/json")})
    return c, r


def test_export_v2_keeps_history(c, make_client, tmp_path):  # noqa: F811
    a = add(c, due="2026-12-10")
    patch(c, a, due="2026-12-12", due_reason=WHY)
    finish(c, a, "2026-12-11")
    dump = c.get("/api/export").json()
    assert dump["version"] == 2
    add(c, "shift ids")
    c2, r = reimport(make_client, tmp_path / "v2", dump)
    assert r.json() == {"imported": 1}
    b = c2.get("/api/actions", params={"all": True}).json()[0]
    keep = ("text", "due", "original_due", "due_changes", "done", "done_on", "done_at", "source", "created_at")
    before = c.get("/api/actions", params={"all": True}).json()
    before = next(x for x in before if x["id"] == a["id"])
    assert {k: b[k] for k in keep} == {k: before[k] for k in keep}
    h = c2.get(f"/api/actions/{b['id']}/history").json()
    assert [(x["old_due"], x["new_due"], x["reason"]) for x in h] == [("2026-12-10", "2026-12-12", WHY)]


def test_import_accepts_v1_and_rejects_bad_files(make_client, tmp_path):  # noqa: F811
    v1 = {
        "format": "folio-export", "version": 1,
        "notes": [{"id": 7, "title": "Old", "body": "", "category": "work", "note_date": "2026-12-01", "pinned": 0, "tags": []}],
        "actions": [
            {"id": 3, "note_id": 7, "text": "open", "due": "2026-12-20", "done": 0, "source": "manual", "created_at": "x", "done_at": None},
            {"id": 4, "note_id": 7, "text": "done", "due": None, "done": 1, "source": "ai", "created_at": "x", "done_at": "2026-12-05T10:00:00+00:00"},
        ],
    }
    c, r = reimport(make_client, tmp_path / "v1", v1)
    assert r.json() == {"imported": 1}
    open_, done = c.get("/api/actions", params={"all": True}).json()
    assert (open_["original_due"], open_["due_changes"], done["done_on"]) == ("2026-12-20", 0, "2026-12-05")

    v1["actions"][0]["due"] = "soon"
    c, r = reimport(make_client, tmp_path / "bad", v1)
    assert r.status_code == 400 and c.get("/api/notes").json() == []  # nothing half-imported
    _, r = reimport(make_client, tmp_path / "new", {**v1, "version": 3})
    assert r.status_code == 400
