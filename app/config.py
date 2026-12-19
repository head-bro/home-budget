"""Konfiguracja aplikacji – wyłącznie ze zmiennych środowiskowych (patrz .env.example)."""

import os
import secrets
from pathlib import Path


def _bool(name: str, default: bool = False) -> bool:
    return os.getenv(name, str(default)).strip().lower() in {"1", "true", "yes", "tak", "on"}


DATA_DIR = Path(os.getenv("DATA_DIR", "/data"))

# SQLite domyślnie; każdy URL obsługiwany przez SQLAlchemy zadziała,
# np. postgresql+psycopg://user:pass@db/home_budget (wymaga sterownika w requirements).
DATABASE_URL = os.getenv("DATABASE_URL") or f"sqlite:///{DATA_DIR / 'home-budget.db'}"

ADMIN_USERNAME = os.getenv("ADMIN_USERNAME", "").strip()
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "")
ADMIN_DISPLAY_NAME = os.getenv("ADMIN_DISPLAY_NAME", "").strip()

# Ustaw true, gdy aplikacja jest wystawiona wyłącznie przez HTTPS.
SESSION_HTTPS_ONLY = _bool("SESSION_HTTPS_ONLY", False)
SESSION_MAX_AGE = int(os.getenv("SESSION_MAX_AGE_DAYS", "30")) * 24 * 3600

NBP_API_URL = os.getenv("NBP_API_URL", "https://api.nbp.pl/api").rstrip("/")

# Po ilu dniach bez aktualizacji wycena instrumentu jest oznaczana jako nieaktualna.
STALE_AFTER_DAYS = int(os.getenv("STALE_AFTER_DAYS", "90"))


def _secret_key() -> str:
    value = os.getenv("SECRET_KEY", "").strip()
    if value:
        return value
    # Brak klucza w env: generujemy raz i trzymamy w katalogu danych (poza repozytorium).
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    path = DATA_DIR / ".secret_key"
    if path.exists():
        return path.read_text().strip()
    value = secrets.token_urlsafe(48)
    path.write_text(value)
    path.chmod(0o600)
    return value


SECRET_KEY = _secret_key()
