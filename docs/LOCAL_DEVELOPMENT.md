# Local development

## Start and test

Use Python 3.12 and Node.js 22 (the tested CI versions). From the repository root:

```bash
bash start.sh
```

The launcher installs Python packages and builds the frontend when necessary. Open http://127.0.0.1:8000. To develop the frontend and API independently, run in separate terminals:

```bash
cd backend
../.venv/bin/python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

```bash
cd frontend
npm ci
npm run dev
```

Run the checks from the repository root:

```bash
.venv/bin/python -m pip install -r backend/requirements-dev.txt
(cd backend && ../.venv/bin/python -m unittest discover -s tests -v)
(cd frontend && npm ci && npm run build)
.venv/bin/python scripts/benchmark.py
```

The PostgreSQL tests require an isolated, disposable PostgreSQL test server with permission to create databases. Never point FORMA_TEST_POSTGRES_URL at a live hosted database. GitHub Actions provisions an isolated PostgreSQL instance. Browser acceptance scripts are in `scripts/`; install Playwright and Chromium in the test environment. They start isolated local test servers by default. Do not run them against a real user collection.

## Optional external AI

The core experience works without an external AI account or API key. The optional server-side assistant uses a Chat Completions-compatible provider. Configure your own provider only after reviewing its API costs and privacy policies:

```bash
export FORMA_AI_BASE_URL="https://YOUR-PROVIDER/v1"
export FORMA_AI_MODEL="YOUR-COMPATIBLE-MODEL-ID"
read -r -s -p "Provider API key: " FORMA_AI_API_KEY; echo
export FORMA_AI_API_KEY
bash start.sh
```

The setup guide sends only the reviewed idea and eligible column metadata when a user explicitly consents; no raw rows, sample values, fitted artifacts or private records are sent. Responses are validated and suggestions fall back to deterministic local guidance when unavailable or invalid. No particular live provider is configured or independently verified. Never commit credentials.

## Local data and migrations

Local mode stores accounts, saved form configurations, fitted pipelines, metrics and limited prediction histories in SQLite under `~/.local/share/forma/tools-v1.sqlite3` by default. Set FORMA_DATA_DIR to choose another directory. Draft datasets and training jobs are temporary. Stop the old server and privately back up the entire data directory before an upgrade. Never share or load an untrusted model store. The local and hosted collections are separate; no private data is automatically migrated.

For historical release details and tradeoffs, see [architecture](ARCHITECTURE.md) and [verification](TEST_RESULTS.md).
