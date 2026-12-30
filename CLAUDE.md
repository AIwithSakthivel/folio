# Folio: context for Claude Code

Folio is Sakthi's private, self-hosted work journal. He uses it to capture wins, lessons and follow-ups as they happen, so they're on hand at appraisal time. It runs 24/7 on his Mac (LaunchAgent). It may move to Railway later, and he plans to open-source it in 2027.

## Stack and layout
- Python 3.10+, FastAPI, SQLite (WAL) with an FTS5 index. No ORM.
- Frontend: plain ES-module JS + CSS in `folio/static/`. **No build step, no framework.** Keep it that way.
- Fonts (Plus Jakarta Sans, Fraunces, Inter, JetBrains Mono, Noto Sans Tamil) and libraries (marked, DOMPurify) are vendored. The page must make **no third-party requests**.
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
- Themes, set via `data-theme` on `<html>` and stored in localStorage (`folio-theme`):
  - **Glow** (default): ambient blue light and a gradient greeting; `FOLIO_NAME` sets the name. It follows the system light/dark setting through `@media (prefers-color-scheme: light)`. In light mode the glow uses `multiply` blending, because `screen` turns colour white on a light background.
  - **Editorial**: the original navy/gold serif look; dark only. Its stored value is `dark`, not `editorial`.
  - **Light**: a warm parchment palette; ignores the system setting.
  - The sidebar theme button cycles Glow → Editorial → Light. The top-bar `#theme-toggle` switches between a light and a dark look.
- Glow typography: Plus Jakarta Sans (`--display`, headings and titles) · Inter (body) · JetBrains Mono (labels, tags, dates). Editorial and Light keep Fraunces headings.
- Tamil text falls back to Noto Sans Tamil in all themes. Its `unicode-range` means it only downloads when Tamil text is on the page. Tamil letters are taller than Latin, so check they aren't clipped when changing heading line heights.
- Glow theme rule: animate only `transform` and `opacity`. Never animate `filter: blur()`. Respect `prefers-reduced-motion`.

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
