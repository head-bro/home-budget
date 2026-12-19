"""Szablony, komunikaty flash i pomocnicze odpowiedzi."""

from __future__ import annotations

import json
from pathlib import Path

from fastapi import Request
from fastapi.responses import RedirectResponse
from fastapi.templating import Jinja2Templates

from . import domain, utils
from .security import csrf_token

BASE_DIR = Path(__file__).resolve().parent

def _safe_json(value) -> str:
    """JSON do osadzenia w <script type="application/json"> – bez możliwości zamknięcia tagu."""
    text = json.dumps(value, ensure_ascii=False, default=str)
    return text.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")


templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))
templates.env.filters.update(
    money=utils.fmt_money,
    signed_money=utils.fmt_signed_money,
    num=utils.fmt_num,
    pct=utils.fmt_pct,
    date=utils.fmt_date,
    month=utils.fmt_month,
    tojs=lambda v: _safe_json(v),
)
templates.env.globals.update(domain=domain, today=utils.today)


def flash(request: Request, message: str, kind: str = "ok") -> None:
    request.session.setdefault("flash", []).append([kind, message])
    # przypisanie, żeby SessionMiddleware na pewno zapisało zmianę
    request.session["flash"] = request.session["flash"]


def pop_flashes(request: Request) -> list:
    return request.session.pop("flash", [])


def render(request: Request, name: str, user=None, status_code: int = 200, **ctx):
    ctx.update(user=user, flashes=pop_flashes(request), csrf_token=csrf_token(request), path=request.url.path)
    return templates.TemplateResponse(request, name, ctx, status_code=status_code)


def redirect(url: str) -> RedirectResponse:
    return RedirectResponse(url, status_code=303)
