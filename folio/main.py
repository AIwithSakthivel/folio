"""Folio web app: JSON API + a single-page UI served from /static."""

from __future__ import annotations

import asyncio
import hmac
import time
from datetime import date
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, field_validator
from starlette.middleware.sessions import SessionMiddleware

from . import __version__, llm
from .config import Settings, load_settings
from .db import ActionRuleError, Store, dumps

STATIC = Path(__file__).parent / "static"
MAX_CALENDAR_DAYS = 62  # two months


# ---------- request models ----------
def _check_date(v: str | None) -> str | None:
    return date.fromisoformat(v).isoformat() if v else v


class NoteIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    body: str = Field(default="", max_length=200_000)
    category: str = Field(default="work", max_length=40)
    note_date: str | None = None
    tags: list[str] = []
    pinned: bool = False

    @field_validator("note_date")
    @classmethod
    def _valid_date(cls, v):
        return _check_date(v)

    @field_validator("category")
    @classmethod
    def _valid_category(cls, v):
        return (v or "work").strip().lower()


class NotePatch(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    body: str | None = Field(default=None, max_length=200_000)
    category: str | None = Field(default=None, max_length=40)
    note_date: str | None = None
    tags: list[str] | None = None
    pinned: bool | None = None

    @field_validator("note_date")
    @classmethod
    def _valid_date(cls, v):
        return _check_date(v)

    @field_validator("category")
    @classmethod
    def _valid_category(cls, v):
        return v.strip().lower() if v else v


class ActionIn(BaseModel):
    text: str = Field(min_length=1, max_length=500)
    due: str | None = None

    @field_validator("due")
    @classmethod
    def _valid_due(cls, v):
        return _check_date(v)


class ActionsIn(BaseModel):
    items: list[ActionIn]
    source: str = "manual"


class ActionPatch(BaseModel):
    text: str | None = Field(default=None, max_length=500)
    due: str | None = None
    due_reason: str | None = None  # length is checked with the other due-date rules, in db.py
    done: bool | None = None
    today: str | None = None  # the client's local date

    @field_validator("due", "today")
    @classmethod
    def _valid_dates(cls, v):
        return _check_date(v)


class LoginIn(BaseModel):
    password: str


class SummaryIn(BaseModel):
    style: str = "appraisal"
    focus: str | None = Field(default=None, max_length=500)
    q: str | None = None
    category: str | None = None
    tag: str | None = None
    date_from: str | None = None
    date_to: str | None = None


class SaveSummaryIn(BaseModel):
    title: str
    body: str
    tags: list[str] = ["ai-summary"]


# ---------- app factory ----------
def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or load_settings()
    store = Store(settings.db_path)
    app = FastAPI(title="Folio", version=__version__, docs_url="/api/docs", redoc_url=None)
    app.state.settings, app.state.store = settings, store

    app.add_middleware(
        SessionMiddleware,
        secret_key=settings.secret_key,
        session_cookie="folio_session",
        max_age=settings.session_days * 86400,
        same_site="lax",
        https_only=settings.secure_cookies,
    )

    failures: dict[str, list[float]] = {}

    def require_auth(request: Request) -> None:
        if settings.auth_enabled and not request.session.get("ok"):
            raise HTTPException(401, "Not signed in")

    auth = [Depends(require_auth)]

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        resp: Response = await call_next(request)
        resp.headers.setdefault("X-Content-Type-Options", "nosniff")
        resp.headers.setdefault("X-Frame-Options", "DENY")
        resp.headers.setdefault("Referrer-Policy", "same-origin")
        return resp

    # ----- auth -----
    @app.get("/api/me")
    def me(request: Request) -> dict[str, Any]:
        return {
            "auth_enabled": settings.auth_enabled,
            "signed_in": (not settings.auth_enabled) or bool(request.session.get("ok")),
            "ai_enabled": settings.llm_enabled,
            "ai_provider": settings.llm_provider if settings.llm_enabled else None,
            "ai_model": settings.llm_model if settings.llm_enabled else None,
            "version": __version__,
            # the name is only revealed after sign-in
            "owner_name": settings.owner_name if (not settings.auth_enabled or request.session.get("ok")) else None,
        }

    @app.post("/api/login")
    async def login(body: LoginIn, request: Request) -> dict[str, bool]:
        if not settings.auth_enabled:
            return {"ok": True}
        ip = request.client.host if request.client else "?"
        recent = [t for t in failures.get(ip, []) if time.time() - t < 900]
        if len(recent) >= 8:
            raise HTTPException(429, "Too many attempts. Try again in 15 minutes.")
        if not hmac.compare_digest(body.password.encode(), settings.password.encode()):  # type: ignore[union-attr]
            failures[ip] = [*recent, time.time()]
            await asyncio.sleep(0.6)
            raise HTTPException(401, "Wrong password")
        failures.pop(ip, None)
        request.session["ok"] = True
        return {"ok": True}

    @app.post("/api/logout")
    def logout(request: Request) -> dict[str, bool]:
        request.session.clear()
        return {"ok": True}

    # ----- notes -----
    @app.get("/api/notes", dependencies=auth)
    def list_notes(
        q: str | None = None,
        category: str | None = None,
        tag: str | None = None,
        date_from: str | None = None,
        date_to: str | None = None,
        limit: int = 200,
    ):
        return store.list_notes(q, category, tag, date_from, date_to, min(limit, 1000))

    @app.post("/api/notes", dependencies=auth, status_code=201)
    def create_note(note: NoteIn):
        return store.create_note(note.model_dump())

    @app.get("/api/notes/{note_id}", dependencies=auth)
    def get_note(note_id: int, today: date | None = None):
        return store.get_note(note_id, _day(today)) or _404()

    @app.patch("/api/notes/{note_id}", dependencies=auth)
    def update_note(note_id: int, patch: NotePatch):
        return store.update_note(note_id, patch.model_dump(exclude_unset=True)) or _404()

    @app.delete("/api/notes/{note_id}", dependencies=auth)
    def delete_note(note_id: int):
        return {"ok": store.delete_note(note_id) or _404()}

    @app.get("/api/meta", dependencies=auth)
    def meta(today: date | None = None):
        return {"tags": store.tags(), "categories": store.categories(), "stats": store.stats(_day(today))}

    # ----- action items -----
    @app.get("/api/actions", dependencies=auth)
    def list_actions(all: bool = False, today: date | None = None):
        return store.list_actions(only_open=not all, today=_day(today))

    @app.get("/api/actions/calendar", dependencies=auth)
    def actions_calendar(
        date_from: str = Query("", alias="from"), date_to: str = Query("", alias="to"), exclude: int | None = None
    ):
        try:
            start, end = date.fromisoformat(date_from), date.fromisoformat(date_to)
        except ValueError as e:
            raise HTTPException(400, "from and to must be dates (YYYY-MM-DD)") from e
        if start > end:
            raise HTTPException(400, "from must not be after to")
        if (end - start).days + 1 > MAX_CALENDAR_DAYS:
            raise HTTPException(400, f"The range can be at most {MAX_CALENDAR_DAYS} days")
        return {
            "busy_threshold": settings.busy_day,
            "days": store.calendar(start.isoformat(), end.isoformat(), exclude),
        }

    @app.post("/api/notes/{note_id}/actions", dependencies=auth, status_code=201)
    def add_actions(note_id: int, body: ActionsIn, today: date | None = None):
        if not store.get_note(note_id):
            _404()
        source = "ai" if body.source == "ai" else "manual"
        try:
            return store.add_actions(note_id, [i.model_dump() for i in body.items], source, _day(today))
        except ActionRuleError as e:
            raise HTTPException(e.status, str(e)) from e

    @app.patch("/api/actions/{action_id}", dependencies=auth)
    def update_action(action_id: int, patch: ActionPatch):
        try:
            return store.update_action(action_id, patch.model_dump(exclude_unset=True)) or _404()
        except ActionRuleError as e:
            raise HTTPException(e.status, str(e)) from e

    @app.get("/api/actions/{action_id}/history", dependencies=auth)
    def action_history(action_id: int):
        history = store.action_history(action_id)
        return _404() if history is None else history

    @app.delete("/api/actions/{action_id}", dependencies=auth)
    def delete_action(action_id: int):
        return {"ok": store.delete_action(action_id) or _404()}

    # ----- AI -----
    @app.post("/api/ai/summary", dependencies=auth)
    async def ai_summary(body: SummaryIn):
        notes = store.list_notes(body.q, body.category, body.tag, body.date_from, body.date_to, 500, full_body=True)
        notes.sort(key=lambda n: (n["note_date"], n["id"]), reverse=True)
        try:
            text = await llm.summarize(settings, notes, body.style, body.focus)
        except llm.LLMError as e:
            raise HTTPException(400, str(e)) from e
        return {"markdown": text, "note_count": len(notes)}

    @app.post("/api/ai/summary/save", dependencies=auth, status_code=201)
    def save_summary(body: SaveSummaryIn):
        return store.create_note({"title": body.title[:200], "body": body.body, "category": "reflection", "tags": body.tags})

    @app.post("/api/notes/{note_id}/ai/actions", dependencies=auth)
    async def ai_actions(note_id: int, today: date | None = None):
        note = store.get_note(note_id) or _404()
        try:
            items = await llm.extract_actions(settings, note)
        except llm.LLMError as e:
            raise HTTPException(400, str(e)) from e
        existing = {a["text"].lower() for a in note["actions"]}
        day = _day(today) or date.today().isoformat()
        for i in items:  # an old entry can suggest a date that has already gone by
            if i["due"] and i["due"] < day:
                i["due"] = None
        return [i for i in items if i["text"].lower() not in existing]

    # ----- backup -----
    @app.get("/api/export", dependencies=auth)
    def export():
        return Response(
            dumps(store.export_all()),
            media_type="application/json",
            headers={"Content-Disposition": f'attachment; filename="folio-export-{date.today()}.json"'},
        )

    @app.post("/api/import", dependencies=auth)
    async def import_(file: UploadFile):
        import json

        try:
            count = store.import_all(json.loads(await file.read()))
        except (ValueError, KeyError, TypeError) as e:
            raise HTTPException(400, f"Import failed: {e}") from e
        return {"imported": count}

    @app.get("/healthz")
    def health():
        return {"ok": True}

    # ----- UI -----
    app.mount("/static", StaticFiles(directory=STATIC), name="static")

    @app.get("/manifest.webmanifest")
    def manifest():
        return FileResponse(STATIC / "manifest.webmanifest", media_type="application/manifest+json")

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str):
        if path.startswith("api/"):
            return JSONResponse({"detail": "Not found"}, status_code=404)
        return FileResponse(STATIC / "index.html", headers={"Cache-Control": "no-cache"})

    return app


def _day(d: date | None) -> str | None:
    """The client's local date for the store, which falls back to the server's date."""
    return d.isoformat() if d else None


def _404():
    raise HTTPException(404, "Not found")


def run() -> None:
    """Console entry point: `folio` (honours HOST and PORT, which Railway sets)."""
    import os

    import uvicorn

    from .config import _flag, _load_dotenv

    _load_dotenv(Path.cwd() / ".env")
    host = os.environ.get("HOST", "127.0.0.1")
    exposed = host not in {"127.0.0.1", "localhost", "::1"}
    if exposed and not os.environ.get("FOLIO_PASSWORD") and not _flag("FOLIO_ALLOW_NO_PASSWORD"):
        raise SystemExit(
            f"Refusing to listen on {host} without FOLIO_PASSWORD — your journal would be public.\n"
            "Set FOLIO_PASSWORD (or FOLIO_ALLOW_NO_PASSWORD=1 if something else guards access)."
        )

    uvicorn.run(
        "folio.main:create_app",
        factory=True,
        host=host,
        port=int(os.environ.get("PORT", "8765")),
        proxy_headers=True,
        forwarded_allow_ips="*",
    )


if __name__ == "__main__":
    run()
