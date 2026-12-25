# jobtrack

A local job search tracker: a kanban board of job openings, filled automatically
from Telegram channels and by manual import. Everything is stored in CSV files
in `data/`, and the server listens only on `127.0.0.1`.

## Features

- **Kanban board** with drag and drop, from Inbox to Offer, plus notes on each job.
- **Telegram import** on a daily schedule or on demand. Posts are filtered by keyword.
- **Post parsing** into position, company, location and salary. It handles posts
  in both English and Russian.
- **Salary comparison**: known currencies are converted to EUR per month.
- **Filters** by text, location, remote, minimum salary, source and fit.
- **Metrics**: application funnel, jobs by status, average time in each status.

Built with Python, FastAPI, APScheduler and Telethon. The frontend is plain
JavaScript with no build step.

## Quick start

Requires Python 3.12 or newer.

```bash
python3.12 -m venv .venv
.venv/bin/pip install -e ".[dev]"

# demo data, so the board is not empty
.venv/bin/python scripts/seed.py

./run.sh
```

Or just run `./run.sh`: it creates the venv and installs the dependencies itself.
The board opens at http://127.0.0.1:8777

## Telegram setup (optional)

1. Get an `api_id` and `api_hash` at https://my.telegram.org
   (the "API development tools" section).
2. Copy `.env.example` to `.env` and fill in `TG_API_ID` and `TG_API_HASH`.
3. Log in once by QR code (this creates `data/telegram.session`):

   ```bash
   .venv/bin/python scripts/tg_login_qr.py
   ```

4. List the channels you want to follow in `config.yaml`:

   ```yaml
   telegram:
     channels: ["@your_channel"]
   ```

Without a session file the Telegram source is skipped with a warning in the log,
and the rest of the app keeps working.

`.env`, the session file and everything collected in `data/` are listed in
`.gitignore`. Keep the session file private: it gives access to your Telegram account.

## Configuration (`config.yaml`)

| Key | What it does |
|---|---|
| `schedule.cron` | import schedule in cron format (09:00 daily by default) |
| `telegram.channels` | channels to collect posts from |
| `telegram.lookback_days` | how many days back to read |
| `telegram.keywords` | keywords a post must match |
| `sources.*` | turns each source on or off |
| `currency.rates_to_eur` | fixed exchange rates used for salary conversion |

If the last import was more than 20 hours ago, or there has not been one yet,
an import runs as soon as the server starts.

## Sources

- **telegram**: collects channel posts through Telethon.
- **manual**: the "+ Add job" button (link and description).
- **linkedin**: a stub, left as an extension point (`app/sources/linkedin.py`).

## Data

- `data/vacancies.csv`: collected jobs, rewritten by each import.
- `data/statuses.csv`: your statuses and notes, never touched by an import.
- `data/status_history.csv`: status change history (append-only).
- `data/dump_log.csv`: import log.

## Tests

```bash
.venv/bin/pytest
```
