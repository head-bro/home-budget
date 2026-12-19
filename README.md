# Home Budget

Self-hosted aplikacja do śledzenia majątku i budżetu domowego dla gospodarstwa domowego (kilku użytkowników, wspólne dane).
Bez integracji z bankami: salda wpisujesz ręcznie, a aplikacja buduje z nich historię, wykresy i prognozę.

**Stos:** FastAPI · SQLAlchemy 2 + Alembic (SQLite, gotowe na Postgresa) · Jinja2 · Chart.js · kursy i cena złota z API NBP.

## Funkcje

- **Konta użytkowników** z loginem i hasłem (Argon2). Hasło resetuje administrator, a po resecie wymagana jest zmiana hasła. Bez e-maili.
- **Instrumenty finansowe:** rachunek bieżący, konto oszczędnościowe, lokata, gotówka, rachunek maklerski, fundusz, obligacje skarbowe, IKE, IKZE, PPK, nieruchomość, inne aktywa, kredyt hipoteczny, kredyt gotówkowy, karta kredytowa.
- **Operacje z datą:** wpłata, wypłata (wydatek) i aktualizacja salda (wycena). Rozróżnienie przepływów od wyceny pozwala pokazać **wpłaty netto**, **wynik** i **prostą stopę zwrotu**.
- **Złoto:** masa (g lub uncje trojańskie) i próba. Wartość liczona codziennie z ceny złota NBP.
- **Waluty obce** (EUR, USD, CHF, GBP) przeliczane po średnim kursie NBP.
- **Kredyty:** oprocentowanie i rata, harmonogram spłaty, data spłaty i suma odsetek. Kredyt można powiązać z nieruchomością, co daje **kapitał własny** i **LTV**.
- **Podsumowanie:** majątek netto, aktywa, zobowiązania, aktywa płynne, poduszka finansowa, wykres majątku w czasie i struktura aktywów. Widok można filtrować po osobie albo pokazać tylko wspólne.
- **Wydatki okresowe** (miesięczne, kwartalne, półroczne, roczne) i dochody: ekwiwalent miesięczny (rezerwa celowa), nadwyżka budżetowa i plan płatności na 12 miesięcy.
- **Prognoza:** trend liniowy z historii z orientacyjnym przedziałem, prognoza dla każdego instrumentu oraz kalkulator procentu składanego.
- **Słowniczek** pojęć finansowych wbudowany w aplikację.

## Uruchomienie (Docker Compose)

1. Skopiuj konfigurację i uzupełnij `.env`:

   ```bash
   cp .env.example .env
   ```

   Przy pierwszym starcie zakładane jest konto administratora z `ADMIN_USERNAME` i `ADMIN_PASSWORD`. Po zalogowaniu aplikacja wymusi zmianę hasła.

2. Utwórz katalog na dane z właścicielem UID 1000 (kontener działa jako ten użytkownik):

   ```bash
   mkdir -p data
   ```

3. Dodaj usługę do swojego `compose.yaml` (przykład w [compose.example.yaml](compose.example.yaml)) i uruchom:

   ```bash
   docker compose up -d --build home-budget
   ```

   Aplikacja nasłuchuje na porcie `8000` w kontenerze. W przykładzie jest wystawiona na hoście jako `8090`.

### Domena w sieci lokalnej (Pi-hole + Nginx Proxy Manager)

- **Pi-hole** → *Local DNS → DNS Records*: `budzet.dom` → IP serwera z dockerem.
- **Nginx Proxy Manager** → *Proxy Hosts → Add*:
  - Domain: `budzet.dom`
  - Scheme `http`, Forward Hostname `home-budget` (nazwa kontenera, jeśli NPM jest w tej samej sieci dockera) albo IP hosta. Forward Port `8000` (dla IP hosta: `8090`).
  - Włącz *Block Common Exploits*.

### Zarządzanie z linii poleceń

```bash
docker compose exec home-budget python -m app.cli reset-password <login>
```

```bash
docker compose exec home-budget python -m app.cli create-admin <login>
```

### Kopia zapasowa

Wszystkie dane są w katalogu `data/`: baza `home-budget.db` i klucz sesji. Spójną kopię bazy w trakcie działania zrobisz poleceniem:

```bash
sqlite3 data/home-budget.db ".backup 'backup-$(date +%F).db'"
```

## Rozwój lokalny

```bash
python3 -m venv .venv && . .venv/bin/activate
```

```bash
pip install -r requirements-dev.txt
```

```bash
export DATA_DIR=./data ADMIN_USERNAME=admin ADMIN_PASSWORD=zmien-mnie-123
```

```bash
alembic upgrade head && uvicorn app.main:app --reload
```

```bash
pytest
```

Zmiana modelu danych: edytuj [app/models.py](app/models.py), a potem wygeneruj migrację:

```bash
alembic revision --autogenerate -m "opis zmiany"
```

## Model danych

| Tabela | Opis |
|---|---|
| `users` | użytkownicy, hash hasła, flagi admin/aktywny/wymagana zmiana hasła |
| `instruments` | instrument finansowy: rodzaj, waluta, właściciel (brak = wspólny), oprocentowanie, rata, powiązanie kredyt↔nieruchomość |
| `entries` | operacje: `deposit` (zwiększa saldo), `withdrawal` (zmniejsza), `valuation` (ustawia saldo). Kwota w walucie instrumentu; dla złota masa czystego kruszcu w gramach. Usuwanie miękkie (`deleted_at`) |
| `recurring_items` | wydatki i dochody okresowe |
| `rates`, `rate_sync` | lokalna pamięć kursów NBP (waluty, `XAU` = PLN za 1 g złota) |

Saldo instrumentu na dany dzień to stan po ostatnim wpisie z tego dnia lub wcześniejszym. Wycena w PLN używa ostatniego notowania NBP nie późniejszego niż ten dzień.

## Bezpieczeństwo

- Aplikacja jest przeznaczona do sieci domowej. Nie wystawiaj jej do internetu bez HTTPS i dodatkowej warstwy, np. VPN.
- Sesja w podpisanym ciasteczku (`SameSite=Lax`), token CSRF w każdym formularzu i limit nieudanych logowań.
- Reset lub zmiana hasła unieważnia wcześniejsze sesje użytkownika.
- Sekrety trzymasz wyłącznie w `.env` i `data/`, które są poza repozytorium.

## Plany

- Postgres jako alternatywna baza (wystarczy `DATABASE_URL` i sterownik).
- Edycja istniejących wpisów, import i eksport CSV.
- Limity wpłat IKE/IKZE z licznikiem wykorzystania w roku.
- Srebro i inne kruszce.
