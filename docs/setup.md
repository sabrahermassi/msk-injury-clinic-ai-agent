# Set up and run

Requires Python 3.12+, [uv](https://docs.astral.sh/uv/), Node.js 22+, [Docker Desktop](https://www.docker.com/products/docker-desktop/) and [Ollama](https://ollama.com).

**Set up once**

```bash
git clone https://github.com/sabrahermassi/msk-injury-clinic-ai-agent.git
cd msk-injury-clinic-ai-agent
uv sync
(cd api && npm install)
(cd web && npm install)
ollama pull qwen3.5:4b
ollama pull nomic-embed-text
ollama pull llama-guard3:8b
cp .env.example .env   # then set RATE_LIMIT_KEY in .env: the app does not start without it
docker compose up -d --wait
uv run --env-file .env python -m app.ask_notes.setup_db
```

**Optional, recommended: a writer user.** By default the service connects as the database owner, who can also change the schema. To run it as a user that can change rows only: in `.env`, add `ADMIN_DATABASE_URL=` with the value `DATABASE_URL` has now, then set `DATABASE_URL` to `postgresql://injury_writer:<a password you pick>@localhost:5432/injury_ai`, and run `setup_db` again. It creates the user. The same way, `WORKER_DATABASE_URL` with its own user (`injury_worker`) and password gives the PDF worker a user with only the rights it needs. See the [data model](redesign/data-model.md#database-roles).

**Test database**, once, before you run the Python tests. They write and delete rows, so they refuse a database whose name does not end in `_test`.

```bash
docker compose exec db createdb -U injury injury_test
```

Then make a file named `.env.test` (git ignores it) with these two lines:

```
DATABASE_URL=postgresql://injury:injury@localhost:5432/injury_test
READER_DATABASE_URL=postgresql://injury_reader_test:reader-test@localhost:5432/injury_test
```

Keep the name `injury_reader_test`: Postgres users are shared by all databases on the server, and the tests set this user's password. With the app's own reader, they would break the app's database questions, so they refuse a reader whose name does not end in `_test`.

**Eval database**, once, before you run an eval. The evals run only on made-up notes, so they refuse a database whose name does not end in `_eval`.

```bash
docker compose exec db createdb -U injury injury_eval
```

Then make a file named `.env.eval` (git ignores it): a copy of `.env`, with the database name changed to `injury_eval` in `DATABASE_URL`, `READER_DATABASE_URL` and, if you set them, `ADMIN_DATABASE_URL` and `WORKER_DATABASE_URL`. Change nothing else in those lines: Postgres users and their passwords are shared by all databases on the server. Load the made-up notes:

```bash
uv run --env-file .env.eval python -m app.agent.golden_run --load
uv run --env-file .env.eval python -m app.rag_evals.load_notes
```

The test and eval databases hold only made-up data. If `setup_db` says a migration changed after it was applied to one of them (for example after you switched branches), drop that database and create it again.

To test a server for hosting, with made-up data only: [server test](redesign/server-test.md).

**Start**, each in its own terminal:

| Terminal | Command                                         | Runs                 |
| -------- | ----------------------------------------------- | -------------------- |
| 1        | `docker compose up -d --wait`                   | Postgres 5432, Phoenix 6007 |
| 2        | `uv run --env-file .env fastapi dev app/api.py` | Python AI, port 8000 |
| 3        | `cd api && npm run dev`                         | TS API, port 3000    |
| 4        | `cd web && npm run dev`                         | React, port 5173     |
| 5        | `uv run --env-file .env python -m app.ask_notes.worker` | The PDF worker |

Open http://localhost:5173.

An uploaded PDF waits until the worker reads it, so without terminal 5 it stays on "Waiting". Run one worker process only; `--workers 3` takes 3 jobs at once, but at most 2 PDFs are parsed at a time and the model reads one at a time.

To see whether the app can answer, ask `http://localhost:3000/api/ready`. It says `ready`, or `not ready` when the database, Ollama, a model or the worker is missing. The part is named in the Python terminal's log, and by `http://localhost:8000/ready`. `/api/health` only says that the TS API is running.

A PDF that fails for a temporary reason (the model or the database is down) is tried 4 times. After that it is a dead job, kept 30 days. Fix the cause, then list the dead jobs and start them again:

```bash
uv run --env-file .env python -m app.ask_notes.dead_jobs list
uv run --env-file .env python -m app.ask_notes.dead_jobs start 12
uv run --env-file .env python -m app.ask_notes.dead_jobs start --code model_down
```

**Traces of the live app (optional).** [Phoenix](https://docs.arize.com/phoenix) shows each question's steps, with their times, errors and time to the first word. A trace holds ids, numbers and fixed names, never text. One older than 30 days is deleted at Phoenix's next clean-up.

1. Start it: `docker compose up -d --wait phoenix`.
2. In `.env`, set `PHOENIX_ENDPOINT=http://127.0.0.1:6007/v1/traces`, then restart the AI service and the PDF worker.
3. Open http://127.0.0.1:6007 and pick the project `mskquery`. Traces sent before the rename are under `injury-journal`.
4. In Settings, under data retention, change the default policy's schedule to `0 * * * *` (every hour). Phoenix's own schedule is Sundays at midnight UTC, and a run missed while the computer is off is not made up.
5. To find one question, take the request id the page shows with an error, and filter the spans with `'3f2a9c1e' in attributes['request_id']`.

The Phoenix on port 6006 is another one: it shows [test runs](agent/README.md), with their text, on made-up data only.

On a server, Phoenix listens on that server only, with its login on:

1. In the `.env` next to `docker-compose.yml`, set `PHOENIX_ENABLE_AUTH=true` and `PHOENIX_SECRET=` to a long random string (`openssl rand -hex 32`), then start it.
2. From your computer: `ssh -N -o ExitOnForwardFailure=yes -L 6008:127.0.0.1:6007 <you>@<server>`, and open http://127.0.0.1:6008 (6007 on your computer is your own Phoenix).
3. Log in as `admin@localhost` with the password `admin`, and choose a new one.
4. Set the clean-up schedule there too. In Settings, make a system API key, put it in `.env` as `PHOENIX_API_KEY`, and restart the AI service and the PDF worker.

## Update the database

After an update that adds a migration (a new file in `app/core/migrations/`), stop the app, make a backup, then run the setup command again. It applies only what is missing.

The backup holds your health notes, so it is saved outside the repository, in a folder only you can open. It does not hold the PDF files, which stay in `data/docs/`.

```bash
(
  set -e
  umask 077
  mkdir -p ~/injury-backups
  chmod 700 ~/injury-backups
  BACKUP=~/injury-backups/injury_ai-$(date +%Y-%m-%d-%H%M%S).dump
  docker compose exec -T db pg_dump -U injury -Fc injury_ai > "$BACKUP.part"
  docker compose exec -T db dropdb --if-exists -U injury injury_backup_check
  docker compose exec -T db createdb -U injury injury_backup_check
  docker compose exec -T db pg_restore -U injury -d injury_backup_check --exit-on-error < "$BACKUP.part"
  docker compose exec -T db psql -U injury -d injury_ai -Atc "SELECT count(*) FROM notes"
  docker compose exec -T db psql -U injury -d injury_backup_check -Atc "SELECT count(*) FROM notes"
  docker compose exec -T db dropdb -U injury injury_backup_check
  mv "$BACKUP.part" "$BACKUP"
  echo "Backup ready: $BACKUP"
)
```

It stops at the first error. It also restores the backup into a spare database, because a backup that was cut off can still look complete. Go on only if it ends with `Backup ready` and the two numbers (your notes, and the notes in the backup) are the same. A file ending in `.part` is a backup that failed: delete it. Then:

```bash
uv run --env-file .env python -m app.ask_notes.setup_db
```

**Restore**, only if something went wrong. Stop the app first. The backup goes into a new database, so nothing is lost if it is damaged. It uses your newest finished backup and prints its name. To use another one, change the `BACKUP` line:

```bash
(
  set -e
  BACKUP=$(ls -t ~/injury-backups/*.dump | head -1)
  echo "Restoring $BACKUP"
  docker compose exec -T db dropdb --if-exists -U injury injury_restored
  docker compose exec -T db createdb -U injury injury_restored
  docker compose exec -T db pg_restore -U injury -d injury_restored --exit-on-error < "$BACKUP"
  docker compose exec -T db psql -U injury -d injury_restored -Atc "SELECT count(*) FROM notes"
  echo "Restore finished"
)
```

Only if it ends with `Restore finished` and the count is right, swap the two. Both names change together or not at all. The replaced database stays as `injury_replaced`:

```bash
docker compose exec -T db psql -U injury -d postgres -c "ALTER DATABASE injury_ai RENAME TO injury_replaced; ALTER DATABASE injury_restored RENAME TO injury_ai"
```

Then go back to the code from before the update, or run `setup_db` again.

**Who may call the app.** Both services refuse a request that comes from another website, before they look at the session. Two optional settings change the lists, with the same names in both services:

| Setting | Default | What it holds |
| --- | --- | --- |
| `ALLOWED_HOSTS` | `localhost,127.0.0.1` | The names the services may be opened under, without a port |
| `ALLOWED_ORIGINS` | `http://localhost:5173,http://127.0.0.1:5173` | The web pages that may call them |

The first address in `ALLOWED_ORIGINS` is the one in the invite and reset links. An `http://` address that is not this computer can't log in: the session cookie needs HTTPS there.

A setting replaces its default list, so repeat the defaults you still need. An empty setting means the default. For example, to add your own domain:

```
ALLOWED_HOSTS=localhost,127.0.0.1,mskquery.example.com
ALLOWED_ORIGINS=http://localhost:5173,https://mskquery.example.com
```

The AI service reads them from `.env`. The TS API does not read `.env`, so set them in its terminal too. This check stops websites in a browser, not other devices: a program can send any Host it likes. Never set `API_HOST=0.0.0.0`: there is no HTTPS yet, so your network could read the session and the notes, whatever these lists say.

**Limits.** One person or a script can't take the whole model or keep guessing passwords. Over a limit the app says which one and when to try again.

| What | Limit |
| --- | --- |
| Questions | 1 at a time, 20 in 5 minutes, 200 a day, per user |
| Summary requests | 100 in 5 minutes, 500 a day, per user |
| Emergency guard model | 1 at a time, 40 in 5 minutes, per user; over it the phrase lists still check |
| Saved notes | 100 a day, per user (a save you confirm is counted, never refused) |
| PDFs | 20 uploads a day; 200 files and 500 MB kept, per user |
| Patients' PDFs | 1,000 uploads a day per staff member; 5,000 files and 5 GB kept, for all patients together |
| Wrong passwords | 5 in 15 minutes per email, 20 per network address |
| Invite and reset links | 20 tries in 15 minutes per network address |

A crisis message is never limited, and a medical warning is always shown. The terminal chat, the MCP server, owner commands and the Search page have no limits. To change one, set `RATE_LIMIT_<KIND>` in `.env` (the kinds are in `app/core/rate_limits.py`); a wrongly written one stops the app at startup.

Emails and addresses are counted only as an HMAC with `RATE_LIMIT_KEY`, a long random text of your own, and counts are deleted after 24 hours. Updating an older copy: add the key to `.env`, back up, then run `setup_db`.

**Behind a proxy.** Set `TRUSTED_PROXIES` to the number of proxies in front of the TS API, in its terminal: it does not read `.env`. Unset, every visitor has the proxy's address, so one person's wrong passwords can block the log in for everyone for 15 minutes. Set it only when a proxy is really there, or a visitor can choose their own address.

## Commands

| Command                                        | What it does                              |
| ---------------------------------------------- | ----------------------------------------- |
| `docker compose up -d` / `docker compose down` | Start / stop Postgres and Phoenix (data is kept) |
| `uv run --env-file .env.test pytest -q -rs`    | All Python tests, and the skipped ones    |
| `uv run mypy app tests`                        | Python type checks                        |
| `uv run ruff check app tests`                  | Hidden errors, unused code, banned calls  |
| `cd api && npm test && npm run typecheck`      | TS API tests and type checks              |
| `cd web && npm run build && npm run lint`      | React build and lint                      |
| `scripts/unused.sh`                            | Code that nothing uses                    |
| `cd web && npm run test:e2e`                   | The browser test, with fake API answers   |
| `scripts/check.sh`                             | All the checks above, and what failed     |

**Accounts** are by invite only, and the app opens on Log in. To start: make an invite, open its link and choose a password. A link works once. Send it yourself, to its owner only. A user can delete their account and everything in it from Settings, at the bottom of the sidebar:

| Command | What it does |
| --- | --- |
| `uv run --env-file .env python -m app.clinic.manage --help` | Clinic staff, patients and who sees whom. Run `python -m app.ask_notes.setup_db` once first |
| `uv run --env-file .env python -m app.core.accounts invite` | Prints a link to make one account, good for 7 days |
| `uv run --env-file .env python -m app.core.accounts reset <email>` | Prints a link to choose a new password, good for 1 hour |
| `uv run --env-file .env python -m app.core.accounts end-sessions <email>` | Logs that user out everywhere |
| `uv run --env-file .env python -m app.core.accounts move-data demo <email>` | Gives every note, PDF, fact and question-log row of `demo` to that account, all or nothing, and prints counts. Audit rows stay with `demo`. Back up and stop the app first |
| `uv run --env-file .env python -m app.core.audit_report --user <email>` | Who did what: 50 rows at a time, newest first, ids only. Also `--from`, `--to` (days) and `--page`. No `--user`: everyone |

Before the first browser test, download its browser once: `cd web && npx playwright install chromium`.

What each page is called and does: [feature map](feature-map.md). In Claude Code, `/run-app` starts the app on the made-up notes and takes screenshots; it needs the eval database above.

Project-specific commands (benchmarks, indexing, experiments) are in each project's README.
