from typing import Annotated

from fastapi import APIRouter, Depends, Form, Request
from sqlalchemy import func, select

from ..models import User, utcnow
from ..security import (
    DB,
    CurrentUser,
    clear_failures,
    csrf_protect,
    hash_password,
    login_blocked,
    login_session,
    needs_rehash,
    refresh_session_password,
    register_failure,
    validate_new_password,
    verify_password,
)
from ..web import flash, redirect, render

router = APIRouter()


@router.get("/login")
def login_form(request: Request):
    if request.session.get("uid"):
        return redirect("/")
    return render(request, "login.html")


@router.post("/login", dependencies=[Depends(csrf_protect)])
def login(request: Request, db: DB, username: Annotated[str, Form()] = "", password: Annotated[str, Form()] = ""):
    username = username.strip().lower()
    key = f"{request.client.host if request.client else '?'}:{username}"
    if login_blocked(key):
        flash(request, "Zbyt wiele nieudanych prób logowania. Spróbuj ponownie za kilkanaście minut.", "error")
        return render(request, "login.html", username=username, status_code=429)
    user = db.scalar(select(User).where(func.lower(User.username) == username))
    if not user or not user.is_active or not verify_password(user.password_hash, password):
        register_failure(key)
        flash(request, "Nieprawidłowy login lub hasło.", "error")
        return render(request, "login.html", username=username, status_code=401)
    clear_failures(key)
    if needs_rehash(user.password_hash):
        user.password_hash = hash_password(password)
    user.last_login_at = utcnow()
    db.commit()
    login_session(request, user)
    if user.must_change_password:
        return redirect("/konto/haslo")
    return redirect("/")


@router.post("/logout", dependencies=[Depends(csrf_protect)])
def logout(request: Request):
    request.session.clear()
    return redirect("/login")


@router.get("/konto/haslo")
def password_form(request: Request, user: CurrentUser):
    return render(request, "password.html", user=user)


@router.post("/konto/haslo", dependencies=[Depends(csrf_protect)])
def change_password(
    request: Request,
    user: CurrentUser,
    db: DB,
    current: Annotated[str, Form()] = "",
    new: Annotated[str, Form()] = "",
    confirm: Annotated[str, Form()] = "",
):
    if not verify_password(user.password_hash, current):
        flash(request, "Obecne hasło jest nieprawidłowe.", "error")
        return redirect("/konto/haslo")
    error = validate_new_password(new, confirm)
    if not error and new == current:
        error = "Nowe hasło musi różnić się od obecnego."
    if error:
        flash(request, error, "error")
        return redirect("/konto/haslo")
    user.password_hash = hash_password(new)
    user.must_change_password = False
    db.commit()
    refresh_session_password(request, user)
    flash(request, "Hasło zostało zmienione.")
    return redirect("/")
