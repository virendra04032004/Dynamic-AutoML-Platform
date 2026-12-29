# Deployment verification — v0.6 public beta

On 29 December 2026 the hosted release passed GitHub Actions after the Render port and health-probe fix. The suite includes 43 backend tests, including two isolated PostgreSQL integration tests and health-probe regression coverage, plus the frontend production build.

Live verification on the deployed HTTPS endpoint:
- Both /api/health and /api/ready passed; the hosted process connected to PostgreSQL using verified TLS.
- Homepage, registration and secure session cookie, actual bakery sample training, custom tool save and inference passed.
- An independent signed-out visitor used a published tool and could not access its private owner collection.
- Signing out and back in preserved the saved model and prediction history, with matching inference.
- The temporary account and tool were deleted and the share link revoked.

Restart persistence has been exercised in isolated local and PostgreSQL tests; a live restart persistence check remains pending. No comprehensive production security or load audit is claimed.

---

# Verification — v0.6 hosted-beta candidate

Tested in the build environment, not on the Lenovo laptop or on a paid/public cloud.

- **41 backend tests passed** in one run against SQLite and an actual temporary PostgreSQL server, including all 34 v0.5 tests. PostgreSQL API end-to-end test trained a real model, saved it as a guest, claimed it into an account, made a signed-out shared prediction matching the original, reopened the registry after transient state was cleared, and deleted the account, verifying model/history/share/session/identity rows were removed. Concurrent PostgreSQL quota test verified three permitted events out of eight and preserved the limit after reopening the store.
- Hosted-policy test simulated HTTPS ingress with origin enforcement, secure cookies, HSTS, signed-out sample access, and signed-in upload gating. Configuration tests reject missing PostgreSQL/HTTPS settings and weaker database TLS modes. Streamed oversize requests are rejected even without Content-Length.
- TypeScript and Vite production build passed. Chromium revisited the complete guided creation, training, results, editing, saving, prediction, new-version, filtering and deletion flows. New account deletion browser flow succeeded. Both browser suites reported zero uncaught JS errors, including mobile overflow checks.
- Representative synthetic beta-limit regression (2,500 rows, 16 inputs, approximately 240 encoded features) selected Extra trees in 14.61 s; process peak RSS 176,572 KiB (about 172 MiB). One synthetic run, not a concurrency or Render performance benchmark; cgroup/process overhead and higher-load behavior remain unverified.
- Docker and GitHub Actions definitions checked locally; Linux/Python 3.12 constraints generated from verified installed dependency versions. Docker engine unavailable; no remote CI run, Neon account, Render build or public URL yet. PostgreSQL integration ran on temporary loopback TCP, not a remote TLS provider. The verified-TLS configuration is covered by policy tests but needs live deployment validation. No formal security audit or load test. Free-tier usage limits and service availability may change.

## Previous v0.5 verification


- TypeScript and Vite production build passed.
- 34 backend tests passed: 31 prior tests and three new account/sharing integration tests covering authentication, cookie/session hashing and persistence, guest migration, workspace/account isolation, request protections, explicit publication, identical real model inference, no private history writes, snapshots, rotation, revocation and deletion.
- Chromium: all prior model, guided creation and collection flows completed again; additional account/sharing acceptance flow confirmed guest-to-account migration with history, persistent session/link after restart, signed-out view isolation, matching predictions, re-login and revocation, 390px mobile overflow checks and zero uncaught JavaScript errors.
- Actual v0.4 archive migration: trained and saved a bakery model with the previous release, then opened that database with v0.5, retained the existing history, moved it to a new account and got the identical prediction.
- Dockerfile and GitHub workflow added as deployment preparation; Docker was unavailable and the workflow has not run on GitHub. No public deployment, cloud storage, real password recovery or full security audit.

## Previous v0.4 verification

Tested in the build environment, not on the user's Lenovo laptop.

- Frontend: TypeScript strict check and Vite production build passed.
- Backend: 31 automated tests passed, including all 20 existing tests and 11 guide tests. New coverage: example templates and unknown ideas, numeric/categorical schema recommendations, non-last-column outcome, identifier and late field exclusions, ambiguity, minimum data requirements, workspace authorization, validated remote result, request metadata boundary and secret handling, invalid/malformed selections, missing provider, timeout and local fallback, rate limits, safe configuration, and actual training of the new synthetic event sample against its baseline.
- Chromium: idea planning, blank CSV heading-only download, explicit local suggestion application, outcome not last, record ID exclusion, and existing sample / training / results / studio / saving / history / server restart / customization / retraining / deletion flows; mobile checks at 390px and zero uncaught JavaScript errors.
- Separate loopback mock-provider Chromium test: verified zero provider calls before consent, metadata-only HTTP request after consent, valid suggestion, apply, per-request consent reset, invalid-response fallback, no uncaught JS errors. No actual external AI service was called. No live provider/model compatibility, accuracy, account pricing or retention has been verified.
- The v0.3 engine and durable store are unchanged. Existing v0.2/v0.3 saved models retain original predictions and summaries.

Offline guide uses explicit heuristics and curated examples; it is not a general-purpose language model. Recommendations are provisional and cannot determine data leakage, causality or predictive accuracy from headings. The new sample data are fictional.

---

## Previous v0.3 engine verification (unchanged)

Tested in the build environment, not on the user's Lenovo laptop.

- Frontend: TypeScript strict check and Vite production build passed.
- Backend: 20 automated tests passed, including six new engine tests (identical-profile holdout/CV isolation, measured holdout regression/classification evidence, progress, small-profile rejection, missing data, old summary compatibility). Existing upload/export, validation, tool persistence, editing, preview, delete, device isolation, corrupt artifacts and session tests still pass.
- Chromium acceptance test: measured results and technical details, model-backed Tool Studio, customize, save/use, restart server and reopen identical result, edit, classification, filter/delete, new version using a new labeled CSV with compatible customization preserved, independent custom CSV creation. Zero uncaught JavaScript page errors. Mobile 390px viewport had no horizontal overflow on checked results, studio, saved prediction and library screens.
- Compatibility check: trained and saved a bakery tool using the actual v0.2 archived code, then opened its SQLite store with v0.3. It returned the exact same prediction (5.134 hours displayed) and retained prediction history. Old summaries have no v0.3 evaluation evidence; their original metrics remain.
- v0.3 bakery example displayed 5.183 hours with its own default inputs, both before and after server restart. Its default input values and validation split changed; do not compare this prediction number with v0.2 as an accuracy measure.

## Controlled illustration

Run `python scripts/benchmark.py` with the backend requirements installed. Both strategies use the **same v0.3 train/CV/holdout partitions**. The restriction to the original three model families (baseline, original linear and random forest) is a controlled proxy for v0.2 candidate selection, not a direct comparison with the older release's different split. Winners are chosen by CV, never the holdout. Lower MAE is better; higher balanced accuracy is better.

| Dataset (synthetic) | Metric | Restricted original families | Expanded AutoAI | Simple baseline on same holdout |
|---|---|---:|---:|---:|
| Bakery | MAE (hours) | 0.5044 | 0.4853 | 3.3656 |
| Subscription | Balanced accuracy | 0.7188 | 0.7188 | 0.5000 |
| Nonlinear relationship | MAE | 0.7979 | 0.2797 | 5.5421 |
| Random noise | MAE | 0.7015 | 0.7015 | 0.7015 |

The expanded search selected extra trees for bakery, logistic regression for subscriptions, linear with interactions for nonlinear data, and the baseline for noise. Two improvements and two ties on deliberately limited fictional cases do **not** demonstrate a general accuracy improvement. Scores can worsen on other datasets or splits. Increased search budgets can overfit CV and a single holdout is noisy. The bakery holdout comprises 61 records; at least 80% of absolute errors were at most approximately 0.661 hours. The subscription model got 43 of 60 held-out answers correct; average per-category success was 71.875%.

The local benchmark ran the engine in approximately 0.7–1.1 seconds per synthetic case in this environment (timing varies). This is not a laptop or production performance claim.

Not performed: real-world data evaluation, fresh install on user's laptop, comprehensive accessibility/security audit, full-load benchmarks, time-based validation, cloud deployment.
