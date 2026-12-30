"""SQLite storage with FTS5 full-text search. One file, easy to back up."""

from __future__ import annotations

import json
import re
import sqlite3
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterator

SCHEMA = """
PRAGMA journal_mode = WAL;
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS notes (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    title       TEXT    NOT NULL,
    body        TEXT    NOT NULL DEFAULT '',
    category    TEXT    NOT NULL DEFAULT 'work',
    note_date   TEXT    NOT NULL,              -- the day the note is about (YYYY-MM-DD)
    pinned      INTEGER NOT NULL DEFAULT 0,
    created_at  TEXT    NOT NULL,
    updated_at  TEXT    NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_notes_date ON notes(note_date DESC);
CREATE INDEX IF NOT EXISTS idx_notes_category ON notes(category);

CREATE TABLE IF NOT EXISTS note_tags (
    note_id INTEGER NOT NULL REFERENCES notes(id) ON DELETE CASCADE,
    tag     TEXT    NOT NULL,
    PRIMARY KEY (note_id, tag)
);
CREATE INDEX IF NOT EXISTS idx_tags_tag ON note_tags(tag);

CREATE TABLE IF NOT EXISTS actions (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    note_id     INTEGER REFERENCES notes(id) ON DELETE CASCADE,
    text        TEXT    NOT NULL,
    due         TEXT,
    done        INTEGER NOT NULL DEFAULT 0,
    source      TEXT    NOT NULL DEFAULT 'manual',   -- 'manual' | 'ai'
    created_at  TEXT    NOT NULL,
    done_at     TEXT,
    original_due TEXT,                               -- the first due date ever set
    due_changes INTEGER NOT NULL DEFAULT 0,
    done_on     TEXT                                 -- the user's local date when it was completed
);
CREATE INDEX IF NOT EXISTS idx_actions_note ON actions(note_id);

CREATE TABLE IF NOT EXISTS action_due_changes (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    action_id   INTEGER NOT NULL REFERENCES actions(id) ON DELETE CASCADE,
    old_due     TEXT    NOT NULL,
    new_due     TEXT    NOT NULL,
    reason      TEXT    NOT NULL,
    changed_at  TEXT    NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_due_changes_action ON action_due_changes(action_id);

CREATE VIRTUAL TABLE IF NOT EXISTS notes_fts USING fts5(
    title, body, tags, tokenize = 'porter unicode61'
);
"""

# Columns added to `actions` after v1.0: older databases get them on startup.
ACTION_COLUMNS = {
    "original_due": "TEXT",
    "due_changes": "INTEGER NOT NULL DEFAULT 0",
    "done_on": "TEXT",
}

MAX_DUE_CHANGES = 3
REASON_MIN, REASON_MAX = 10, 500


class ActionRuleError(Exception):
    """A due-date rule was broken. `status` is the HTTP status to answer with."""

    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


TAG_RE = re.compile(r"[^a-z0-9\-_/.+]+")


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def normalize_tags(tags: list[str] | None) -> list[str]:
    out: list[str] = []
    for t in tags or []:
        t = TAG_RE.sub("-", t.strip().lower().lstrip("#")).strip("-")
        if t and t not in out:
            out.append(t[:40])
    return out[:20]


def fts_query(q: str) -> str | None:
    """Turn free user text into a safe FTS5 query: every word must match, prefix-matched."""
    words = re.findall(r"[\w\-']+", q, flags=re.UNICODE)
    words = [w.replace('"', "") for w in words if w.strip("-'")]
    if not words:
        return None
    return " AND ".join(f'"{w}"*' for w in words)


class Store:
    def __init__(self, path: Path):
        self.path = path
        with self.conn() as c:
            c.executescript(SCHEMA)
            self._migrate(c)

    @staticmethod
    def _migrate(c: sqlite3.Connection) -> None:
        """Bring a pre-1.1 database up to date. Safe to run on every start."""
        have = {r["name"] for r in c.execute("PRAGMA table_info(actions)")}
        for name, decl in ACTION_COLUMNS.items():
            if name not in have:
                c.execute(f"ALTER TABLE actions ADD COLUMN {name} {decl}")
        c.execute("UPDATE actions SET original_due = due WHERE original_due IS NULL AND due IS NOT NULL")
        c.execute("UPDATE actions SET done_on = substr(done_at, 1, 10) WHERE done = 1 AND done_on IS NULL")

    @contextmanager
    def conn(self) -> Iterator[sqlite3.Connection]:
        c = sqlite3.connect(self.path, timeout=10)
        c.row_factory = sqlite3.Row
        c.execute("PRAGMA foreign_keys = ON")
        try:
            yield c
            c.commit()
        except Exception:
            c.rollback()
            raise
        finally:
            c.close()

    # ---------- notes ----------
    def _tags_for(self, c: sqlite3.Connection, ids: list[int]) -> dict[int, list[str]]:
        if not ids:
            return {}
        marks = ",".join("?" * len(ids))
        rows = c.execute(
            f"SELECT note_id, tag FROM note_tags WHERE note_id IN ({marks}) ORDER BY tag", ids
        ).fetchall()
        out: dict[int, list[str]] = {i: [] for i in ids}
        for r in rows:
            out[r["note_id"]].append(r["tag"])
        return out

    def _action_counts(self, c: sqlite3.Connection, ids: list[int]) -> dict[int, tuple[int, int]]:
        if not ids:
            return {}
        marks = ",".join("?" * len(ids))
        rows = c.execute(
            f"SELECT note_id, COUNT(*) n, SUM(done) d FROM actions WHERE note_id IN ({marks}) GROUP BY note_id",
            ids,
        ).fetchall()
        return {r["note_id"]: (r["n"], r["d"] or 0) for r in rows}

    def _reindex(self, c: sqlite3.Connection, note_id: int) -> None:
        c.execute("DELETE FROM notes_fts WHERE rowid = ?", (note_id,))
        row = c.execute("SELECT title, body FROM notes WHERE id = ?", (note_id,)).fetchone()
        if row:
            tags = " ".join(self._tags_for(c, [note_id]).get(note_id, []))
            c.execute(
                "INSERT INTO notes_fts(rowid, title, body, tags) VALUES (?,?,?,?)",
                (note_id, row["title"], row["body"], tags),
            )

    def _set_tags(self, c: sqlite3.Connection, note_id: int, tags: list[str]) -> None:
        c.execute("DELETE FROM note_tags WHERE note_id = ?", (note_id,))
        c.executemany(
            "INSERT INTO note_tags(note_id, tag) VALUES (?, ?)", [(note_id, t) for t in normalize_tags(tags)]
        )

    def create_note(self, data: dict[str, Any]) -> dict[str, Any]:
        ts = now_iso()
        with self.conn() as c:
            cur = c.execute(
                "INSERT INTO notes(title, body, category, note_date, pinned, created_at, updated_at) "
                "VALUES (?,?,?,?,?,?,?)",
                (
                    data["title"],
                    data.get("body", ""),
                    data.get("category") or "work",
                    data.get("note_date") or date.today().isoformat(),
                    int(bool(data.get("pinned"))),
                    ts,
                    ts,
                ),
            )
            note_id = cur.lastrowid
            self._set_tags(c, note_id, data.get("tags", []))
            self._reindex(c, note_id)
        return self.get_note(note_id)  # type: ignore[return-value]

    def update_note(self, note_id: int, data: dict[str, Any]) -> dict[str, Any] | None:
        fields = {k: data[k] for k in ("title", "body", "category", "note_date", "pinned") if k in data and data[k] is not None}
        with self.conn() as c:
            if not c.execute("SELECT 1 FROM notes WHERE id = ?", (note_id,)).fetchone():
                return None
            if "pinned" in fields:
                fields["pinned"] = int(bool(fields["pinned"]))
            if fields:
                sets = ", ".join(f"{k} = ?" for k in fields)
                c.execute(
                    f"UPDATE notes SET {sets}, updated_at = ? WHERE id = ?",
                    [*fields.values(), now_iso(), note_id],
                )
            if data.get("tags") is not None:
                self._set_tags(c, note_id, data["tags"])
                c.execute("UPDATE notes SET updated_at = ? WHERE id = ?", (now_iso(), note_id))
            self._reindex(c, note_id)
        return self.get_note(note_id)

    def delete_note(self, note_id: int) -> bool:
        with self.conn() as c:
            cur = c.execute("DELETE FROM notes WHERE id = ?", (note_id,))
            c.execute("DELETE FROM notes_fts WHERE rowid = ?", (note_id,))
            return cur.rowcount > 0

    def get_note(self, note_id: int, today: str | None = None) -> dict[str, Any] | None:
        with self.conn() as c:
            row = c.execute("SELECT * FROM notes WHERE id = ?", (note_id,)).fetchone()
            if not row:
                return None
            note = dict(row)
            note["pinned"] = bool(note["pinned"])
            note["tags"] = self._tags_for(c, [note_id])[note_id]
            note["actions"] = [
                self._action_dict(r, today)
                for r in c.execute(
                    "SELECT * FROM actions WHERE note_id = ? ORDER BY done, id", (note_id,)
                ).fetchall()
            ]
            return note

    def list_notes(
        self,
        q: str | None = None,
        category: str | None = None,
        tag: str | None = None,
        date_from: str | None = None,
        date_to: str | None = None,
        limit: int = 200,
        full_body: bool = False,
    ) -> list[dict[str, Any]]:
        where, params = [], []
        select_extra, join = "NULL AS snippet", ""
        order = "n.pinned DESC, n.note_date DESC, n.id DESC"
        match = fts_query(q) if q else None
        if q and not match:
            return []
        if match:
            join = "JOIN notes_fts f ON f.rowid = n.id"
            where.append("notes_fts MATCH ?")
            params.append(match)
            select_extra = "snippet(notes_fts, 1, '\x02', '\x03', ' … ', 32) AS snippet"
            order = "bm25(notes_fts, 4.0, 1.0, 2.0), n.note_date DESC"
        if category:
            where.append("n.category = ?")
            params.append(category)
        if tag:
            where.append("n.id IN (SELECT note_id FROM note_tags WHERE tag = ?)")
            params.append(tag)
        if date_from:
            where.append("n.note_date >= ?")
            params.append(date_from)
        if date_to:
            where.append("n.note_date <= ?")
            params.append(date_to)
        sql = (
            f"SELECT n.*, {select_extra} FROM notes n {join} "
            f"{'WHERE ' + ' AND '.join(where) if where else ''} ORDER BY {order} LIMIT ?"
        )
        params.append(limit)
        with self.conn() as c:
            rows = [dict(r) for r in c.execute(sql, params).fetchall()]
            ids = [r["id"] for r in rows]
            tags = self._tags_for(c, ids)
            counts = self._action_counts(c, ids)
        for r in rows:
            r["pinned"] = bool(r["pinned"])
            r["tags"] = tags.get(r["id"], [])
            total, done = counts.get(r["id"], (0, 0))
            r["actions_total"], r["actions_done"] = total, done
            if not full_body:
                r["excerpt"] = _excerpt(r["body"])
                del r["body"]
        return rows

    def tags(self) -> list[dict[str, Any]]:
        with self.conn() as c:
            rows = c.execute(
                "SELECT tag, COUNT(*) AS count FROM note_tags GROUP BY tag ORDER BY count DESC, tag"
            ).fetchall()
        return [dict(r) for r in rows]

    def categories(self) -> list[dict[str, Any]]:
        with self.conn() as c:
            rows = c.execute(
                "SELECT category, COUNT(*) AS count FROM notes GROUP BY category ORDER BY count DESC"
            ).fetchall()
        return [dict(r) for r in rows]

    def stats(self, today: str | None = None) -> dict[str, Any]:
        with self.conn() as c:
            dated = c.execute(
                "SELECT id, due, done, done_on, done_at FROM actions WHERE due IS NOT NULL"
            ).fetchall()
            total = c.execute("SELECT COUNT(*) FROM notes").fetchone()[0]
            open_actions = c.execute("SELECT COUNT(*) FROM actions WHERE done = 0").fetchone()[0]
            days = [
                r[0]
                for r in c.execute(
                    "SELECT DISTINCT note_date FROM notes ORDER BY note_date DESC LIMIT 400"
                ).fetchall()
            ]
            heat = [
                dict(r)
                for r in c.execute(
                    "SELECT note_date AS day, COUNT(*) AS count FROM notes "
                    "WHERE note_date >= date('now', '-371 days') GROUP BY note_date"
                ).fetchall()
            ]
        return {
            "total_notes": total,
            "open_actions": open_actions,
            "week_streak": _week_streak(days),
            **_ontime_stats(dated, today or date.today().isoformat()),
            "heatmap": heat,
        }

    # ---------- actions ----------
    @staticmethod
    def _action_dict(r: sqlite3.Row, today: str | None = None) -> dict[str, Any]:
        d = dict(r)
        d["done"] = bool(d["done"])
        d["changes_left"] = max(0, MAX_DUE_CHANGES - d["due_changes"])
        d["locked"] = d["changes_left"] == 0
        d["bucket"] = _bucket(d["done"], d["due"], today or date.today().isoformat())
        return d

    def add_actions(self, note_id: int | None, items: list[dict[str, Any]], source: str = "manual", today: str | None = None) -> list[dict[str, Any]]:
        """Add actions to a note. Raises ActionRuleError if a due date is before `today`."""
        ts = now_iso()
        today = today or date.today().isoformat()
        for it in items:
            _refuse_past(it.get("due"), today)
        out = []
        with self.conn() as c:
            for it in items:
                text = (it.get("text") or "").strip()
                if not text:
                    continue
                cur = c.execute(
                    "INSERT INTO actions(note_id, text, due, original_due, source, created_at) VALUES (?,?,?,?,?,?)",
                    (note_id, text[:500], it.get("due") or None, it.get("due") or None, source, ts),
                )
                out.append(self._action_dict(c.execute("SELECT * FROM actions WHERE id = ?", (cur.lastrowid,)).fetchone(), today))
        return out

    def update_action(self, action_id: int, data: dict[str, Any]) -> dict[str, Any] | None:
        """Update text, done and due. Raises ActionRuleError if a due-date rule is broken.

        `today` in data is the user's local date; it is stored as `done_on` on completion.
        """
        today = data.get("today") or date.today().isoformat()
        with self.conn() as c:
            c.execute("BEGIN IMMEDIATE")  # two edits at once must not both use the last change
            row = c.execute("SELECT * FROM actions WHERE id = ?", (action_id,)).fetchone()
            if not row:
                return None
            due, original_due, changes = row["due"], row["original_due"], row["due_changes"]
            if "due" in data:
                new = data["due"] or None
                if due is None:  # the first date is free
                    _refuse_past(new, today)
                    due, original_due = new, original_due or new
                else:
                    reason = _check_due_change(due, new, changes, data.get("due_reason"), today)
                    c.execute(
                        "INSERT INTO action_due_changes(action_id, old_due, new_due, reason, changed_at) VALUES (?,?,?,?,?)",
                        (action_id, due, new, reason, now_iso()),
                    )
                    due, changes = new, changes + 1
            done = bool(row["done"]) if data.get("done") is None else data["done"]
            c.execute(
                "UPDATE actions SET text = ?, due = ?, original_due = ?, due_changes = ?, done = ?, done_at = ?, done_on = ? "
                "WHERE id = ?",
                (
                    (data.get("text") or row["text"]).strip(),
                    due,
                    original_due,
                    changes,
                    int(done),
                    (row["done_at"] or now_iso()) if done else None,
                    (row["done_on"] or today) if done else None,
                    action_id,
                ),
            )
            return self._action_dict(c.execute("SELECT * FROM actions WHERE id = ?", (action_id,)).fetchone(), today)

    def action_history(self, action_id: int) -> list[dict[str, Any]] | None:
        with self.conn() as c:
            if not c.execute("SELECT 1 FROM actions WHERE id = ?", (action_id,)).fetchone():
                return None
            rows = c.execute(
                "SELECT id, old_due, new_due, reason, changed_at FROM action_due_changes WHERE action_id = ? ORDER BY id",
                (action_id,),
            ).fetchall()
        return [dict(r) for r in rows]

    def delete_action(self, action_id: int) -> bool:
        with self.conn() as c:
            return c.execute("DELETE FROM actions WHERE id = ?", (action_id,)).rowcount > 0

    def list_actions(self, only_open: bool = True, today: str | None = None) -> list[dict[str, Any]]:
        sql = (
            "SELECT a.*, n.title AS note_title, n.note_date FROM actions a "
            "LEFT JOIN notes n ON n.id = a.note_id "
            + ("WHERE a.done = 0 " if only_open else "")
            + "ORDER BY a.done, COALESCE(a.due, '9999'), a.id DESC"
        )
        with self.conn() as c:
            return [self._action_dict(r, today) for r in c.execute(sql).fetchall()]

    def calendar(self, date_from: str, date_to: str, exclude: int | None = None) -> dict[str, list[dict[str, Any]]]:
        """Open actions due in the range, grouped by day. `exclude` leaves out the one being edited."""
        with self.conn() as c:
            rows = c.execute(
                "SELECT a.id, a.text, a.due, n.title AS note_title FROM actions a LEFT JOIN notes n ON n.id = a.note_id "
                "WHERE a.done = 0 AND a.due BETWEEN ? AND ? AND a.id IS NOT ? ORDER BY a.due, a.id DESC",
                (date_from, date_to, exclude),
            ).fetchall()
        days: dict[str, list[dict[str, Any]]] = {}
        for r in rows:
            days.setdefault(r["due"], []).append({"id": r["id"], "text": r["text"], "note_title": r["note_title"]})
        return days

    # ---------- backup ----------
    def export_all(self) -> dict[str, Any]:
        with self.conn() as c:
            notes = [dict(r) for r in c.execute("SELECT * FROM notes ORDER BY id").fetchall()]
            tags = self._tags_for(c, [n["id"] for n in notes])
            actions = [dict(r) for r in c.execute("SELECT * FROM actions ORDER BY id").fetchall()]
            changes = [dict(r) for r in c.execute("SELECT * FROM action_due_changes ORDER BY id").fetchall()]
        for n in notes:
            n["tags"] = tags.get(n["id"], [])
        return {
            "format": "folio-export",
            "version": 2,
            "exported_at": now_iso(),
            "notes": notes,
            "actions": actions,
            "action_due_changes": changes,
        }

    def import_all(self, payload: dict[str, Any]) -> int:
        """Append notes (and their actions) from a v1 or v2 export. Returns the number of notes imported."""
        if payload.get("format") != "folio-export":
            raise ValueError("Not a Folio export file")
        if payload.get("version", 1) not in (1, 2):
            raise ValueError("This export was made by a newer version of Folio")
        # read everything that can be malformed before writing anything
        history: dict[int, list[tuple[str, ...]]] = {}
        for h in payload.get("action_due_changes", []):
            history.setdefault(h["action_id"], []).append(
                (_iso_day(h["old_due"]), _iso_day(h["new_due"]), str(h["reason"]), str(h["changed_at"]))
            )
        actions = [(a, _imported_action(a)) for a in payload.get("actions", [])]

        id_map: dict[int, int] = {}
        for n in payload.get("notes", []):
            created = self.create_note(n)
            id_map[n["id"]] = created["id"]
        with self.conn() as c:
            for a, row in actions:
                if a.get("note_id") not in id_map:
                    continue
                cols = {"note_id": id_map[a["note_id"]], **row}
                cur = c.execute(
                    f"INSERT INTO actions({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})", list(cols.values())
                )
                c.executemany(
                    "INSERT INTO action_due_changes(action_id, old_due, new_due, reason, changed_at) VALUES (?,?,?,?,?)",
                    [(cur.lastrowid, *h) for h in history.get(a.get("id"), [])],
                )
        return len(id_map)


def _iso_day(v: str) -> str:
    return date.fromisoformat(v).isoformat()


def _imported_action(a: dict[str, Any]) -> dict[str, Any]:
    """Columns for an exported action. v1 files have no original_due, due_changes or done_on."""
    done = bool(a.get("done"))
    due = _iso_day(a["due"]) if a.get("due") else None
    done_at = (a.get("done_at") or now_iso()) if done else None
    return {
        "text": str(a["text"]).strip()[:500],
        "due": due,
        "original_due": _iso_day(a["original_due"]) if a.get("original_due") else due,
        "due_changes": min(max(int(a.get("due_changes") or 0), 0), MAX_DUE_CHANGES),
        "done": int(done),
        "done_at": done_at,
        "done_on": _iso_day(a.get("done_on") or done_at[:10]) if done_at else None,
        "source": "ai" if a.get("source") == "ai" else "manual",
        "created_at": a.get("created_at") or now_iso(),
    }


def _refuse_past(due: str | None, today: str) -> None:
    if due and due < today:
        raise ActionRuleError(400, "Pick today or a later date.")


def _check_due_change(old: str, new: str | None, changes: int, reason: str | None, today: str) -> str:
    """Apply the rules for changing an existing due date. Returns the trimmed reason."""
    if new is None:
        raise ActionRuleError(400, "A due date can't be removed once it is set.")
    if new == old:
        raise ActionRuleError(400, "That is already the due date.")
    if changes >= MAX_DUE_CHANGES:
        raise ActionRuleError(409, f"Due date is locked after {MAX_DUE_CHANGES} changes.")
    _refuse_past(new, today)
    reason = (reason or "").strip()
    if not REASON_MIN <= len(reason) <= REASON_MAX:
        raise ActionRuleError(400, f"Say why the date is changing ({REASON_MIN}–{REASON_MAX} characters).")
    return reason


def _bucket(done: bool, due: str | None, today: str) -> str:
    """Group for the Action items page. Weeks run Monday to Sunday."""
    if done:
        return "completed"
    if due is None:
        return "no_date"
    if due < today:
        return "past_due"
    t = date.fromisoformat(today)
    sunday = t + timedelta(days=6 - t.weekday())
    return "this_week" if due <= sunday.isoformat() else "future"


def _ontime_stats(rows: list[sqlite3.Row], today: str) -> dict[str, int]:
    """On-time streak and misses this month, from every action that has a due date.

    Done items resolve on `done_on`; open past-due items are misses that resolve on `due`.
    On the same day an open miss comes last, because it only becomes a miss when the day ends.
    """
    resolved = []
    for r in rows:
        if r["done"]:
            if r["done_on"]:
                resolved.append(((r["done_on"], 0, r["done_at"] or "", r["id"]), r["done_on"] <= r["due"]))
        elif r["due"] < today:
            resolved.append(((r["due"], 1, "", r["id"]), False))
    resolved.sort(reverse=True)
    streak = 0
    for _, on_time in resolved:
        if not on_time:
            break
        streak += 1
    missed = sum(1 for key, on_time in resolved if not on_time and key[0][:7] == today[:7])
    return {"ontime_streak": streak, "missed_this_month": missed}


def _excerpt(body: str, n: int = 220) -> str:
    """Plain-text preview: drop headings, list markers and emphasis; join lines with a middot."""
    lines = []
    for line in body.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        line = re.sub(r"^([-*+]|\d+\.|>)\s*", "", line)
        line = re.sub(r"[*_`]+|\[([^\]]*)\]\([^)]*\)", lambda m: m.group(1) or "", line).strip()
        if line:
            lines.append(line)
    text = " · ".join(lines)
    return text[:n].rstrip() + ("…" if len(text) > n else "")


def _week_streak(days: list[str]) -> int:
    """Consecutive ISO weeks (ending this week or last week) with at least one note."""
    if not days:
        return 0
    weeks = {date.fromisoformat(d).isocalendar()[:2] for d in days}
    today = date.today()
    cur = today.isocalendar()[:2]
    probe = today
    if cur not in weeks:  # allow the streak to continue if you haven't written yet this week
        probe = today - timedelta(days=7)
    streak = 0
    while probe.isocalendar()[:2] in weeks:
        streak += 1
        probe -= timedelta(days=7)
    return streak


def dumps(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False, indent=2)
