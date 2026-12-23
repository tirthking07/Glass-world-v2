# Order Tracking & Payment Ledger PWA

A mobile-first, dual-mode Progressive Web App built with **Flask**, **SQLAlchemy** (PostgreSQL/Neon ready with SQLite fallback), **Flask-Compress**, **Gunicorn (`gthread`)**, and lightweight **Vanilla HTML/CSS/JS**.

## Views
- **`/`** — Mode selector
- **`/customer-app`** — Read-only Customer App (10-digit phone + 4-digit PIN login/signup, 4-step order tracker, 3-number payment summary, 1-tap UPI payment link, and payment ledger)
- **`/owner-app`** — Owner Console (dashboard KPIs, create orders for existing or inline new customers, 1-tap status progression, partial/full payment recording, 1-tap WhatsApp reminders, customer PIN resets, and business/UPI settings)

## Local Development
```bash
pip install -r requirements.txt
python app.py
```
Open `http://localhost:5000`.
- Default Owner Login: username `admin`, PIN `1234` (change immediately in Owner Settings or via environment variables).
- Uses SQLite (`instance/app.db`) automatically when `DATABASE_URL` is not set.

## Environment Variables (Production / Render / Neon)
| Variable | Description | Default |
|---|---|---|
| `DATABASE_URL` | PostgreSQL connection URL (`postgres://` auto-normalized to `postgresql://`) | SQLite fallback |
| `SECRET_KEY` | Flask session signing key | Persisted local key |
| `BUSINESS_NAME` | Initial business name seeded on first run | `Glass & Hardware Works` |
| `BUSINESS_PHONE` | Initial business phone seeded on first run | `""` |
| `UPI_ID` | Initial UPI ID for customer 1-tap payment links | `""` |
| `OWNER_USERNAME` | Initial owner username | `admin` |
| `OWNER_PIN` | Initial owner PIN/password | `1234` |
| `COOKIE_SECURE` | Set `true` for HTTPS-only cookies (auto-enabled when `RENDER` is set) | `false` |

## Production Start Command (`Procfile`)
```bash
gunicorn app:app --worker-class gthread --workers 2 --threads 8 --timeout 60
```

## Running Tests
```bash
python -m unittest discover -s tests -v
```
