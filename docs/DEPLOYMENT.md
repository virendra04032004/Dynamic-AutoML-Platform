# Deploy Forma v0.6 as a limited public beta

## Why this configuration

The application is a real Python/React application. A static website host cannot run its training API. Use **Render Free web service + Neon Free PostgreSQL** and the provided `render.yaml`. No paid LLM is required. Render's free filesystem is ephemeral and its own free database expires, so do not use either for durable accounts/models. Neon maintains data outside the web process. Free limits and policies can change; recheck before creating a service. See [Render free limits](https://render.com/docs/free), [Render pricing](https://render.com/pricing), [Neon plans](https://neon.com/docs/introduction/plans), and [secure Neon connections](https://neon.com/docs/connect/connect-securely).

Neon stores tool configurations, evaluation summaries, fitted model bytes, accounts, sessions, and small prediction histories. This avoids a second storage service for a low-traffic beta; a larger deployment should move model artifacts to private object storage and keep only metadata in PostgreSQL. This release does not transfer the local SQLite database to Neon. Start the hosted beta with new accounts and fictional examples.

## Three setup steps

1. **GitHub:** publish the contents of the release's `forma/` directory as the root of a branch in your existing repository (or a new repository if you intentionally prefer a fresh one). Preserve the old college project history and team credits. Verify [GitHub Actions](https://github.com/features/actions) passes. Do not commit a database, API key, connection string, local .env, or private data. The Docker build needs source and lockfile, not the compiled frontend.
2. **Neon:** create a free project and database for Forma. Use the direct connection string (not the pooler) from the connection dialog. Set its query parameters to `sslmode=verify-full&sslrootcert=system&channel_binding=require` (retain the original other necessary parameters). Connection strings are credentials. Do not paste them into public chat, a README, GitHub, or screenshots. Set these only in Render's secret environment settings. Use only a dedicated Forma database/role, never an account containing unrelated databases.
3. **Render:** create a Blueprint from the repository and chosen branch: [Render Blueprints](https://dashboard.render.com/blueprints), or create a Free Docker Web Service manually. Confirm plan is Free and there are no paid resources. Set secret `FORMA_DATABASE_URL` to the Neon connection string. The supplied Blueprint sets `FORMA_MODE=beta`, port 8000, and provides a health check. Render supplies `RENDER_EXTERNAL_URL`, which establishes the exact allowed origin. Wait for build and health checks to pass. Start with the generated `onrender.com` URL, not a custom domain. If adding a custom domain, set `FORMA_PUBLIC_ORIGIN` to the exact HTTPS URL and use only that domain; Render health probes must use the configured host.

No secrets are required to run locally: use `bash start.sh`. Hosted beta configuration intentionally fails if a verified-TLS PostgreSQL URL or HTTPS origin is missing. Do not change this to SQLite on Render.

## Verify before sharing publicly

- Run `python scripts/check_hosted.py https://YOUR-SERVICE.onrender.com` from any computer. This checks TLS, hosted-beta mode and database readiness.
- Visit Discover, train a synthetic example as a guest, create an account with a unique test password, save a tool, publish a link, and use it in a signed-out/private browser. Ensure the recipient cannot see the private collection or history.
- Restart/redeploy the service. Sign in again and verify the exact saved tool and shared link still work. Draft datasets and in-progress/unsaved training jobs are intentionally temporary and will be lost on wake/restart.
- Try custom non-sensitive CSV data while signed in. Verify that a signed-out upload is refused. Delete the test account and ensure its tool link is revoked.
- Check Render logs and RAM, CPU usage, Neon storage, compute and egress. Start with just a handful of testers. Close registrations by setting `FORMA_REGISTRATION_OPEN=false` if usage or abuse exceeds expectation. Suspend the service rather than accept an unexpected paid upgrade.
- Record the public URL and verify all of the above before listing it in a resume or LinkedIn post.

## Beta safeguards and compromises

Hosted mode restricts files to 1 MiB, 2,500 rows, 20 columns, 16 model input fields and 256 estimated encoded features. Guest access supports the synthetic examples; own spreadsheets require sign-in. Account collections are limited to 10 tools (guest collections 2); fitted model blobs 2 MiB each, 60 MiB combined. 12 active transient workspaces, 2 datasets per workspace, 16 MiB aggregate reported data-frame memory, 15-minute idle expiry, one training worker with 6 recent active/completed job slots, persistently limited training attempts, and one concurrent prediction. A training time check runs between candidate evaluations; an individual estimator cannot be forcibly terminated yet. These are conservative constraints, not a hard process memory limit. A large request may fail or restart a free instance.

The API enforces a streaming request limit, capped concurrent requests, password attempt limits, same-origin action-header checks, secure cookies and HTTPS origin/host validation, no raw session credentials in storage, no request-path access logs, and a least-data public prediction response. The app does not trust arbitrary forwarded client IP headers; this may group users behind the same gateway, deliberately restricting public beta throughput. Separate database connection and transaction limits are enforced. Account deletion removes the primary database account, models, history, sessions and links; backups may have provider retention policies.

The free tier sleeps, can restart, and has limited compute/network/storage. The health endpoint does not repeatedly wake Neon, while `/api/ready` explicitly checks connectivity. A cold start takes time. No SLA, email account verification/recovery, MFA, distributed training workers, persistent jobs, human moderation, managed identity, large-scale quotas, load/security audit, or real-world ML validation is claimed. Do not use sensitive personal data, medical/financial decisions, or mission-critical use. Sharing reveals data-derived model inputs and outputs; only publish reviewed non-sensitive forms. For a public pilot, review your privacy obligations, provide a support/contact channel, and monitor quotas.

## Rollback

Keep the previous release and never blindly revert an application/database migration. v0.6 preserves the local SQLite schema and adds the resource_events table. For hosted rollback, deploy a previously tested compatible commit via Render, verify the same database, and keep the previous service URL; do not deploy the v0.5 SQLite-only backend against the cloud. If usage or security problems are detected, pause registration and suspend the public service; return to local preview. A restore from database backups requires explicit administrator approval.
