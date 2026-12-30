# Folio

**A private, self-hosted journal for the work worth remembering.**

You shipped a release in November. You learned three things the hard way. Six months later, appraisal season arrives, and none of it is written down. Folio fixes that: a quick place to capture wins, lessons and follow-ups as they happen, and an optional AI that turns a year of entries into a self-appraisal draft.

It is not a calendar and not a diary. It's one timeline of entries you can search, filter and distill.

![Folio](docs/screenshot-desktop.png)

## Features

- **Write freely, add structure when you want it.** Markdown entries. One click adds *Wins*, *Lessons learned*, *Impact*, *Challenges*, *Feedback* or *Next* sections. Starter templates for release retros, weekly reflections and learnings.
- **Shelves and tags.** File entries under work, personal, thoughts, learning or reflection (or your own shelf), then tag them freely.
- **Instant full-text search.** SQLite FTS5 with prefix matching, relevance ranking and highlighted snippets.
- **Date ranges.** Past week, month, quarter, year to date or a custom range. Click any day in the activity heatmap to jump to it.
- **Action items.** Follow-ups live inside entries, and one page groups them by past due, this week and later. The date picker shows how busy each day already is. A due date can move at most three times, each time with a reason, and an on-time streak shows how well you keep to them.
- **✦ AI (optional, bring your own model):**
  - *Distill*: turn whatever is in view into an appraisal draft, a weekly recap, or recurring lessons. The output cites the entries it used, and you can save it as a new entry.
  - *Suggest follow-ups*: pull action items out of an entry. You review them before anything is added.
- **Private by default.** One SQLite file. Optional password with signed session cookies. No telemetry. Fonts and libraries are bundled, so the page makes no third-party requests.
- **Works on a phone.** Responsive layout, and it can be installed to your home screen as a PWA.
- **Export / import** your whole journal as JSON.

Keyboard shortcuts: `N` new entry · `/` or `⌘K` search · `⌘S` save · `⌘E` switch between edit and preview · `Esc` close.

## Quick start

```bash
git clone https://github.com/<you>/folio && cd folio
python3 -m venv .venv && source .venv/bin/activate
pip install -e .
cp .env.example .env        # optional: edit settings
folio                        # → http://127.0.0.1:8765
```

Want sample data to look around? Run `FOLIO_DATA_DIR=./demo-data python scripts/seed_demo.py`, then `FOLIO_DATA_DIR=./demo-data folio`.

## Run it 24/7 on a Mac

```bash
./scripts/install-macos.sh            # installs a LaunchAgent: starts at login, restarts on crash
./scripts/install-macos.sh uninstall  # removes it (your data stays)
```

Logs go to `data/folio.log`. After you edit `.env`, re-run the script to apply the changes.

The Mac has to stay awake for the server to answer. Enable *System Settings → Battery/Energy → Prevent automatic sleeping when the display is off*.

**Reaching it from your phone:**
- **Easiest and private:** install [Tailscale](https://tailscale.com) on the Mac and the phone, set `HOST=0.0.0.0` and a `FOLIO_PASSWORD`, then open `http://<mac-tailscale-name>:8765`.
- **Same Wi-Fi only:** use the same settings with the Mac's LAN IP.

Folio refuses to listen on a non-local address without a password.

## Deploy to Railway

1. Push the repo to GitHub, then on Railway choose **New Project → Deploy from repo**. Railway builds the included `Dockerfile`.
2. **Add a Volume** mounted at `/data`. This is where the database lives. Without a volume, your notes are wiped on every redeploy.
3. Set these variables:
   ```
   FOLIO_PASSWORD=<something long>
   FOLIO_SECURE_COOKIES=1
   FOLIO_SECRET_KEY=<random 48+ chars>      # keeps you signed in across deploys
   ```
4. Generate a domain. `/healthz` is the health check.

To move your Mac data to Railway, use **Export** locally and **Import** on the deployed instance.

## AI configuration (optional)

Nothing is sent anywhere unless you configure a provider. Folio speaks two protocols:

| Provider | Settings |
|---|---|
| OpenAI | `FOLIO_LLM_PROVIDER=openai` · `FOLIO_LLM_MODEL=<model>` · `FOLIO_LLM_API_KEY=sk-…` |
| Anthropic (Claude) | `FOLIO_LLM_PROVIDER=anthropic` · `FOLIO_LLM_MODEL=<model>` · `FOLIO_LLM_API_KEY=…` |
| Ollama (fully local) | `FOLIO_LLM_PROVIDER=openai` · `FOLIO_LLM_BASE_URL=http://localhost:11434/v1` · `FOLIO_LLM_MODEL=llama3.1` |
| Any OpenAI-compatible gateway (vLLM, LM Studio, OpenRouter, LiteLLM, …) | `FOLIO_LLM_PROVIDER=openai` · `FOLIO_LLM_BASE_URL=…` · `FOLIO_LLM_MODEL=…` |

The prompts live in `folio/llm.py`. They are short and easy to tune.

## Architecture

```
folio/
  main.py      FastAPI app: JSON API + serves the single-page UI
  db.py        SQLite schema, FTS5 index, queries (one file: data/folio.db)
  llm.py       provider-agnostic chat call, summary + action-item prompts
  config.py    env / .env settings
  static/      index.html · styles.css · app.js (vanilla ES modules, no build step)
tests/         pytest API tests (LLM stubbed)
```

The API is documented at `/api/docs` while the app is running.

**Backups:** copy `data/folio.db` (SQLite in WAL mode: copy it while the app is stopped, or use `sqlite3 data/folio.db ".backup out.db"`), or use the Export link.

## Development

```bash
pip install -e ".[dev]"
pytest
```

## Roadmap ideas

- Semantic search with local embeddings (sqlite-vec)
- "On this day" resurfacing and a monthly review prompt
- Attach images and links to entries
- Markdown-folder sync (Obsidian-friendly)

## License

MIT
