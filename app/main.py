import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.staticfiles import StaticFiles
from sqlalchemy import select
from starlette.exceptions import HTTPException
from starlette.middleware.sessions import SessionMiddleware

from . import config
from .db import SessionLocal
from .models import User
from .routers import admin, auth, dashboard, forecast, instruments, recurring
from .security import LoginRequired, PasswordChangeRequired, hash_password
from .web import BASE_DIR, redirect, render

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("home_budget")


def bootstrap_admin() -> None:
    """Przy pierwszym starcie (pusta tabela users) zakłada administratora z ADMIN_USERNAME/ADMIN_PASSWORD."""
    with SessionLocal() as db:
        if db.scalar(select(User.id).limit(1)) is not None:
            return
        if not config.ADMIN_USERNAME or not config.ADMIN_PASSWORD:
            log.warning("Brak użytkowników. Ustaw ADMIN_USERNAME i ADMIN_PASSWORD albo użyj: "
                        "python -m app.cli create-admin")
            return
        db.add(User(
            username=config.ADMIN_USERNAME.lower(),
            display_name=config.ADMIN_DISPLAY_NAME or config.ADMIN_USERNAME,
            password_hash=hash_password(config.ADMIN_PASSWORD),
            is_admin=True,
            must_change_password=True,
        ))
        db.commit()
        log.info("Utworzono konto administratora %s (wymagana zmiana hasła przy logowaniu).", config.ADMIN_USERNAME)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    bootstrap_admin()
    yield


app = FastAPI(title="Home Budget", docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
app.add_middleware(
    SessionMiddleware,
    secret_key=config.SECRET_KEY,
    session_cookie="hb_session",
    max_age=config.SESSION_MAX_AGE,
    same_site="lax",
    https_only=config.SESSION_HTTPS_ONLY,
)
app.mount("/static", StaticFiles(directory=str(BASE_DIR / "static")), name="static")

for module in (auth, dashboard, instruments, recurring, forecast, admin):
    app.include_router(module.router)


@app.exception_handler(LoginRequired)
def _login_required(request: Request, exc: LoginRequired):
    return redirect("/login")


@app.exception_handler(PasswordChangeRequired)
def _password_change(request: Request, exc: PasswordChangeRequired):
    return redirect("/konto/haslo")


@app.exception_handler(HTTPException)
def _http_error(request: Request, exc: HTTPException):
    return render(request, "error.html", status_code=exc.status_code, code=exc.status_code, detail=exc.detail)


@app.get("/healthz", include_in_schema=False)
def healthz():
    return {"status": "ok"}
