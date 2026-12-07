# language-of-computation-week6-assignment-backend

The backend of a small library application for Module 6 of MSAI-5523: **books, members, and loans**.

- **FastAPI** (Python) serves a JSON API on `http://localhost:8000`.
- **PostgreSQL 17** stores the data. It runs in **Docker**, started by `docker-compose.yml`.
- On first start, the API loads the 10,000 books from [`data/books.csv`](data/books.csv) (the goodbooks-10k file from Modules 3 and 4) and adds three sample members.

The frontend lives in [language-of-computation-week6-assignment-frontend](https://github.com/coltping/language-of-computation-week6-assignment-frontend).

**Partner:** I lost my teammate, so Claude (Anthropic's AI assistant) played the role of my partner for this assignment.

---

## Instructions for Claude: run this backend on localhost

> Teammates: from your frontend folder, ask Claude Code *"Run the backend from its README"*. These steps are written for Claude to follow, and work the same on **Mac and Windows**.

The only thing the computer needs is **Docker Desktop**. Python and PostgreSQL do **not** need to be installed: both run inside Docker.

### 1. Make sure Docker is installed and running

```sh
docker --version
docker compose version
docker info
```

- If `docker` is not found, Docker Desktop is not installed. Ask the user to install it from <https://www.docker.com/products/docker-desktop/>.
  - **Mac:** `brew install --cask docker`, then open Docker from Applications.
  - **Windows:** `winget install -e --id Docker.DockerDesktop`. Docker needs WSL 2: if Docker says WSL is missing, run `wsl --install --no-distribution` in an administrator PowerShell, then **restart the computer**.
- If `docker info` fails with *"Cannot connect to the Docker daemon"* or *"pipe ... dockerDesktopLinuxEngine"*, Docker Desktop is installed but not running. Start it and wait until it says *Engine running*:
  - **Mac:** `open -a Docker`
  - **Windows (PowerShell):** `Start-Process "$Env:ProgramFiles\Docker\Docker\Docker Desktop.exe"`

  Then run `docker info` again until it succeeds (this can take a minute).

### 2. Start the database and the API

From this folder (`week6-assignment-backend`):

```sh
docker compose up --build -d
```

This builds the API image, starts PostgreSQL, waits until it is healthy, then starts the API. The first start loads `books.csv`, which takes a few seconds.

### 3. Check that it works

```sh
docker compose ps
curl http://localhost:8000/health
```

`docker compose ps` should list `db` (healthy) and `api` (running), and `/health` should answer `{"status":"ok"}`.
On Windows PowerShell, use `curl.exe` (not `curl`) or `Invoke-RestMethod http://localhost:8000/health`.

Then open in a browser:

| What | URL |
| --- | --- |
| Interactive API docs (try every endpoint) | <http://localhost:8000/docs> |
| OpenAPI description (what the frontend builds against) | <http://localhost:8000/openapi.json> |

If the API is not answering, read its logs: `docker compose logs api`.

### 4. After the backend changes (pull and restart)

When the backend owner says an endpoint changed:

```sh
git pull
docker compose up --build -d
```

### Stop it

```sh
docker compose down        # stop; the data is kept
docker compose down -v     # stop and DELETE all data (books are reloaded on the next start)
```

### Troubleshooting

| Problem | Fix |
| --- | --- |
| `port is already allocated` / `address already in use` on **5432** | Another PostgreSQL is running on this computer. Stop it, or change `"5432:5432"` to `"5433:5432"` in `docker-compose.yml` (the API talks to the database inside Docker, so it keeps working). |
| `port is already allocated` on **8000** | Another program uses port 8000. Stop it. |
| The frontend gets a **CORS** error | The API allows `http://localhost:5173` (Vite's default). If the frontend runs elsewhere, add its address to `CORS_ORIGINS` in `docker-compose.yml` and run `docker compose up -d`. |
| The data looks wrong or old | `docker compose down -v`, then `docker compose up --build -d` to start from a fresh database. |

---

## The API

Everything below is also described, with the exact JSON shapes, at <http://localhost:8000/docs>.

| Method | Path | What it does |
| --- | --- | --- |
| GET | `/health` | `{"status": "ok"}` |
| GET | `/stats` | Counts of books, members, active loans, overdue loans |
| GET | `/books` | Paged list: `{items, total, limit, offset}`. Query: `q` (search title/authors), `available` (`true`/`false`), `sort` (`id`, `title`, `authors`, `year`, `rating`, `popularity`), `limit` (1–100, default 20), `offset` |
| GET | `/books/{book_id}` | One book. Every book has `available: true/false` |
| GET | `/members` | All members, each with `active_loans`. Query: `q` (search name/email) |
| POST | `/members` | Create: `{"name": "...", "email": "..."}`. `409` if the email is taken |
| GET | `/members/{member_id}` | One member |
| PATCH | `/members/{member_id}` | Change `name` and/or `email` |
| DELETE | `/members/{member_id}` | Delete. `409` if the member has any loans on record |
| GET | `/loans` | Loans, newest first, each with its `book` and `member`. Query: `status` (`all`, `active`, `returned`, `overdue`), `member_id`, `book_id` |
| POST | `/loans` | Lend a book: `{"book_id": 1, "member_id": 1, "days": 14}`. `409` if the book is already on loan |
| GET | `/loans/{loan_id}` | One loan |
| POST | `/loans/{loan_id}/return` | Return the book. `409` if already returned |

Each book has one copy: a book on an active loan is not `available` until it is returned. Errors come back as `{"detail": "..."}`.

---

## For the backend owner: develop without Docker for the API

Run only the database in Docker and the API with Python, so code changes reload instantly.

```sh
docker compose up -d db
python -m venv .venv
```

Activate the environment — **Mac:** `source .venv/bin/activate` · **Windows:** `.venv\Scripts\activate`

```sh
pip install -r requirements.txt
fastapi dev app/main.py
```

`fastapi dev` connects to `localhost:5432` by default. Stop the `api` container first (`docker compose stop api`) so port 8000 is free.

### Tests

The tests use a temporary SQLite database, so they need neither Docker nor PostgreSQL:

```sh
python -m pytest -v
```

## Files

| File | Purpose |
| --- | --- |
| `app/main.py` | The FastAPI app and every endpoint |
| `app/models.py` | The tables: `books`, `members`, `loans` |
| `app/schemas.py` | The JSON shapes the API accepts and returns |
| `app/seed.py` | Loads `data/books.csv` and sample members on first start |
| `app/database.py` | Connection, from the `DATABASE_URL` environment variable |
| `docker-compose.yml` | Runs PostgreSQL (`db`) and the API (`api`) |
| `Dockerfile` | Builds the API image |
| `tests/test_api.py` | API tests |
