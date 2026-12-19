"""Narzędzia administracyjne uruchamiane w kontenerze, np.:

    docker compose exec home-budget python -m app.cli create-admin jan
    docker compose exec home-budget python -m app.cli reset-password jan
"""

import argparse
import getpass
import sys

from sqlalchemy import func, select

from .db import SessionLocal
from .models import User
from .security import generate_password, hash_password


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    sub = parser.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("create-admin", help="utwórz konto administratora")
    c.add_argument("username")
    c.add_argument("--name", default="")
    r = sub.add_parser("reset-password", help="ustaw nowe hasło tymczasowe")
    r.add_argument("username")
    args = parser.parse_args(argv)

    with SessionLocal() as db:
        user = db.scalar(select(User).where(func.lower(User.username) == args.username.lower()))
        if args.cmd == "create-admin":
            if user:
                print(f"Użytkownik {args.username} już istnieje.", file=sys.stderr)
                return 1
            typed = getpass.getpass("Hasło (puste = wygeneruj): ")
            password = typed or generate_password()
            db.add(User(username=args.username.lower(), display_name=args.name or args.username,
                        password_hash=hash_password(password), is_admin=True, must_change_password=True))
        else:
            if not user:
                print(f"Nie ma użytkownika {args.username}.", file=sys.stderr)
                return 1
            password = generate_password()
            user.password_hash = hash_password(password)
            user.must_change_password = True
            user.is_active = True
            typed = ""
        db.commit()
    if not typed:
        print(f"Hasło tymczasowe dla {args.username}: {password}")
    print("Zmiana hasła będzie wymagana przy pierwszym logowaniu.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
