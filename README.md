# Home Budget

A self-hosted net worth and household budget tracker for a household (several users, shared data).
There is no bank integration: you enter balances by hand, and the app turns them into history, charts and a forecast.

The user interface is in Polish (terminology, number and date formats, PLN as the base currency, NBP exchange rates).

**Stack:** FastAPI · SQLAlchemy 2 + Alembic (SQLite, ready for Postgres) · Jinja2 · Chart.js · exchange rates and gold price from the NBP API (National Bank of Poland).

## Features

- **User accounts** with username and password (Argon2). The administrator resets passwords and can set a custom temporary one, e.g. an easy-to-dictate phrase. A password change is required after a reset. No e-mail.
- **Financial instruments:** current account, savings account, term deposit, cash, brokerage account, fund, treasury bonds, IKE, IKZE, PPK (Polish retirement accounts), real estate, other assets, mortgage, consumer loan, credit card.
- **Dated entries:** deposit, withdrawal (expense) and balance update (valuation). Separating cash flows from valuations makes it possible to show **net contributions**, **gain/loss** and a **simple rate of return**.
- **Gold:** weight (grams or troy ounces) and fineness. The value is computed daily from the NBP gold price.
- **Foreign currencies** (EUR, USD, CHF, GBP) converted at the NBP average rate.
- **Loans:** interest rate and installment, repayment schedule, payoff date and total interest. A loan can be linked to a property, which gives **equity** and **LTV**.
- **Summary:** net worth, assets, liabilities, liquid assets, emergency fund, net worth over time and asset allocation. The view can be filtered by person, by shared instruments only, or by any set of instruments; each user can save their own default selection.
- **Recurring expenses** (monthly, bimonthly, quarterly, semi-annual, annual) and income: monthly equivalent (sinking fund), budget surplus and a 12-month payment plan. Amounts can change over time (e.g. a rent increase every 6 months): each change has an effective date, and every payment in the plan uses the amount in force on its due date.
- **Forecast:** linear trend from history with an approximate prediction interval, a forecast per instrument and a compound interest calculator.
- **Glossary** of financial terms built into the app.
- Responsive layout with a hamburger menu on phones.

## Running (Docker Compose)

1. Copy the configuration and fill in `.env`:

   ```bash
   cp .env.example .env
   ```

   On the first start an administrator account is created from `ADMIN_USERNAME` and `ADMIN_PASSWORD`. After logging in, the app forces a password change.

2. Create the data directory owned by UID 1000 (the container runs as that user):

   ```bash
   mkdir -p data
   ```

3. Add the service to your `compose.yaml` (see [compose.example.yaml](compose.example.yaml)) and start it:

   ```bash
   docker compose up -d --build home-budget
   ```

   The app listens on port `8000` inside the container. In the example it is published on the host as `8090`.

### Local domain (Pi-hole + Nginx Proxy Manager)

- **Pi-hole** → *Local DNS → DNS Records*: `budzet.dom` → IP of the Docker host.
- **Nginx Proxy Manager** → *Proxy Hosts → Add*:
  - Domain: `budzet.dom`
  - Scheme `http`, Forward Hostname `home-budget` (the container name, if NPM is on the same Docker network) or the host IP. Forward Port `8000` (`8090` when using the host IP).
  - Enable *Block Common Exploits*.

### Command line management

```bash
docker compose exec home-budget python -m app.cli reset-password <username>
```

```bash
docker compose exec home-budget python -m app.cli create-admin <username>
```

### Backup

All data lives in the `data/` directory: the `home-budget.db` database and the session key. To take a consistent copy of the database while the app is running:

```bash
sqlite3 data/home-budget.db ".backup 'backup-$(date +%F).db'"
```

## Local development

```bash
python3 -m venv .venv && . .venv/bin/activate
```

```bash
pip install -r requirements-dev.txt
```

```bash
export DATA_DIR=./data ADMIN_USERNAME=admin ADMIN_PASSWORD=change-me-123
```

```bash
alembic upgrade head && uvicorn app.main:app --reload
```

```bash
pytest
```

To change the data model, edit [app/models.py](app/models.py) and generate a migration:

```bash
alembic revision --autogenerate -m "describe the change"
```

## Data model

| Table | Description |
|---|---|
| `users` | users, password hash, admin/active/must-change-password flags, saved summary filter |
| `instruments` | financial instrument: kind, currency, owner (none = shared), interest rate, installment, loan↔property link |
| `entries` | entries: `deposit` (increases the balance), `withdrawal` (decreases it), `valuation` (sets it). Amount in the instrument's currency; for gold, the weight of fine metal in grams. Soft delete (`deleted_at`) |
| `recurring_items` | recurring expenses and income (`amount` = amount from the first due date) |
| `recurring_amount_changes` | new amount of a recurring item effective from `valid_from` |
| `rates`, `rate_sync` | local cache of NBP rates (currencies, `XAU` = PLN per 1 g of gold) |

An instrument's balance on a given day is the state after the last entry on or before that day. The PLN value uses the last NBP quote not later than that day.

## Security

- The app is meant for a home network. Do not expose it to the internet without HTTPS and an extra layer such as a VPN.
- Session in a signed cookie (`SameSite=Lax`), a CSRF token in every form and a limit on failed logins.
- Resetting or changing a password invalidates the user's earlier sessions.
- Secrets live only in `.env` and `data/`, both excluded from the repository.

## Roadmap

- Postgres as an alternative database (only `DATABASE_URL` and a driver needed).
- Editing existing entries, CSV import and export.
- IKE/IKZE contribution limits with a yearly usage counter.
- Silver and other precious metals.
