# Folio: context for Claude Code

Folio is Sakthi's private, self-hosted work journal. He uses it to capture wins, lessons and follow-ups as they happen, so they're on hand at appraisal time. It runs 24/7 on his Mac (LaunchAgent). It may move to Railway later, and he plans to open-source it in 2027.

## Stack and layout
- Python 3.10+, FastAPI, SQLite (WAL) with an FTS5 index. No ORM.
- Frontend: plain ES-module JS + CSS in `folio/static/`. **No build step, no framework.** Keep it that way.
- Fonts (Plus Jakarta Sans, Inter, JetBrains Mono, Noto Sans Tamil) and libraries (marked, DOMPurify) are vendored. The page must make **no third-party requests**.
- `folio/main.py`: app factory `create_app(settings)` and the API. `folio/db.py`: schema and queries. `folio/llm.py`: provider-agnostic LLM calls. `folio/config.py`: env/.env settings.

## Commands
- Run: `folio` (or `FOLIO_DATA_DIR=./demo-data folio`). Default address: http://127.0.0.1:8765
- Tests: `pytest` (LLM calls are stubbed in the tests)
- Sample data: `FOLIO_DATA_DIR=./demo-data python scripts/seed_demo.py`
- Mac service: `./scripts/install-macos.sh` (run it again after changing `.env`). The service serves `folio/static/` straight from this folder, so CSS/JS edits are live on the next refresh.

## Decisions already made
- Notes are free Markdown, with optional section buttons (Wins, Lessons learned, Impact, Challenges, Feedback, Next) and templates.
- Shelves (categories): work, personal, thoughts, learning, reflection, plus any custom shelf. Tags are free-form and normalised to lowercase.
- Auth: a single password (`FOLIO_PASSWORD`) with a signed session cookie. The server refuses to listen on a non-local host without one.
- AI is optional and bring-your-own (`FOLIO_LLM_PROVIDER` = openai-compatible | anthropic). AI features:
  - summaries in three styles: appraisal, weekly, lessons
  - action-item suggestions that the user reviews before anything is saved
- One theme, **Glow**: ambient blue light and a gradient greeting; `FOLIO_NAME` sets the name. The older Editorial and Light themes were removed in v1.1.0. `data-theme="glow"` stays fixed on `<html>` because the CSS selectors use it.
- Appearance: `data-appearance="light|dark"` on `<html>`, set by an inline script in `index.html` before first paint. It follows the system unless `#theme-toggle` stores an override in localStorage (`folio-appearance`); "Match system" clears it. The palette in `:root` is dark; light rules use `html[data-appearance="light"]`. In light mode the glow uses `multiply` blending, because `screen` turns colour white on a light background.
- Typography: Plus Jakarta Sans (`--display`, headings and titles) · Inter (body) · JetBrains Mono (labels, tags, dates).
- Tamil text falls back to Noto Sans Tamil. Its `unicode-range` means it only downloads when Tamil text is on the page. Tamil letters are taller than Latin, so check they aren't clipped when changing heading line heights.
- Animate only `transform` and `opacity`. Never animate `filter: blur()`. Respect `prefers-reduced-motion`.
- Due dates on action items (enforced in `db.py`; the UI only mirrors the rules):
  - The first date is free. Each later change needs a 10–500 character reason, with at most 3 changes (then 409). A date can't be cleared once set, and can't be set before the user's today.
  - Dates are picked in one shared calendar component (`cal*` functions in `app.js`), never a native date input. It is used by the due chips and the add follow-up form. Counts come from `GET /api/actions/calendar` (open items, at most 62 days per request) and leave out the item being edited.
  - A day is busy at `FOLIO_BUSY_DAY` open tasks (default 4). This only warns; it never blocks saving.
  - Groups on the Action items page come from the `bucket` field. Weeks run Monday to Sunday.
- On-time streak: only items with a due date count, and only the current date matters. Computed on the fly, never stored.
- "Today" is always the browser's local date, sent as `today`. The server date is only a fallback.

## Data model (SQLite, `folio/db.py`)
- `notes`, `note_tags`, and `notes_fts` (full-text index, updated by `_reindex`).
- `actions`: `due`, `original_due` (first date ever set), `due_changes` (0–3), `done`, `done_at` (UTC timestamp), `done_on` (the user's local date), `source` (`manual` | `ai`).
- `action_due_changes`: one row per due-date change (`old_due`, `new_due`, `reason`, `changed_at`).
- Migrations: `Store._migrate` runs on every start and must stay safe to re-run. Add new `actions` columns to both `SCHEMA` and `ACTION_COLUMNS`.
- Export format is version 2. Import must keep accepting version 1.

## Releases and versioning
- Semantic versioning. The version lives in both `pyproject.toml` and `folio/__init__.py`; keep them in sync.
- Every user-visible change gets a line under `## [Unreleased]` in `CHANGELOG.md` (Added / Changed / Fixed).
- When CSS or JS changes, bump the `?v=` query string on `styles.css` and `app.js` in `index.html`, so browsers don't serve stale files.
- On release: move Unreleased to `## [x.y.z] - YYYY-MM-DD`, bump both version fields, and tag `vX.Y.Z`.

## Privacy rules
- Never commit `data/` or `.env`; both are in `.gitignore`.
- Work entries may hold employer-confidential details. For those, prefer a local model (Ollama) for the AI features.
- The repo is public. Demo data and screenshots must use fictional examples only.

## Backlog (agreed ideas, not started)
1. Reminders for follow-ups: a calendar `.ics` feed (preferred) and/or ntfy push
2. Semantic search with local embeddings (sqlite-vec)
3. Replace the seed data with clearly fictional examples, and maybe rename the project, since "Folio" is a crowded name
4. "On this day" resurfacing and a monthly review prompt
5. A two-week strip above the Action items groups, where clicking a day filters the list
