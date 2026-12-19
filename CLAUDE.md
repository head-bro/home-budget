# Home Budget: notes for Claude

Self-hosted net worth and household budget tracker for two users (a couple) who see all data.
Balances are entered by hand (no bank sync). See [README.md](README.md) for features and setup.

## Language rules

- **UI text is Polish**: labels, flash messages, errors raised to the user (`ValueError("…")`), URL paths
  (`/instrumenty`, `/wydatki-okresowe`, `/prognoza`, `/slowniczek`, `/admin/uzytkownicy`), the glossary.
  Use proper financial terminology (majątek netto, wycena, wpłaty netto, wynik, LTV, rezerwa celowa…);
  the owner is not a finance expert, so new concepts get an `info()` tooltip and/or a glossary entry.
- **Everything in git is English**: code comments, docstrings, commit messages, README, CLAUDE.md,
  config file comments, migration titles.
- Talk to the user in Polish.

## Stack and layout

FastAPI (sync endpoints; `async` only where `await request.form()` is needed) · SQLAlchemy 2.0 typed
mappings · Alembic · SQLite (Postgres-ready via `DATABASE_URL`) · Jinja2 server-side templates ·
Chart.js from jsdelivr CDN · no JS build step, no frontend framework.

- `app/config.py`: settings from env only; `SECRET_KEY` auto-generated into `/data/.secret_key`.
- `app/db.py`: `Base` with `NAMING_CONVENTION`, engine, SQLite pragmas (FK on, WAL), `get_db`.
- `app/models.py`: `User`, `Instrument`, `Entry`, `RecurringItem`, `RecurringAmountChange`, `Rate`, `RateSync`.
- `app/domain.py`: instrument `KINDS` (+ groups, liability/liquid/metal flags), entry labels per kind,
  `FREQUENCIES` (code → (Polish label, months)), `CURRENCIES`, recurring categories.
- Calculation modules (pure, no DB access, unit-testable with `SimpleNamespace` objects):
  - `app/valuation.py`: balances over time, `History`, `snapshot`, `totals_at`, net worth series, owner filter.
  - `app/forecast.py`: least-squares trend with prediction interval, loan amortization.
  - `app/budget.py`: recurring due dates, `amount_on` / `next_change`, monthly equivalent, 12-month plan.
- `app/rates.py`: NBP API client with DB cache (`ensure_rates`) and in-memory `RateBook`.
- `app/security.py`: Argon2, session login, password version `pv` in session, CSRF, login rate limit,
  temporary passphrase generator.
- `app/web.py`: `templates`, Jinja filters (`money`, `signed_money`, `num`, `pct`, `date`, `month`, `tojs`),
  `render()`, `redirect()` (303), `flash()`.
- `app/routers/`: `auth`, `dashboard`, `instruments`, `recurring`, `forecast`, `admin`, shared helpers in `common.py`.
- `app/templates/`: `base.html` (nav + hamburger menu ≤860 px), `_macros.html`, one template per page.
- `app/static/`: `style.css` (light/dark via CSS variables), `app.js` (`HB.*` chart helpers, form behaviors).
- `migrations/versions/`: handwritten Alembic migrations `0001_…`, `0002_…`, `0003_…`.

## Domain rules (do not break)

- Money is `Decimal` everywhere (`MONEY = Numeric(18, 4)`); parse user input with `utils.parse_decimal`
  (accepts Polish formats), format with the Jinja filters. Never use `float` except when serializing chart data.
- Entry types: `deposit` (+balance, a flow), `withdrawal` (−balance, a flow), `valuation` (sets the balance).
  The first balance counts as initial capital, not a gain. Gain/loss = value − net contributions.
- Precious metals: `Entry.quantity` = grams of fine metal; `amount` = PLN price (optional). Value = grams × NBP gold price.
- Value on a date = state after the last entry on or before that date; rate = last NBP quote on or before that date.
- Liabilities are stored as positive balances; the sign is applied in `signed_value_pln`.
- Entries are soft-deleted (`deleted_at`); use `Instrument.active_entries`.
- Owner: `owner_id = None` means shared. Owner filter values: `'all'`, `'shared'`, or a user id as text.
- Recurring items: `amount` is the amount from the first due date; later changes live in
  `RecurringAmountChange(valid_from, amount)`; each payment uses the amount in force on its due date.
  Due dates are counted from `start_date` with `add_months` (no day drift).

## Conventions

- Every POST form includes `{{ csrf() }}` and the route has `dependencies=[Depends(csrf_protect)]`.
- **Macros must be imported `with context`**: `{% from "_macros.html" import ... with context %}`.
  Without it `csrf_token` renders empty and every POST returns 400.
- Validation errors: raise `ValueError` with a Polish message, catch in the route, `flash(..., "error")` and
  redirect back (or re-render the form with status 422).
- Temporary passwords are shown once in the response, never stored in the session.
- After changing `style.css` or `app.js`, bump the `?v=` query in `base.html` (cache busting).
- Mobile matters (used on phones): check new pages at 375 px width; tables use `.table-wrap` and `.hide-sm`.

## Database changes

1. Edit `app/models.py`.
2. Add a **handwritten** migration `migrations/versions/000N_<name>.py` with `down_revision` set to the previous one.
   Use explicit constraint names matching `NAMING_CONVENTION` (`pk_<table>`, `fk_<table>_<col>_<ref>`,
   `uq_<table>_<col0>`, `ix_<table>_<col>`), and `op.batch_alter_table` for ALTERs (SQLite).
3. Migrations run automatically on container start (`docker-entrypoint.sh` → `alembic upgrade head`).

## Testing on this machine

- The host has **no pip/venv and no node**; app dependencies are not installed. Don't try to install them.
- `python3 -m py_compile` for syntax.
- `tests/test_calculations.py` covers parsing, formatting, valuation, forecast and budget logic using
  `SimpleNamespace` objects. Run it with system Python by stubbing `app.rates` (it imports httpx/SQLAlchemy):
  load the test module after `sys.modules["app.rates"] = types.ModuleType("app.rates")` with a dummy `RateBook`.
  When adding fields that budget/valuation read (e.g. `amount_changes`), add them to the test objects too.
- Templates can be rendered with the system Jinja2 against `SimpleNamespace` data to catch template errors;
  a static copy of a rendered page plus `app/static` can be previewed in the browser pane (mobile and desktop).
- Real end-to-end checks happen against the running container on `http://127.0.0.1:8090`.

## Deployment (owner's home server)

- The service is defined in the parent `~/Projects/compose.yaml` (service `home-budget`, port `8090:8000`,
  volume `./home-budget/data:/data`, network `homelab-net`, `env_file: ./home-budget/.env`).
- Rebuilding needs sudo, so the **user runs it**:
  `cd ~/Projects && sudo docker compose up -d --build home-budget`. Then verify:
  `curl http://127.0.0.1:8090/healthz`, and the Alembic version in `data/home-budget.db`
  (read-only via Python `sqlite3`; the `sqlite3` CLI is not installed).
- Local DNS `budzet.dom` → Pi-hole (`~/Projects/etc-pihole/pihole.toml`, `hosts` array) and
  Nginx Proxy Manager proxy host → `home-budget:8000` (configured by the user in the NPM UI).

## Git and secrets

- Public repo: https://github.com/head-bro/home-budget (branch `main`, push directly).
- Never commit `.env`, `data/`, databases, passwords or the LAN IP. Don't print `ADMIN_PASSWORD` from `.env` in chat.
- Repo-local identity is `head-bro <68707841+head-bro@users.noreply.github.com>`; never use the private e-mail.
- GitHub has no SSH key; push over HTTPS with the gh credential helper:
  `git -c credential.helper= -c credential.helper='!gh auth git-credential' push origin main`.
- Commit messages in English, with a short body explaining why.
