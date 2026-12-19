#!/bin/sh
set -e
# Schema migrations on every start (idempotent).
alembic upgrade head
exec uvicorn app.main:app --host 0.0.0.0 --port 8000 --proxy-headers --forwarded-allow-ips="*" "$@"
