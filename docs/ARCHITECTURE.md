# Architecture and migration notes

## Decisions
- Working name: Forma; AutoAI identifies the underlying engine. Name not cleared for trademark/domain availability.
- Audience: global English-speaking users; a guided experience instead of chat-first.
- Original source was reviewed. The former React frontend contained stub cleaning/training, hardcoded metrics and mock downloads; the FastAPI + PyCaret endpoint implemented real classification comparison. We retain the fundamental upload → preprocess → compare → train → use concept, but replace placeholder UI and dependency-heavy engine with a small, testable implementation. This is a parallel rebuild, not an in-place patch.
- Preserve original team credit and commit history. The uploaded ZIP had no .git metadata, so no Git history was reproduced; do not replace history with a fresh remote repository.
- Local architecture: React + TypeScript + Vite, TanStack Query for sample retrieval, Recharts loaded on results only, FastAPI route layer, data ingestion/profiling, synthetic samples, training and prediction engine. Dynamic forms use the fitted training schema.
- Local preview keeps draft datasets and training jobs in memory; bounded token ownership, timeout, per-session counts, and a single training worker. It intentionally binds to localhost. Not safe for public deployment without production identity, job lifecycle, durable managed storage and hardened quotas.
- v0.2 is tool-first: discover/create → choose outcome and features → train and evaluate → customize → save → repeatedly use. Data profiling supports tool creation rather than dominating the experience.
- The local SQLite registry persists the reviewed fitted pipeline, UI configuration, evaluation summary, source label, revision and bounded prediction-output history. Separate browser and transient session tokens mean closing a training session does not destroy saved tools. Browser ownership keys are hashed; edits use optimistic revision checks. Numeric and categorical defaults are validated against the fitted schema; a display unit does not transform a result. Model blobs use joblib, SHA256 integrity verification and an exact sklearn version check; do not import external blobs or databases. No original dataset or prediction inputs are stored by the registry. SQLite is deliberately a lightweight local bridge to a future managed storage layer; v0.5 adds local account ownership, not a production authorization system.
- The first engine handles tabular regression and classification only. No time-series forecasting or causal claims. It rejects high cardinality categorical fields and sparse target classes and asks users to avoid future-only/leaky input fields. v0.3 groups identical selected input profiles, but random or profile-grouped splits may still overestimate quality for shared entities, chronological records or proxy features. Data quality, fairness and domain-specific evaluation require additional validation.
- No actual user data is sent to an LLM. Later LLM assistance should be optional, use minimized input, explicit disclosure, and deterministic fallbacks.
- Baseline and model comparison uses CV on training only; holdout reported once for selected model. Exact duplicate selected records are removed prior to splitting. Training schema derived from training subset, not holdout. v0.3 compares bounded model settings and additional model families. No automatic target-based feature selection, unbounded search or Bayesian tuning. Exact input profile hashes are computed only for splitting; equal profiles are grouped if they remain after exact selected-row deduplication. It validates that classes appear in training/test and each CV fold; infeasible datasets fail with actionable guidance. The baseline is fitted separately on the same training set and evaluated on the same holdout. Training progress counts attempted candidates, not elapsed time.
- The reliability view uses held-out MAE/median/80th-percentile absolute errors or balanced accuracy and correct/total by category. Permutation importance is computed on the holdout only for at least 20 test rows and up to 20 fields, two repeats, never used for selection. These numbers describe actual test performance, not confidence or causal influence. Deterministic suggestions detect small test sets, missing values, strongly outcome-linked inputs and failure to beat a simple baseline. They do not establish leakage or prescribe automated remediation.
- New-version workflow reuses compatible presentation settings and matches selected schema fields where possible. The result is a new saved tool with a fresh fitted model, not an overwrite or automatic comparison against old evaluation metrics. Dataset and outcome differences can make scores incomparable. SQLite schema and sklearn pin are unchanged, preserving v0.2 artifacts.

## v0.6 dual storage and deployment architecture

```
Visitor browser (HTTPS on Render or localhost)
    → React / Vite built assets + FastAPI same-origin API
    → request size/concurrency/origin checks
    → account/workspace authorization and bounded engine
    → registry transaction facade
         ├─ SQLite (private local file)
         └─ PostgreSQL over verified TLS (hosted accounts/models/shares)
    → prediction results and explicit share snapshots
```

Hosted configuration fails closed when the exact HTTPS origin or verified PostgreSQL DSN is absent. PostgreSQL uses parameterized SQL with an explicit dialect adapter, a transaction-scoped advisory lock for serialized quota and ownership writes, four bounded concurrent connections, and statement/lock timeouts. Model artifacts are bytea for the initial small pilot; separate object storage is a future capacity improvement. The local schema is additive. Account deletion checks the password and cascades owned artifacts, history, links, and sessions; new account-owned tool writes check owner existence within the serialized write transaction. Hosted training quotas persist in PostgreSQL; transient draft and job state remains single-process. The free-tier runtime does not guarantee availability, isolation at scale, or a hard worker deadline.

Deployment details and limitations: [DEPLOYMENT.md](DEPLOYMENT.md).

## v0.5 account and sharing architecture

```
Browser (guest token OR HttpOnly account session)
  → FastAPI (same-origin mutation checks, ownership validation)
  → SQLite accounts / account_sessions / tools / history / tool_shares
  → Stored server-trained pipeline → model-backed prediction

Unlisted link → public form snapshot → opaque field IDs → pipeline inference
  → only prediction + sanitized warnings; no owner-history writes
```

Account sessions are seven-day random bearer tokens held in an HttpOnly cookie; only SHA-256 digests are persisted. Passwords use independently salted scrypt, bounded derivation concurrency and persisted attempt budgets. Account ownership always takes precedence over the guest-device header. Temporary training workspace tokens are bound to the current account identity; crossing accounts requires a new workspace. Guest-to-account claiming is explicit and atomic. SQLite tables are added with CREATE TABLE IF NOT EXISTS. Login/account switching resets private browser views and workspaces.

Sharing requires a signed-in owner, a matching tool revision and explicit consent. An unlisted 192-bit random slug identifies a reviewed presentation snapshot, not the owner or private tool ID. Private editing does not alter the old snapshot; rotating revokes the old slug. Public input keys are mapped back only within the service, with error and warning sanitization. Public prediction accesses the same fitted model; it never writes prediction history. Deleting a tool cascades to its share record. Categories, ranges, defaults, class outputs and repeated predictions may expose learned information even without returning training records; unlisted links are not confidential access controls. The local app suppresses access logs by default to avoid recording share tokens.

Single-instance, unencrypted SQLite remains deliberate for the free local workflow. No managed identity, cloud data store, web-facing TLS, account recovery/deletion UI, production WAF, abuse prevention at scale, distributed quotas or production job lifecycle is in place. For deployment, replace or harden each of these; do not advertise localhost links as globally available. A Docker multi-stage build and initial GitHub Actions workflow are included as preparation but have not run in their respective environments.

## v0.4 guide architecture

The local guide is independent of the ML engine. `POST /api/guide/idea` creates a curated example plan; `POST /api/datasets/{id}/guide` requires ownership of the transient dataset and calculates eligible tasks/inputs from its actual schema. Names are matched conservatively, with explicit ambiguity and manual selection. No correlations or held-out model scores select suggested input fields. The user must confirm a configuration and separately start training. All prior training and persistence interfaces are unchanged.

The optional adapter is configured only at backend process startup via environment variables. `GET /api/guide/status` reports whether it is configured and the destination host, never the credential. The external button is an explicit per-request consent path. The only user message payload is idea, intent, and column ID/name/type/eligibility metadata. Provider responses are parsed as a strictly typed JSON selection of existing column IDs. No generated prose is trusted or displayed. Invalid types, duplicate or out-of-range IDs, input-target overlap, ID/high-cardinality/late-sounding inputs, incompatibility with requested task, and engine preparation failures trigger deterministic fallback. No model could guarantee correct semantic matches or data leakage detection; users must review.

Network calls are synchronous in FastAPI's worker thread, with one global in-flight call, per-process rolling caps, no automatic retries or redirects, limited response size, and connect/read timeouts. A slow provider can still take longer than a nominal timeout across phases. URLs and credentials cannot be supplied in browser requests. The implementation and test mock speak Chat Completions; actual provider behavior depends on its API/model compatibility. This is local preview engineering, not an internet-facing abuse prevention or privacy-compliance system.

## Directory layout

```
frontend/   React UI, Forma Guide, Tool Studio, collection, API client and design styles
backend/app/   routes, data profiling, samples, idea/schema guide, optional provider adapter, ML engine and SQLite tool registry
backend/tests/   integration and validation tests
docs/   documentation
start.sh   local launch script
```

## Repository history and active development

The original college commit is preserved in `legacy/college-project`. Forma's deployment was validated on `forma-v0.6-beta`; the product release can advance the original repository without rewriting history. The historical migration plan below records the earlier design, not current deployment instructions.

### Earlier migration plan
1. Keep the original repository and archive as a backup; do not force-push.
2. Once the preview is approved, make a new branch in the original cloned repository (e.g. `git switch -c forma-rebuild`).
3. Add this new folder as `forma/` alongside the original frontend and backend. Update root documentation with team acknowledgment and migration notes.
4. Review the changes and commit only source files; never commit environments, uploaded data, credentials, generated model artifacts or build output.
5. Later, after validating the new implementation, retire legacy components in a separate explicitly documented commit.

## Next milestones
1. Polish the guided creation experience with real user feedback; add explicit model lineage and safe validation on fresh real-world records.
2. Production-grade job persistence and worker timeouts, time-series evaluation, richer model selection, tuning and explainability, baseline comparison and uncertainty.
3. Migrate v0.5 local account and tool storage to PostgreSQL/object storage; managed identity/recovery, least-privilege access, explicit migration, and staging isolation tests. Preserve and harden unlisted sharing.
4. Validate the optional provider adapter with an operator-selected real provider; improve guidance from user feedback. No service or paid provider is required for the local workflow.
5. Resource benchmarking, automation, security testing and public beta deployment with real limits.
