#!/bin/sh
set -e
# Migracje schematu przy każdym starcie (idempotentne).
alembic upgrade head
exec uvicorn app.main:app --host 0.0.0.0 --port 8000 --proxy-headers --forwarded-allow-ips="*" "$@"
