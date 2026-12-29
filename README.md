# Forma · Powered by AutoAI

Your data. Your ideas. Your tools. Forma turns everyday spreadsheets into reusable, customized predictive tools without writing code. It is a working local preview evolved from the Dynamic AutoML Platform college project.

## v0.6 — hosted-beta candidate

Forma now has a tested dual storage architecture. Local installations keep SQLite; hosted beta requires verified-TLS PostgreSQL. The same saved-tool, authentication, history and sharing interfaces run on either database. A Render Free Blueprint, multi-stage Dockerfile, PostgreSQL-enabled CI configuration and deployment verification script are included. **The public deployment is not yet provisioned.** See [the deployment runbook](docs/DEPLOYMENT.md).

The hosted beta restricts uploads and use to small non-sensitive datasets; it adds streaming body limits, persistent usage quotas, HTTPS origin and secure-cookie enforcement, resource caps, and password-confirmed account deletion. The free-plan environment is single-instance and drafts remain transient. New hosted accounts/models are separate from the existing local SQLite collection; no private data is migrated automatically.

## Quick start (Linux Mint)

Requires Python 3.11+ and internet access to install Python packages the first time. The release archive includes the compiled frontend; no Node installation is needed just to preview it.

```bash
bash start.sh
```

Open http://127.0.0.1:8000. Stop with Ctrl+C.

1. Choose **A bakery's next order**, or **Create your own tool** with your own CSV/XLSX.
2. Describe your idea and select **Help me plan my tool** if you need an example record structure. Download a blank CSV template if there is a matched example; fill it with real observations. After upload, open **Define my tool**. Forma suggests an actual outcome and input fields when there is a clear match; select **Use suggested setup**, review or manually change the fields, then train. Ambiguous ideas require a choice instead of silently selecting the last column.
3. Review evaluation results and select **Customize my tool**.
4. In Tool Studio, change the tool title, description, input labels, controls, defaults, output label, and colour. Test a real prediction.
5. Save the tool. **My tools** lets you reopen, use, edit and delete it even after restarting the app. Recent predictions appear alongside it.
   Select **Improve with new data** on a saved tool to train a separate new version from new labeled records. Compatible display labels, controls, defaults, colour and output settings carry forward. Check the matched fields and review the new evaluation before saving. The original model and history remain unchanged.
6. Try **Keep customers coming back** for classification or **Plan your next get-together** for an everyday event-turnout estimator. The survey sample is an optional data-exploration flow. All sample records are synthetic.

## What changed in v0.5 — Accounts & sharing (local release)

- Guest mode remains fully functional. Register or sign in with a username and password; tools saved while signed in belong to that account on this server. Use **Account → Move browser tools** to explicitly move the existing guest collection, including models and history. It is an atomic ownership change, not a duplicate.
- From an account-owned tool, open **Share this tool**, review the data-derived information in its form and confirm consent to publish. Anyone with the unlisted link can use the fitted model without an account. The public form uses opaque field keys and includes the reviewed display design, input categories/ranges/defaults, model name and holdout metric. It does not return the original file, model blob, owner identity, source filename or prediction history. Public predictions do not add to the private history.
- Private edits do not silently propagate to a published presentation. Explicitly replace a link to share the new design, or stop sharing to revoke access. Deleting the tool revokes its link too. A recipient who already saved a screenshot or result still retains that copy.
- Accounts use salted scrypt password hashes, hashed server-side sessions, HttpOnly/SameSite cookies, origin/action-header checks and persisted auth-attempt limits. See [OWASP password storage](https://cheatsheetseries.owasp.org/cheatsheets/Password_Storage_Cheat_Sheet.html) and [CSRF prevention](https://cheatsheetseries.owasp.org/cheatsheets/Cross-Site_Request_Forgery_Prevention_Cheat_Sheet.html) for background. Shared prediction attempts and concurrency are limited in the local process. These are initial safeguards, **not a production security audit**.
- No account or paid service is required for the core experience. This is still a localhost preview; the link works only on the reachable running Forma server, not across the public internet. Password recovery, email verification, cloud storage and managed identity are not included.

### Upgrading from an older preview

Stop the old server first and unpack this archive separately. Start the new version with the same browser, address and data directory (the default remains `~/.local/share/forma`). The existing database schema is extended without changing existing tool records. Before upgrading, close Forma and make a private copy of the entire data directory. Do not share its contents: it contains your fitted models, saved results and account information. Do not run two versions against that database simultaneously.

## What changed in v0.4 — Forma Guide

- Idea-first creation: describe a goal in everyday language. The offline planner matches a limited collection of example patterns, suggests a tool type, example headings and a blank CSV template. It does not fabricate historical records or claim to understand every possible request.
- Setup Guide: uses actual column names, data types and basic local training requirements to recommend an outcome and inputs. It highlights identifiers, non-varying fields, high-cardinality text and late-sounding headings for review. If the goal is ambiguous, it lists possible outcomes instead of choosing an arbitrary last column. Users retain explicit control of the setup and training.
- Optional LLM-assisted column selection, with a deterministic local fallback. No model or service needs to be configured for the default workflow. A small everyday event-turnout sample has been added, using actual synthetic training records.
- Previous regression/classification training, evaluation, model registry, collection and new-version workflow are preserved; the schema and serialized-model dependencies are compatible with the earlier local releases.

### Optional external AI (advanced, entirely opt-in)

You do **not** need a ChatGPT subscription, external service or API key to use Forma's local guidance and AutoML. The optional server-side adapter supports a provider exposing a Chat Completions-compatible JSON endpoint. API access may be billed separately, and availability/retention depend on the provider. The adapter does not select a provider or model for you.

If you already have a compatible provider, set its base URL (including its API-version path, without `/chat/completions`), model identifier and API key in the shell before starting Forma:

```bash
# Replace these placeholders with the values provided by your chosen provider.
export FORMA_AI_BASE_URL="https://YOUR-PROVIDER/v1"
export FORMA_AI_MODEL="YOUR-COMPATIBLE-MODEL-ID"
read -r -s -p "Provider API key: " FORMA_AI_API_KEY; echo
export FORMA_AI_API_KEY
bash start.sh
```

The URL must be HTTPS for remote services; loopback HTTP is also supported for an already-running local compatible server. A remote provider requires a key. The model must accept the Chat Completions request format, including `max_completion_tokens`, and return plain JSON content. Unsupported providers or malformed results fall back to local guidance. Reference: [Chat Completions API protocol](https://developers.openai.com/api/reference/resources/chat/subresources/completions/methods/create). No particular live provider is configured or verified in this release. A local model can require significant RAM and compute; it is not needed on a low-spec laptop.

After upload, open **Define my tool → Optional external AI**. Review your idea and column headings for sensitive information. Only after actively checking consent and pressing **Ask external AI** does the backend send the idea and column names, types, and eligibility flags. It does not send filenames, dataset rows, example values, category labels, row counts, trained artifacts, predictions or browser collection keys. Provider credentials are server-only and never included in UI responses. Requests are bounded (one in flight, six per workspace per hour, 30 globally per hour; local process memory), no automatic retries, limited response size and network timeouts. Limits are not production quotas.

The assistant can only propose IDs corresponding to existing columns and the supported regression/classification task. Its proposal is checked against actual schema eligibility, input/target separation, distinct fields and basic engine preparation. It cannot execute arbitrary generated code, fabricate fields, train automatically or modify records. Invalid, unavailable or timed-out responses return local guidance. Names and descriptions cannot prove that data is appropriate or available before the outcome. Always review the suggested inputs.

To disable external AI, stop the server, unset `FORMA_AI_BASE_URL FORMA_AI_MODEL FORMA_AI_API_KEY`, and restart. Do not commit keys, include them in screenshots, or expose the local app publicly.

## What changed in v0.3

AutoAI now compares up to eight candidate configurations (including gradient boosting, extra trees, tuned linear/forest variants and bounded numeric interactions), with a simple baseline. The search is CPU-only, uses three training-only cross-validation folds, and evaluates the selected model on a separate set. Repeated input combinations stay together across folds and holdout; the split is not chronological. The results page explains held-out evidence, actual baseline comparison, input usefulness, and ways to improve. These are deterministic data-guided recommendations, not LLM output. The displayed test error distribution and classification success are historical evidence, not individual prediction confidence.

Existing v0.2 tools remain usable with their original model and original metrics; training a new version is necessary to use the upgraded engine. The model store and browser collection keys have not changed. Do not run different versions on the same port simultaneously.

## Local collection and privacy

Saved tool designs, fitted models, evaluation summaries and the latest 20 prediction outputs per tool are stored on the computer in SQLite (`~/.local/share/forma/tools-v1.sqlite3`, or under `$XDG_DATA_HOME/forma`; override the folder with `FORMA_DATA_DIR`). Raw upload files and prediction input values are not persisted; fitted models and summaries can nevertheless contain information learned from the data. Unfinished drafts expire after one hour of inactivity. A local browser token identifies your collection; use the **same browser profile and http://127.0.0.1:8000** when reopening the application. Clearing browser site data or changing the browser/URL can make the collection inaccessible. Signed-in collections belong to the account, not the browser token. There is no password recovery, cross-server synchronization or cloud storage yet.

Local mode is a preview with local account authentication; hosted beta adds PostgreSQL and secure cookies, but is not a fully audited production authentication service. Cookies are HTTP-only and local HTTP is deliberately used; a public deployment requires HTTPS and secure cookies. The database is not encrypted and contains serialized, server-trained Python model objects. Never open an untrusted Forma database or expose this server publicly. Do not upload sensitive information or rely on predictions for high-stakes decisions. No external API is used by default; if explicitly enabled and consented to, only the idea and column metadata are sent to the configured provider as described above.

## Develop

```bash
# From project root, after start.sh installed the environment:
cd backend
../.venv/bin/python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
# In a second terminal, from project root:
cd frontend
npm ci
npm run dev
```

Open the Vite URL printed by npm. Vite proxies /api to the local backend. Run `npm run build` after changes to update the compiled one-origin frontend. Test shared links using the built app at port 8000.

## Optional container and automated checks

The included Dockerfile builds a single-instance, non-root local preview with a persistent SQLite volume. Docker is optional; the normal startup script is quicker on a low-spec laptop. If Docker is installed:

```bash
docker build -t forma:0.6 .
docker run --rm -p 127.0.0.1:8000:8000 -v forma-data:/data forma:0.6
```

Keep the port mapping restricted to localhost. The named volume keeps accounts and tools after the container stops. It is separate from your native local collection. The Dockerfile was prepared but not built/run in the verification environment (Docker unavailable). GitHub Actions workflow `.github/workflows/ci.yml` runs SQLite and real PostgreSQL backend tests and the TypeScript/production build once this directory is the repository root. The workflow definition was checked locally; it has not yet been executed on GitHub.

## Test

```bash
.venv/bin/python -m pip install -r backend/requirements-dev.txt
(cd backend && ../.venv/bin/python -m unittest discover -s tests -v)
(cd frontend && npm ci && npm run build)
```

Run the reproducible, fictional-data model comparison with `python scripts/benchmark.py` using the backend environment. The restricted original model families and expanded search use the same validation splits.

For browser tests install Playwright and Chromium in a test environment containing the backend requirements, then run `python scripts/browser_smoke.py`. It starts and restarts an isolated local server and temporary database by default. Set `CHROME` to a custom Chromium binary if needed; use `FORMA_QA_DIR` for screenshot output. An optional `FORMA_URL` points to an existing test server (without restarting it); never run against a real user collection. Run `python scripts/guide_browser_smoke.py` to exercise actual HTTP requests to a fake loopback provider with consent and invalid-response fallback; it never uses a real LLM service. Run `python scripts/account_browser_smoke.py` to exercise guest migration, accounts, sharing, restart and revocation. See [verification](docs/TEST_RESULTS.md).

## Working capabilities

- CSV/XLSX ingestion with 5 MiB, 10,000 row and 50 column bounds.
- Descriptive statistics, basic data-quality checks, record preview, category counts, correlation finding.
- Export original data or a deduplicated copy; text formula injection mitigation on CSV export.
- Idea planner with header-only templates, actual-schema suggested setup and manual alternative selection. Optional validated LLM-assisted setup with opt-in metadata boundary and deterministic fallback.
- CPU-only bounded model/parameter search with up to eight configurations and a baseline; three-fold cross-validation on training data, grouped validation of repeated input profiles, held-out evaluation of the selected model; preprocessing fitted inside training folds.
- Held-out baseline comparison, CV fold spread, per-class counts or regression error distribution, permutation-based global input usefulness (on sufficiently sized, narrow test sets), and evidence-based improvement guidance.
- One bounded-concurrency in-memory training worker; real candidate-by-candidate progress and queued/running/completed/failed status.
- Schema-generated predictor with input range warnings and category validation.
- Tool Studio with validated customization and model-backed test predictions that do not add to history.
- Saved tool library with search, type filtering, editing, deletion, durable models and recent prediction output history. Models do not need retraining on reopen. New-version training is opt-in and keeps the original saved tool unchanged.
- Private browser-scoped guest and account-scoped local collections with optional explicit migration, hashed ownership keys, revision checks, model integrity and sklearn version checks; no model import. Local limits: 30 tools per browser, 12 MiB per serialized model, 120 MiB total serialized model storage.
- Account-owned unlisted sharing, independent no-account prediction page, explicit snapshot publication/rotation/revocation, public prediction history isolation.
- No simulated results, no generated performance claims.

## Not yet implemented

Managed authentication with email verification/recovery/MFA, separate private model artifact object storage, provisioned public internet hosting of shared tools, in-place retraining or full model lineage/version management, persistent training jobs, live external provider integration verification, conversational multi-turn assistant, calibrated per-prediction uncertainty, forecasting/time-based evaluation, large-scale hyperparameter optimization (e.g. Optuna), SHAP, cancellation/strict wall-clock training deadline, production-grade quotas, automated deployment, multi-instance operation, comprehensive security and accessibility audit. Current tools are tabular numeric estimators and categorical predictors, not unrestricted app generation.

See [architecture and migration](docs/ARCHITECTURE.md). This source is separate from and does not alter the original uploaded archive or its Git history.
