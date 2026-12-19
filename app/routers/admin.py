from typing import Annotated

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from sqlalchemy import func, select

from ..models import User
from ..security import DB, AdminUser, csrf_protect, hash_password, temp_password_from_form
from ..web import flash, redirect, render

router = APIRouter(prefix="/admin")


def _users_page(request: Request, admin: User, db, new_password: dict | None = None):
    rows = db.scalars(select(User).order_by(User.username)).all()
    # The temporary password is shown once, only in this response (it never goes into the session).
    return render(request, "admin_users.html", user=admin, users=rows, new_password=new_password)


@router.get("/uzytkownicy")
def users(request: Request, admin: AdminUser, db: DB):
    return _users_page(request, admin, db)


@router.post("/uzytkownicy/nowy", dependencies=[Depends(csrf_protect)])
def create_user(
    request: Request,
    admin: AdminUser,
    db: DB,
    username: Annotated[str, Form()] = "",
    display_name: Annotated[str, Form()] = "",
    is_admin: Annotated[str, Form()] = "",
    temp_password: Annotated[str, Form()] = "",
):
    username = username.strip().lower()
    if not username or not username.replace(".", "").replace("_", "").replace("-", "").isalnum():
        flash(request, "Login może zawierać litery, cyfry oraz . _ -", "error")
        return redirect("/admin/uzytkownicy")
    if db.scalar(select(User).where(func.lower(User.username) == username)):
        flash(request, f"Użytkownik „{username}” już istnieje.", "error")
        return redirect("/admin/uzytkownicy")
    try:
        password = temp_password_from_form(temp_password)
    except ValueError as exc:
        flash(request, str(exc), "error")
        return redirect("/admin/uzytkownicy")
    db.add(User(
        username=username,
        display_name=display_name.strip() or username,
        password_hash=hash_password(password),
        is_admin=bool(is_admin),
        must_change_password=True,
    ))
    db.commit()
    flash(request, f"Utworzono konto „{username}”.")
    return _users_page(request, admin, db, {"username": username, "password": password})


def _get(db, user_id: int) -> User:
    user = db.get(User, user_id)
    if not user:
        raise HTTPException(404, "Nie ma takiego użytkownika.")
    return user


@router.post("/uzytkownicy/{user_id}/reset-hasla", dependencies=[Depends(csrf_protect)])
def reset_password(
    request: Request, user_id: int, admin: AdminUser, db: DB, temp_password: Annotated[str, Form()] = "",
):
    user = _get(db, user_id)
    try:
        password = temp_password_from_form(temp_password)
    except ValueError as exc:
        flash(request, str(exc), "error")
        return redirect("/admin/uzytkownicy")
    user.password_hash = hash_password(password)
    user.must_change_password = True
    db.commit()
    flash(request, f"Zresetowano hasło użytkownika „{user.username}”. Jego dotychczasowe sesje wygasły.")
    return _users_page(request, admin, db, {"username": user.username, "password": password})


@router.post("/uzytkownicy/{user_id}/edytuj", dependencies=[Depends(csrf_protect)])
def edit_user(
    request: Request,
    user_id: int,
    admin: AdminUser,
    db: DB,
    display_name: Annotated[str, Form()] = "",
    is_admin: Annotated[str, Form()] = "",
    is_active: Annotated[str, Form()] = "",
):
    user = _get(db, user_id)
    if user.id == admin.id and (not is_admin or not is_active):
        flash(request, "Nie możesz odebrać sobie uprawnień administratora ani zablokować własnego konta.", "error")
        return redirect("/admin/uzytkownicy")
    user.display_name = display_name.strip() or user.username
    user.is_admin = bool(is_admin)
    user.is_active = bool(is_active)
    db.commit()
    flash(request, f"Zapisano zmiany użytkownika „{user.username}”.")
    return redirect("/admin/uzytkownicy")
