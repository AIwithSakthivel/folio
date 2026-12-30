"""Runtime configuration, read from environment variables (and an optional .env file)."""

from __future__ import annotations

import os
import secrets
from dataclasses import dataclass
from pathlib import Path


def _load_dotenv(path: Path) -> None:
    """Minimal .env loader so the app has no extra dependency. Real env vars win."""
    if not path.is_file():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key, value = key.strip(), value.strip().strip('"').strip("'")
        os.environ.setdefault(key, value)


def _flag(name: str, default: bool = False) -> bool:
    return os.environ.get(name, str(default)).strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    data_dir: Path
    password: str | None
    secret_key: str
    secure_cookies: bool
    session_days: int
    llm_provider: str  # "none" | "openai" | "anthropic"
    llm_base_url: str
    llm_api_key: str | None
    llm_model: str | None
    llm_timeout: float
    owner_name: str | None = None
    busy_day: int = 4  # open tasks due on one day before the calendar calls it busy

    @property
    def db_path(self) -> Path:
        return self.data_dir / "folio.db"

    @property
    def auth_enabled(self) -> bool:
        return bool(self.password)

    @property
    def llm_enabled(self) -> bool:
        return self.llm_provider in {"openai", "anthropic"} and bool(self.llm_model)


def _secret(data_dir: Path) -> str:
    """Use FOLIO_SECRET_KEY if given, else a random key persisted next to the database."""
    if os.environ.get("FOLIO_SECRET_KEY"):
        return os.environ["FOLIO_SECRET_KEY"]
    key_file = data_dir / ".secret_key"
    if key_file.is_file():
        return key_file.read_text().strip()
    key = secrets.token_urlsafe(48)
    key_file.write_text(key)
    try:
        key_file.chmod(0o600)
    except OSError:
        pass
    return key


def load_settings() -> Settings:
    _load_dotenv(Path.cwd() / ".env")
    data_dir = Path(os.environ.get("FOLIO_DATA_DIR", "./data")).expanduser().resolve()
    data_dir.mkdir(parents=True, exist_ok=True)

    provider = os.environ.get("FOLIO_LLM_PROVIDER", "none").strip().lower()
    default_base = {
        "openai": "https://api.openai.com/v1",
        "anthropic": "https://api.anthropic.com",
    }.get(provider, "")

    return Settings(
        data_dir=data_dir,
        password=os.environ.get("FOLIO_PASSWORD") or None,
        secret_key=_secret(data_dir),
        secure_cookies=_flag("FOLIO_SECURE_COOKIES"),
        session_days=int(os.environ.get("FOLIO_SESSION_DAYS", "30")),
        llm_provider=provider,
        llm_base_url=os.environ.get("FOLIO_LLM_BASE_URL", default_base).rstrip("/"),
        llm_api_key=os.environ.get("FOLIO_LLM_API_KEY") or None,
        llm_model=os.environ.get("FOLIO_LLM_MODEL") or None,
        llm_timeout=float(os.environ.get("FOLIO_LLM_TIMEOUT", "90")),
        owner_name=(os.environ.get("FOLIO_NAME") or "").strip()[:40] or None,
        busy_day=max(1, int(os.environ.get("FOLIO_BUSY_DAY") or 4)),
    )
