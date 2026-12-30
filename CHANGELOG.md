# Changelog

All notable changes to Folio are documented in this file.
Versioning follows [Semantic Versioning](https://semver.org/): `MAJOR.MINOR.PATCH` (e.g., `1.0.0` → `1.0.1` for patches/small additions, `1.1.0` for larger features, `2.0.0` for breaking changes).

## [Unreleased]

### Added
- Glow theme with ambient blue light, now the default. The sidebar theme button cycles Glow, Editorial (the original dark look) and Light; the top-bar button switches between a light and a dark look.
- Light variant of Glow. Glow follows the system's light/dark setting and is now the default on both; the parchment Light theme and Editorial stay available and ignore the system setting.
- Optional `FOLIO_NAME` to personalise the greeting, shown only after sign-in.

### Changed
- Glow theme typography: Plus Jakarta Sans headings with Inter body; Tamil text renders in Noto Sans Tamil.
- The greeting is now the page headline, with the date above it.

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
