# Finance tracker

A personal money tracker for one person in Uzbekistan. Bank card alerts arrive by
themselves, a Telegram bot asks what each payment was for, and a Telegram Mini App
shows where the money went.

It is self-hosted: one small server, one SQLite file, no third-party finance service.

## What it does

- **Collects card transactions automatically.** A scraper reads the alerts a bank
  notification bot sends to your Telegram account. A second card is covered by
  forwarding its SMS alerts from the phone.
- **Asks for a category.** Each new transaction arrives in the bot with category
  buttons. One tap files it. When the last payments at the same merchant were all
  filed the same way, the bot files the new one itself and offers one tap to change it.
- **Takes typed and spoken entries.** Write "spent 20$ cash on dinner" or send a voice
  message. A language model reads it, the bot shows what it understood, and nothing is
  saved until you confirm.
- **Tracks debts.** Reply to a transaction with "split with Ali and Temur" and their
  shares become money they owe you. Loans and repayments keep a balance per person.
- **Recognises transfers.** Money moved between your own cards is linked as one
  transfer and is not counted as spending or income.
- **Watches budgets.** Set a monthly limit per category in the Mini App. The bot
  warns once at 80% of a limit and once when it is passed. A split payment uses only
  your own share of the budget.
- **Sends a weekly summary.** Every Sunday at 20:00 Tashkent time the bot sends the
  week: spending against the week before, top categories, the largest payment and
  income. `/week` shows the same at any time, `/week last` the previous week.
- **Does not lose a message.** If the backend or Telegram was down when a card
  transaction arrived, its message is sent again within about five minutes.
- **Shows it all in a Mini App** with five tabs: Home (this month and balances),
  History (search and filters), Stats (charts), Debts, and Add.

The Stats tab has four charts: spending through the month against last month,
income against spending for up to six months, each category against last month, and
net worth split into cards, cash and dollars. Dollars are converted at the Central
Bank of Uzbekistan daily rate.

Stats also shows the budgets, regular payments (the same merchant paid once a month
for about the same amount, two months in a row or more), and a separate "In dollars"
section for cash spent in dollars. Dollar spending is never converted or added to the
sum figures.

## How it fits together

```
bank alert bot ──> scraper (Telethon) ──┐
                                        ├──> SQLite <── backend (FastAPI + bot)
phone SMS ──> POST /api/ingest/sms ─────┘                  │
                                                           ├── Telegram bot (categories, entries, reports)
                                                           └── /app/  Mini App (Nuxt, static)
                                                               /api/app/*  its data
```

| Folder | What is in it |
|---|---|
| `scraper/` | Reads card alerts from a Telegram chat with your own account and stores them |
| `backend/` | FastAPI app and the Telegram bot, run together as one process |
| `backend/services/` | The logic: transactions, debts, transfers, stats, budgets, regular payments, weekly summary, AI entry, speech, exchange rate |
| `backend/jobs.py` | Background tasks: the Sunday summary and re-sending missed messages |
| `webapp/` | The Mini App: Nuxt 4, Vue 3, Tailwind 4, built to static files |
| `tools/testmode.py` | Runs the Mini App locally against a copy of the database |
| `deploy/` | systemd units, Caddy site, deploy and backup scripts |

Amounts are stored as integers in tiyin (1 sum = 100 tiyin), so there is no
floating-point drift. Amounts in different currencies are never added together
without a rate.

## Running it locally

You need Python 3.12 and Node 22.

```bash
python3 -m venv .venv
.venv/bin/pip install -r scraper/requirements.txt -r backend/requirements.txt

cp backend/.env.example backend/.env    # bot token, your Telegram user id, accounts
cp scraper/.env.example scraper/.env    # Telegram API id and hash, phone number

.venv/bin/python -m scraper.main        # first run asks for the Telegram login code
.venv/bin/python -m backend.main        # API on port 8000 plus the bot
```

The settings are explained in the two `.env.example` files. The ones you must set:

| Setting | Where | What it is |
|---|---|---|
| `BOT_TOKEN` | backend | Token of your bot, from @BotFather |
| `TELEGRAM_CHAT_ID` | backend | Your Telegram user id. Only this user can use the bot and the app |
| `ACCOUNTS` | backend | Your cards and cash accounts, as `name:label` pairs |
| `TELEGRAM_API_ID`, `TELEGRAM_API_HASH`, `TELEGRAM_PHONE` | scraper | Your own Telegram account, from my.telegram.org |

Optional: `OPENROUTER_API_KEY` turns on typed and spoken entries, `INGEST_TOKEN`
turns on the SMS endpoint, and `WEBAPP_URL` adds the Mini App to the bot's menu button.

### The Mini App

```bash
cd webapp
npm ci
npx nuxi generate        # the backend serves webapp/.output/public under /app/
```

Use `npx nuxi generate`, not `npm run build`: the backend serves static files.

The app only shows data when Telegram opens it, because every request must carry
Telegram's signed login data. To work on it in a normal browser, use test mode.

### Test mode

```bash
.venv/bin/python -m tools.testmode --seed                      # invented data
.venv/bin/python -m tools.testmode --copy-of path/to/backup.db.gz
```

Test mode copies the database into `.testmode/` (ignored by git), signs a login with
an invented bot token, and serves the app on `127.0.0.1` only. It prints a URL for
the light and the dark theme. It never opens the real database for writing and
refuses to run on the server's data folder. The production server has no test bypass.

## Tests

```bash
.venv/bin/python -m pytest -q scraper/tests backend/tests
cd webapp && npm test && npm run typecheck
```

## Deployment

Pushing to `main` runs CI (Python tests, Mini App tests, type check, build,
shellcheck). If everything passes, CI deploys with `deploy/deploy.sh`, the same
script as a manual deploy:

```bash
FINANCE_SERVER=root@your.server ./deploy/deploy.sh
```

First-time server setup is `deploy/bootstrap.sh`. On the server:

- code lives in `/opt/finance`, secrets in `/etc/finance/*.env`, and the database
  and Telegram session in `/var/lib/finance`, so a deploy cannot touch data;
- two systemd services run the scraper and the backend;
- a timer takes a compressed database snapshot every night, keeps 14 days, and
  also sends it to the owner's Telegram chat, so losing the server does not lose
  the data;
- when a service fails and stops restarting, the owner gets a Telegram message;
- Caddy exposes only the Mini App, its API and the SMS endpoint. Everything else
  answers 404.

## Security

- The bot answers only the owner's chat.
- The Mini App API checks Telegram's signature on every request, rejects logins
  older than a day, and accepts only the owner.
- The SMS endpoint needs a shared secret and is off when none is set.
- The repository is public, so tests and seeds use invented names, cards and amounts.
  Real account names live in server settings.
