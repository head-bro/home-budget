"""Passwords (Argon2), session, CSRF, a simple failed-login limit."""

from __future__ import annotations

import secrets
import threading
import time
from collections import defaultdict, deque
from typing import Annotated

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from fastapi import Depends, Form, HTTPException, Request
from sqlalchemy.orm import Session

from .db import get_db
from .models import User

_hasher = PasswordHasher()
MIN_PASSWORD_LENGTH = 10


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    try:
        return _hasher.verify(password_hash, password)
    except (VerificationError, InvalidHashError):
        return False


def needs_rehash(password_hash: str) -> bool:
    try:
        return _hasher.check_needs_rehash(password_hash)
    except InvalidHashError:
        return True


# Simple Polish words without diacritics, so a temporary password is easy to dictate or type.
_WORDS = (
    "agrest bajka balon bez bocian brzoza burza chmura cytryna dach deszcz domek droga dzwon ekran fala "
    "farba gitara gora grzyb herbata igla jablko jagoda jezioro kamien kawa klucz kolo koniec kot kotlet "
    "krzeslo kubek kwiat lampa las lato lew lipa list lodka lody malina mapa marchew miod morze most mysz "
    "nuta obraz ogien ogrod okno olowek orzech owca papier park pies pilka plaza pomidor rower ryba rzeka "
    "sad sanki ser sliwka slon smok sowa stol szafa szkola tort trawa tulipan wagon wiatr wiosna woda "
    "zamek zebra zegar zima zuk"
).split()
TEMP_PASSWORD_MIN = 8


def generate_password() -> str:
    """Temporary phrase, e.g. 'rower-sowa-malina-47' (~29 bits + a forced change on login)."""
    words = [secrets.choice(_WORDS) for _ in range(3)]
    return f"{'-'.join(words)}-{secrets.randbelow(90) + 10}"


def temp_password_from_form(raw: str | None) -> str:
    """Temporary password entered by the admin, or a generated phrase. ValueError if too short."""
    value = (raw or "").strip()
    if not value:
        return generate_password()
    if len(value) < TEMP_PASSWORD_MIN:
        raise ValueError(f"Hasło tymczasowe musi mieć co najmniej {TEMP_PASSWORD_MIN} znaków.")
    return value


def validate_new_password(password: str, confirm: str) -> str | None:
    if len(password) < MIN_PASSWORD_LENGTH:
        return f"Hasło musi mieć co najmniej {MIN_PASSWORD_LENGTH} znaków."
    if password != confirm:
        return "Hasła nie są identyczne."
    return None


# --- session --------------------------------------------------------------------------

def _password_version(user: User) -> str:
    # A password change/reset invalidates all of the user's existing sessions.
    return user.password_hash[-16:]


def login_session(request: Request, user: User) -> None:
    request.session.clear()
    request.session["uid"] = user.id
    request.session["pv"] = _password_version(user)
    request.session["csrf"] = secrets.token_urlsafe(32)


def refresh_session_password(request: Request, user: User) -> None:
    request.session["pv"] = _password_version(user)


class LoginRequired(Exception):
    pass


class PasswordChangeRequired(Exception):
    pass


PASSWORD_CHANGE_PATHS = {"/konto/haslo", "/logout"}


def current_user(request: Request, db: Annotated[Session, Depends(get_db)]) -> User:
    uid = request.session.get("uid")
    user = db.get(User, uid) if uid else None
    if not user or not user.is_active or request.session.get("pv") != _password_version(user):
        request.session.pop("uid", None)
        raise LoginRequired()
    if user.must_change_password and request.url.path not in PASSWORD_CHANGE_PATHS:
        raise PasswordChangeRequired()
    return user


def admin_user(user: Annotated[User, Depends(current_user)]) -> User:
    if not user.is_admin:
        raise HTTPException(status_code=403, detail="Brak uprawnień administratora.")
    return user


CurrentUser = Annotated[User, Depends(current_user)]
AdminUser = Annotated[User, Depends(admin_user)]
DB = Annotated[Session, Depends(get_db)]


# --- CSRF ------------------------------------------------------------------------------

def csrf_token(request: Request) -> str:
    token = request.session.get("csrf")
    if not token:
        token = secrets.token_urlsafe(32)
        request.session["csrf"] = token
    return token


def csrf_protect(request: Request, csrf_token: Annotated[str, Form()] = "") -> None:
    expected = request.session.get("csrf", "")
    if not csrf_token or not expected or not secrets.compare_digest(csrf_token, expected):
        raise HTTPException(status_code=400, detail="Formularz wygasł – odśwież stronę i spróbuj ponownie.")


# --- login attempt limit ---------------------------------------------------------------

_FAIL_WINDOW = 15 * 60
_FAIL_LIMIT = 10
_failures: dict[str, deque] = defaultdict(deque)
_fail_lock = threading.Lock()


def _prune(q: deque, now: float) -> None:
    while q and now - q[0] > _FAIL_WINDOW:
        q.popleft()


def login_blocked(key: str) -> bool:
    now = time.monotonic()
    with _fail_lock:
        q = _failures[key]
        _prune(q, now)
        return len(q) >= _FAIL_LIMIT


def register_failure(key: str) -> None:
    with _fail_lock:
        _failures[key].append(time.monotonic())


def clear_failures(key: str) -> None:
    with _fail_lock:
        _failures.pop(key, None)
