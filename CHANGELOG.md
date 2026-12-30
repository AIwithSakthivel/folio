# Changelog

All notable changes to Folio are documented in this file.
Versioning follows [Semantic Versioning](https://semver.org/): `MAJOR.MINOR.PATCH` (e.g., `1.0.0` → `1.0.1` for patches/small additions, `1.1.0` for larger features, `2.0.0` for breaking changes).

## [Unreleased]

## [1.2.0] - 2026-12-30

### Added
- Due-date calendar shows how many tasks are already due each day, with quick-pick counts and a busy-day warning (`FOLIO_BUSY_DAY`, default 4).

### Changed
- Due dates in the past are refused. Items that are already past due keep their date until you move them.

## [1.1.0] - 2026-12-30

### Added
- Due-date rules for action items. The first date is free; after that a date can be changed at most 3 times, each time with a reason, and it can't be removed. Every change is kept in a history you can open from the item.
- Action items page grouped into Past due, This week, Future, No date and Completed, with a due-date popover on each item (also inside entries).
- On-time streak: how many dated action items in a row were finished by their due date. Shown on the home page and the Action items page, with the number missed this month.
- Glow, the new look: ambient blue light behind frosted glass, in dark and light.
- Optional `FOLIO_NAME` to personalise the greeting, shown only after sign-in.

### Changed
- Appearance follows the system light/dark setting. The top-bar button overrides it, and "Match system" in the sidebar clears the override. Theme choices saved by older versions are dropped.
- Typography: Plus Jakarta Sans headings with Inter body; Tamil text renders in Noto Sans Tamil.
- The greeting is now the page headline, with the date above it.
- Existing databases are upgraded automatically on first start. The export format is now version 2; version 1 files can still be imported.

### Removed
- The Editorial and Light (parchment) themes, the sidebar Theme button and the Fraunces font.

### Fixed
- `scripts/install-macos.sh` waits for the old service to stop before starting the new one, so updates no longer fail with "Bootstrap failed: 5".

## [1.0.1] - 2026-12-11

### Added
- Light and dark theme toggle (`#theme-toggle` in the top bar) with warm parchment light palette and `localStorage` (`folio-theme`) + `prefers-color-scheme` persistence.
- Versioned static asset query strings (`?v=1.0.1`) in `index.html` to prevent stale browser caching of CSS/JS across releases.

### Changed
- Updated `project.license` in `pyproject.toml` to SPDX string `"MIT"` to resolve `setuptools` deprecation warning.

## [1.0.0] - 2026-12-08

### Added
- Initial release of Folio: private, self-hosted work journal with FastAPI, SQLite FTS5 full-text search, action items, shelves/tags, activity heatmap, optional password auth, JSON export/import, and optional AI distillation/action suggestions.
