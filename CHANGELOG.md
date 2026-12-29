# Changelog

All notable changes to this project will be documented here.

---

## [0.62.0] — 2026-08-03

### Fixed
- Stopped holding the SQLite write transaction across per-job LLM relevance calls during a scrape, which had locked the database against every concurrent API write for the length of a refresh and surfaced as HTTP 500 `database is locked`.
- Rendered structured certifications through a shared formatter instead of passing records straight to React, which crashed the Profile page with "Objects are not valid as a React child".
- Fixed cover letter generation, `profile show`, and `profile setup` crashing (`TypeError` / `KeyError`) on profiles whose skills use a `name` key or whose certifications are records.
- Stopped DOCX, PDF, and ATS resume exports writing Python dict reprs where certification text belongs.
- Added the missing certifications section to LaTeX resume export, which had silently dropped them regardless of shape.
- Stopped profile validation reporting a malformed profile as complete, and stopped the relevance training export emitting empty skill tokens.

### Added
- Added `candidate_profile/fields.py` as the single owner of canonical `skills` and `certifications` shapes, accepting legacy strings and `name`-keyed records so old rows and hand-edited profile JSON load without a migration.
- Promoted certifications to structured records (`name`, `issuer`, `year`, `credential_id`) with a dedicated Profile editor, typed `ProfileSkill` / `ProfileCertification` API models, and coercing validators.
- Added job catalogue cleanup across all three surfaces: `POST /api/v1/jobs/purge`, `python main.py jobs clean`, and a Settings → Privacy & Data control. Jobs with application, tailoring, or cover-letter history are preserved unless explicitly included, and every purge writes a `jobs.purge` audit event.
- Added `database_busy_timeout_ms` (30s default) so connections wait for background writers instead of failing at sqlite3's 5-second default.

### Changed
- Aligned schema comments, project memory, API contract, README, audit, agent, and changelog metadata to Phase 76 / `0.62.0`.

### Verified
- Full backend suite: 464 passed, 2 skipped.
- Frontend `tsc --noEmit` and production build passed.
- Live checks: `profile show` renders structured certifications, resume export emits formatted certification lines, and job purge deleted 515 stale jobs while preserving tracked history.

## [0.61.0] — 2026-07-19

### Fixed
- Replaced expected browser-bootstrap 401/404 requests with explicit 200/null session and current-resume state endpoints while preserving strict protected-resource contracts.
- Changed Job Feed refresh from a cache-only refetch into a durable background scrape of all active search profiles, with duplicate-run protection, progress, completion counts, and automatic feed reload.

### Added
- Added `GET /api/v1/auth/status` and `GET /api/v1/resume/current` for non-error browser initialization states.
- Added `POST /api/v1/settings/profiles/scrape-active` to run active saved searches sequentially under one user-owned task.

### Changed
- Updated API, frontend, README, audit, agent, and changelog metadata to Phase 75 / `0.61.0`.

### Verified
- Full backend suite: 434 passed, 2 skipped.
- Frontend lint/build and dependency audit passed; Playwright: 17 passed, 7 environment-gated provider smokes skipped.
- Private non-root container build and remote QA workflow passed.

## [0.60.0] — 2026-07-19

### Fixed
- Passed Google's exchanged access token into ID-token verification so the OIDC `at_hash` claim is validated correctly instead of rejecting a valid callback.
- Replaced raw OAuth callback errors with safe recovery redirects that clear stale state and expose only stable, non-sensitive error codes.
- Renamed the internal `profile` package to `candidate_profile` so it no longer shadows Python's standard-library module or breaks PyTorch/Transformers imports.
- Added the missing sentence-transformer runtime dependency so verified local relevance artifacts can load instead of always falling back.
- Capped Playwright at two workers so the axe accessibility scan is not starved by highly parallel browser and backend test runs.

### Added
- Added an accessible sign-in recovery panel with clear explanations, Google retry, and email/password fallback actions.
- Added regression coverage for `at_hash` verification, callback recovery redirects, and the browser recovery experience.

### Changed
- Removed the obsolete duplicate `.claude/CLAUDE.md` and aligned active project, deployment, OAuth, model-training, audit, and version documentation to Phase 74 / `0.60.0`.
- Corrected the Colab scam-model handoff to require the safe JSON vectorizer and describe pickle as a migration-only export that runtime never deserializes.
- Updated the declared JobSpy minimum to match `requirements.txt` and documented browser OAuth redirect error codes in the API contract.
- Kept the private runtime image CPU-only by installing PyTorch from the official CPU wheel index before the sentence-transformer stack.
- Pinned Transformers/regex to the JobSpy-compatible resolver range so Windows, CI, and Docker use the same conflict-free runtime stack.
- Hardened sentence-transformer loading to verified local files with remote code disabled; QA records a scoped exception for the unreachable remote LightGlue advisory until JobSpy supports the fixed regex line.

### Verified
- Full backend suite: 428 passed, 2 skipped.
- Frontend lint/build passed; Playwright: 16 passed, 7 environment-gated provider smokes skipped.

## [0.59.0] — 2026-07-19

### Changed
- Pinned scam classification to the latest Haiku available to the configured Anthropic account, `claude-haiku-4-5-20251001`.
- Updated resume tailoring and cover-letter generation to the latest Sonnet available to the account, `claude-sonnet-5`.
- Added a private FlareSolverr Compose service and set the container/host Craigslist solver URLs without inventing an untrusted forward proxy.
- Updated API, frontend, audit, README, and project-memory metadata to Phase 73 / `0.59.0`.

### Verified
- Anthropic `/v1/models` authentication succeeded with the configured key.
- Minimal Messages API calls succeeded with both configured model IDs.

## [0.58.0] — 2026-07-19

- Removed stale Cloud Run/Railway deployment entry points, the obsolete generated architecture snapshot, and the disconnected pre-MVP design prototype bundle. Current deployment guidance now lives solely in `docs/DEPLOYMENT_GUIDE.md`, `compose.private.yml`, and `scripts/deploy-private.ps1`; current UI decisions live in the production frontend and active audit documents.

### Added
- Added `PRIVATE_OWNER_EMAIL` enforcement across registration, login, active sessions, password reset, and OAuth; the configured owner is automatically an admin.
- Added `compose.private.yml` with persistent SQLite, output, and upload volumes, loopback-first binding, health checks, and container security hardening.
- Added `.env.private.example` and `scripts/deploy-private.ps1` for secret-safe private deployment preflight, startup, health, readiness, and Google OAuth checks.

### Changed
- Deployment readiness now distinguishes private single-user readiness from unsupported public multi-user readiness.
- Private strict readiness requires a configured owner restriction while accepting persistent SQLite.
- Updated deployment docs, UI status, project memory, API metadata, and frontend metadata to `0.58.0` / Phase 72.

## [0.57.0] — 2026-07-19

### Changed
- Deployment readiness now distinguishes a configured PostgreSQL URL from working runtime support.
- Public readiness remains blocked until a PostgreSQL adapter, driver, portable migrations, and integration tests are implemented; production-looking environment values can no longer produce a false ready result.
- Tracking timeline tests use dates relative to the test run so event ordering does not expire over time.
- Deployment, audit, project-memory, API, and frontend version metadata now target `0.57.0`.
- CLI resume retention now follows each account's Privacy setting and never sweeps another user's uploads.

---

## [0.56.0] — 2026-07-19

### Changed
- Added a shared resume upload guard with size and file-signature validation for CLI and web imports.
- Added per-user CLI resume storage, retention cleanup, and ClamAV scanning with explicit failure handling.
- Added a CLI identity guard that requires `CLI_USER_ID` when more than one active account exists.
- API and frontend version metadata target `0.56.0`.

---

## [0.55.0] — 2026-06-02

### Changed
- Added PDF extraction to external resume corpus prep using PyMuPDF.
- Added zip archive scanning for supported CSV, JSON, JSONL, and PDF resume files.
- Updated Colab relevance training docs for PDF and zip corpus intake.
- API metadata, frontend package metadata, README, AGENTS, and CLAUDE now target `0.55.0`.

---

## [0.54.0] — 2026-06-02

### Changed
- Added a SQLite migration that removes the legacy global `UNIQUE(name)` constraint from `search_profiles`.
- Preserved existing search profile rows while keeping the current non-unique `(user_id, name)` lookup index.
- Added regression coverage proving two users can create same-named search profiles.
- API metadata, frontend package metadata, README, AGENTS, and CLAUDE now target `0.54.0`.

---

## [0.53.0] — 2026-06-02

### Changed
- Hardened scraped job description formatting for inline section labels, escaped newlines, HTML line breaks, and inline bullet runs.
- Tightened section heading detection so content such as `2 years office experience` stays as body text.
- Added a focused frontend smoke test for scraped description formatting.
- API metadata, frontend package metadata, README, AGENTS, and CLAUDE now target `0.53.0`.

---

## [0.52.0] — 2026-06-02

### Changed
- Added `notebooks/prepare_external_resume_corpus.py` to normalize and redact external resume-only datasets for optional Colab warmup.
- Added optional `--resume-corpus` warmup support to `notebooks/train_relevance_model.py`.
- Updated Colab relevance training docs for Kaggle/GitHub/Hugging Face resume dataset intake.
- Copied updated relevance training scripts and guide to `G:\My Drive\Projects\jobhunter-ai-colab`.
- API metadata, frontend package metadata, README, AGENTS, CLAUDE, and training docs now target `0.52.0`.

---
## [0.51.0] — 2026-06-02

### Changed
- Replaced stale project audit content with the current Phase 65 risk register.
- Trimmed `USABILITY_AUDIT_TASKS.md` to active audit backlog only.
- Removed duplicate historical audit and implementation-plan docs that were no longer active.
- Removed the stale Phase 4 HTML roadmap artifact from tracked docs.
- API metadata, frontend package metadata, README, AGENTS, CLAUDE, and audit docs now target `0.51.0`.

---
## [0.50.0] — 2026-06-02

### Changed
- Added `python main.py deploy google-oauth` for Google-only OAuth readiness checks.
- Added strict and JSON modes for local Google OAuth smoke readiness without requiring SMTP or public deployment blockers.
- Updated deployment docs and project memory for the Google-first setup path.
- API metadata, frontend package metadata, README, and project memory now target `0.50.0`.

---

## [0.49.0] — 2026-06-02

### Changed
- Added `python main.py deploy readiness` for secret-safe production readiness checks.
- Added JSON output and strict nonzero gating for deployment automation.
- Documented the readiness CLI in deployment docs and project memory.
- API metadata, frontend package metadata, README, and project memory now target `0.49.0`.

---
## [0.48.0] — 2026-06-02

### Changed
- Changed deployment readiness to require Google OAuth only; Apple, Microsoft, and LinkedIn remain optional.
- Fixed displayed OAuth callback URLs to use the stable `/api/v1` prefix.
- Updated OAuth production docs and smoke-test notes for Google-first setup.
- Moved semantic match word limit into typed configuration.
- API metadata, frontend package metadata, README, and project memory now target `0.48.0`.

---

## [0.47.0] — 2026-06-02

### Changed
- Added archive-and-cleanup controls for generated resume and cover-letter history files.
- Added source-scoped generated artifact lookup and safe output cleanup helper.
- Added tests for artifact source lookup and archive cleanup defaults.
- API metadata, frontend package metadata, README, and project memory now target `0.47.0`.

---

## [0.46.0] — 2026-06-02

### Changed
- Verified approved tailored resume exports through the web/API for DOCX, PDF, LaTeX, ATS text, and ZIP bundles.
- Added service coverage for non-DOCX export formats and generated artifact ownership metadata.
- Updated Resume Tailor export buttons to show the selected format.
- API metadata, frontend package metadata, README, and project memory now target `0.46.0`.

---

## [0.45.0] — 2026-06-02

### Changed
- Live-smoked Job Bank and WorkBC adapters against current public responses.
- Added opt-in live government board smoke tests guarded by `RUN_LIVE_GOV_BOARD_SMOKE=1`.
- API metadata, frontend package metadata, README, and project memory now target `0.45.0`.

---

## [0.44.0] — 2026-06-02

### Changed
- Added current-user active session listing for DB-backed auth sessions.
- Added session revocation for individual non-current sessions and all other sessions.
- Added Settings UI for active session review and revocation.
- Added auth/API contract tests for session management endpoints.
- API metadata, frontend package metadata, README, and project memory now target `0.44.0`.

---

## [0.43.0] — 2026-06-02

### Changed
- Added last-admin protection and self-role-change blocking for admin role changes.
- Added admin user deactivation with password re-entry, confirmation, and audit logging.
- Added frontend role-change confirmation and admin deactivation UI.
- Added deployment guidance for roles, secrets, HTTPS, SMTP, PostgreSQL, and public readiness.
- API metadata, frontend package metadata, README, and project memory now target `0.43.0`.

---

## [0.42.0] — 2026-06-02

### Changed
- Gap API responses now expose `semantic_layer`.
- Job Detail Resume Match and Resume Tailor gap views show semantic score and model/fallback layer.
- API metadata, frontend package metadata, README, and project memory now target `0.42.0`.

---

## [0.41.0] — 2026-06-02

### Changed
- Added `relevance/model_loader.py` for verified local sentence-transformer relevance model loading.
- Semantic matching now auto-installs the deep relevance provider when trained artifacts are present, with lexical fallback when absent.
- Model health now reports relevance model artifact status.
- API metadata, frontend package metadata, README, and project memory now target `0.41.0`.

---

## [0.40.0] — 2026-06-02

### Changed
- Added `notebooks/train_relevance_model.py` for Colab sentence-transformer relevance training.
- Added Colab handoff docs for exporting consented relevance labels and training the deep relevance model.
- Added tests for relevance training pair construction and label scoring.
- API metadata, frontend package metadata, README, and project memory now target `0.40.0`.

---

## [0.39.0] — 2026-06-02

### Changed
- Added `training/export_relevance_dataset.py` for consented relevance-label JSONL/CSV export.
- Dataset export joins training events with job, active resume, and profile context only for opted-in users.
- Added export tests proving non-consented users are excluded.
- API metadata, frontend package metadata, README, and project memory now target `0.39.0`.

---

## [0.38.0] — 2026-06-02

### Changed
- Added consent-gated `ml_training_events` storage for future ML/deep learning label collection.
- Save, apply, hide, and view job actions now map to relevance-training labels only when the user has opted in.
- Added repository tests for default-off training event behavior and action label mapping.
- API metadata, frontend package metadata, README, and project memory now target `0.38.0`.

---

## [0.37.0] — 2026-06-02

### Changed
- Added a privacy setting for explicit ML/deep learning training data consent, defaulting personal data use to disabled.
- Settings Privacy & Data now lets users enable or disable use of resume/profile details and job actions in future model training datasets.
- Account export now includes the training-data consent flag.
- API metadata, frontend package metadata, README, and project memory now target `0.37.0`.

---

## [0.36.0] — 2026-06-02

### Changed
- Added `relevance/semantic.py` as an embedding-ready semantic similarity layer for resume/job matching.
- Resume gap analysis now uses the shared semantic scorer and records the active `semantic_layer`.
- Resume rank results now expose `semantic_score` and `semantic_layer` metadata for future model-backed UI/API surfacing.
- API metadata, frontend package metadata, README, and project memory now target `0.36.0`.

---

## [0.35.0] — 2026-06-02

### Changed
- Profile contact fields now include phone country code, country, and postal/ZIP code support.
- Resume import now carries parsed summary, location, skills, work history, education, and certifications into profile suggestions; imported-resume sections stay expanded so parsed data remains visible and editable.
- Job Feed advanced filters now include typed location search, current-location capture, and radius controls; typed locations filter against job city, province, country, raw location, and scrape search location.
- Background task handling now reconciles stale local workers, avoids SQLite score-all progress-update lock contention, prunes older terminal task rows, and keeps the floating task center focused on active work plus the latest terminal state.
- API metadata, frontend package metadata, README, project memory, audit docs, API contract docs, and QA tasks now target `0.35.0`.

---

## [0.34.4] — 2026-06-02

### Changed
- Scam Inspector now has an Unscored tab for jobs that have not yet received a scam score.
- Unscored jobs can be selected individually or all at once and scored with the standard pipeline or forced Claude LLM review.
- Added a typed `/scam/unscored` API endpoint and frontend client method for the unscored queue.
- API metadata, frontend package metadata, README, project memory, audit docs, and QA tasks now target `0.34.4`.

---

## [0.34.3] — 2026-06-02

### Fixed
- Profile Quality now scores required completeness correctly instead of treating optional suggestions as equal blockers.
- Optional-only sections such as Education no longer show a percentage until details are added.
- Empty work history no longer receives accidental title/company credit from an empty-list check.
- Search profile relevance scoring now preserves meaningful short terms such as `HR`, rejects generic-only matches like unrelated assistant roles, still scores when Haiku is unavailable, and refreshes same-profile duplicate rows on rerun.
- Settings Search Profiles now keeps Run/Edit/Delete actions visible in narrow content columns instead of clipping them behind an overflowing table.
- API metadata, frontend package metadata, README, project memory, audit docs, and QA tasks now target `0.34.3`.

---

## [0.34.2] — 2026-06-02

### Changed
- Job Feed filters now default to a compact laptop-friendly toolbar instead of showing every dropdown above the results.
- Board, source, posting age, status, date, salary, and sort controls now live behind "More filters" unless an advanced filter is active.
- Filter spacing and control heights were tightened so more job rows remain visible on laptop screens.
- Scam Inspector now puts score-all, score-selected, and force-LLM controls in the first viewport, collapses diagnostics by default, and moves single-job re-score actions directly below the verdict.
- Text inputs, selects, and textareas now use one consistent focus ring across Job Feed, Scam Inspector, Resume Tailor, Profile, Tracker, and Settings instead of showing a native outline plus component border.
- API metadata, frontend package metadata, README, project memory, audit docs, and QA tasks now target `0.34.2`.

---

## [0.34.1] — 2026-06-02

### Changed
- Background task records now persist countable progress fields for long-running queued work.
- Scam Inspector score-all background batches report "Scored N of M" progress while running.
- The global Background tasks card now renders a compact progress bar and count label when a task has a known total.
- API metadata, frontend package metadata, README, project memory, audit docs, and QA tasks now target `0.34.1`.

---

## [0.34.0] — 2026-06-02

### Changed
- Flattened scraped posting blobs with markdown-style headings now render as readable job detail sections.
- Job Detail now extracts Role Summary, Responsibilities, Qualifications, and Benefits panels when source headings are present.
- Escaped markdown punctuation and inline bullet markers are cleaned for display while the stored raw job description remains unchanged.
- API metadata, frontend package metadata, README, project memory, audit docs, and QA tasks now target `0.34.0`.

---

## [0.33.0] — 2026-06-01

### Changed
- Profile now exposes a completeness/validation score with section-level next actions and Dashboard checklist tie-in.
- Profile JSON import/export is available from the Profile page without exposing raw resume text.
- Resume history can compare imported resume versions with an inline added/removed/unchanged diff.
- Resume matching now blends keyword coverage, duty phrase coverage, and semantic TF-IDF similarity.
- Unsupported resume/profile gaps continue to surface as "Verify before using" items instead of being silently filled.
- Settings password fields now live inside real forms with password-manager autocomplete hints.
- API metadata, frontend package metadata, README, project memory, audit docs, and QA tasks now target `0.33.0`.

---

## [0.32.9] — 2026-05-28

### Changed
- App sidebar is now expandable/collapsible on desktop, with the compact state persisted locally.
- Authenticated user profile access now lives in the sidebar footer as a profile card that routes to `/profile`.
- Mobile keeps the full-width horizontal sidebar navigation even when desktop collapse state is saved.
- API metadata, frontend package metadata, README, project memory, and QA docs now target `0.32.9`.

---

## [0.32.8] — 2026-05-28

### Changed
- Dashboard first-run checklist now sends "Create search profile" directly to the Settings search-profile section and opens the new-profile form.
- Dashboard "Run scrape" now deep-links to the Search Profiles section where saved profile scrape actions live.
- API metadata, frontend package metadata, README, project memory, and QA docs now target `0.32.8`.

---

## [0.32.7] — 2026-05-28

### Changed
- Resume Tailor target job selection now uses a searchable, scrollable job result list instead of a native dropdown with 100+ options.
- Job search filters by title, company, location, city, province, and source board, while result cards show fit/source metadata for faster scanning.
- API metadata, frontend package metadata, README, project memory, and QA docs now target `0.32.7`.

---

## [0.32.6] — 2026-05-28

### Changed
- Resume Tailor is now a fuller workbench with a structured sidebar, workflow navigation, main content panel, and target-job context rail.
- Gap analysis, draft, AI bullets, cover letter, and history views now share consistent panel chrome and use the available workspace instead of narrow fixed-width content.
- API metadata, frontend package metadata, README, project memory, and QA docs now target `0.32.6`.

---

## [0.32.5] — 2026-05-28

### Changed
- The global background task center now hides when there are no queued, running, or failed tasks instead of showing an always-empty floating card.
- Task center copy now labels the panel as "Background tasks" and explains which long-running actions appear there.
- API metadata, frontend package metadata, README, project memory, and QA docs now target `0.32.5`.

---

## [0.32.4] — 2026-05-28

### Changed
- Scam Inspector global score-all batches are now available to authenticated local users, matching single-job and selected-job scoring behavior.
- Added regression coverage for queuing background score-all jobs without admin-only authorization.
- API metadata, frontend package metadata, README, project memory, and QA docs now target `0.32.4`.

---

## [0.32.3] — 2026-05-28

### Changed
- Scam Inspector now guards the global "Score All Unscored" action in the UI for non-admin users, preventing forbidden background score-all requests.
- API metadata, frontend package metadata, README, project memory, and QA docs now target `0.32.3`.

---

## [0.32.2] — 2026-05-28

### Changed
- One-column pages now share left-aligned content wrappers with consistent padding and width constraints across Dashboard, Settings, Profile, and Admin Ops.
- API metadata, frontend package metadata, README, project memory, and QA docs now target `0.32.2`.

---

## [0.32.1] — 2026-05-28

### Changed
- Shared app-shell scroll primitives now back regular pages and fixed split-pane pages, preventing refresh/navigation from trapping vertical scroll.
- Scam Inspector, Resume Tailor, Tracker, Dashboard, Profile, Settings, and Admin Ops now use consistent scroll containers on mobile and desktop.
- API metadata, frontend package metadata, README, project memory, and QA docs now target `0.32.1`.

---

## [0.32.0] — 2026-05-28

### Added
- Resume upload now parses matching details into profile fields and prompts before replacing existing profile values.
- Resume history supports hard delete without deleting profile details, default resume selection, and empty/default-resume edge-case handling.
- Resume parser progress UI shows upload/parse/update stages, and destructive resume actions use the app modal/toast design system instead of native browser dialogs.

### Changed
- Profile resume history expands automatically after upload so the new resume is visible immediately.
- Project docs and package/API metadata targeted `0.32.0`.

---

## [0.31.0] — 2026-05-28

### Added
- GitHub Actions QA workflow runs backend `pytest` on pushes and pull requests to `main` and `qa`.
- `python main.py onboarding run` and `python main.py onboarding update` aliases for the profile setup wizard.

### Changed
- `db/database.py` is now a compatibility shim for connection/init/migration/backup concerns and re-exports domain repository functions instead of duplicating them.
- Missing web profiles are treated as an empty Profile page state instead of an onboarding command error.
- Project docs and package/API metadata now target `0.31.0`.

---

## [0.30.0] — 2026-05-28

### Added
- Centralized configuration coverage now includes task queue mode, scraper delays, Craigslist resilience, resume tailoring bounds, and cover-letter generation bounds.
- Pydantic settings validators now fail fast for invalid CORS origins, cookie SameSite values, task queue mode, ports, delays, and token/size limits.
- Config regression tests verify required secret fail-fast behavior, operator-controlled value validation, and prevent runtime modules from reading environment variables directly.

### Changed
- Runtime modules now consume `config.Settings` / `get_settings()` instead of scattered `os.getenv()` or `load_dotenv()` calls.
- SQLite startup migrations now clean up stale Alembic batch temp tables and avoid fragile `raw_jobs` table rebuilds when dropping deprecated state columns.
- `.env.example`, README, project memory, architecture report, API metadata, frontend package metadata, and QA docs now target `0.30.0`.

---

## [0.29.0] — 2026-05-28

### Added
- Frontend/backend API contract tests now compare React TypeScript client interfaces against FastAPI OpenAPI response schemas for core jobs, scam, settings, resume, applications, and cover-letter flows.
- Contract tests also assert that frontend-consumed endpoints keep the expected response models and array/object containers.
- Playwright E2E smoke coverage now verifies the authenticated app shell and Job Feed rendering against mocked `/api/v1` responses.
- Frontend scripts now include `npm run test:e2e` and `npm run test:e2e:install`.

### Changed
- Added a small Node E2E runner that starts and stops Vite explicitly for reliable Playwright runs on Windows.
- API metadata, frontend package metadata, README, project memory, architecture report, and QA docs now target `0.29.0`.

---

## [0.28.0] — 2026-05-27

### Added
- Scam ML exports now include `models/scam_vectorizer.json`, a deterministic TF-IDF vectorizer state artifact that avoids routine joblib/pickle deserialization at inference time.
- Model health now reports the active vectorizer artifact hash, preferring the JSON artifact while retaining legacy `.pkl` visibility when JSON is absent.
- Regression coverage verifies JSON vectorizer rehydration, hash checking, JSON availability, and legacy `.pkl` fallback behavior.

### Changed
- The scam ML loader now prefers `scam_vectorizer.json` and only loads `scam_vectorizer.pkl` as a logged legacy fallback.
- The Colab training script writes and hashes both the JSON vectorizer and the legacy `.pkl` fallback for migration safety.
- SQLite `init_db()` now passes its active `DB_PATH` into Alembic so tests and alternate local DB paths are migrated in place instead of falling back to the configured default database URL.
- API metadata, frontend package metadata, README, project memory, architecture report, and QA docs now target `0.28.0`.

---

## [0.27.0] — 2026-05-27

### Added
- Auth regression coverage confirming no-account and wrong-password login attempts return the same `invalid_credentials` response envelope.
- Dummy PBKDF2 verification on missing-account login attempts to reduce timing-based account enumeration signals.

### Changed
- Email/password login now returns a generic structured `invalid_credentials` error for all credential failures.
- API metadata, frontend package metadata, README, project memory, architecture report, and QA docs now target `0.27.0`.

---

## [0.26.0] — 2026-05-27

### Added
- Job Bank and WorkBC adapters now log explicit shape-change warnings when expected search/detail fields disappear.
- Craigslist JSON fallback can optionally route requests through `CRAIGSLIST_PROXY_URL`.
- Craigslist JSON fallback can optionally use a FlareSolverr instance via `CRAIGSLIST_FLARESOLVERR_URL`.
- Stable `/api/v1` API prefix with legacy `/api` compatibility during migration.
- Structured API error envelope with machine-readable `error.code` values.
- SQLite-backed background task records plus `python -m api.task_worker` for out-of-process local workers.
- `docs/API_CONTRACT.md` documenting versioning, errors, and task queue modes.

### Changed
- Frontend API client now targets `/api/v1` and parses structured API errors.
- API metadata, frontend package metadata, README, project memory, and QA docs now target `0.26.0`.

---

## [0.25.0] — 2026-05-27

### Added
- First-run checklist on the dashboard for resume import, profile completion, search profile setup, scraping, and job review.
- Global task/status center showing active, failed, and recent background tasks.
- Guided empty states across job feed, profile/resume history, and tailoring workflows.

### Changed
- Loading states now expose accessible status labels.
- API/error banners now use clearer user-facing recovery copy.
- Frontend focus states, keyboard affordances, and laptop/tablet/mobile responsive behavior were tightened.
- API metadata, frontend package metadata, README, project memory, and QA docs now target `0.25.0`.

---

## [0.24.0] — 2026-05-27

### Added
- Admin Ops dashboard for scrape runs, failed scrape drill-down, background tasks, LLM/scoring failures, error audit events, and DB/source stats.
- Admin-only `/api/settings/ops-dashboard` aggregate endpoint.
- Source health per board and result count trend views in the admin UI.
- API key and model/hash health status surfaced in the ops dashboard.

### Changed
- API metadata, frontend package metadata, README, project memory, and QA docs now target `0.24.0`.

---

## [0.23.0] — 2026-05-27

### Added
- Settings search profiles now use a real modal with validation, board checkboxes, remote, job type, radius, and results controls.
- Server-side Settings preferences now store scrape defaults, enabled job boards, export defaults, and API/model preference metadata.
- Resume export controls now read the account-level export default instead of browser-only local storage.
- Privacy cleanup now supports per-artifact-type cleanup with file counts and sizes.
- Backup/restore UX now validates selected backup filenames and shows restore progress state.

### Changed
- Deployment readiness, API/model status, job board settings, provider status, and disconnect controls are consolidated in Settings.
- API metadata, frontend package metadata, README, project memory, and QA docs now target `0.23.0`.

---

## [0.22.0] — 2026-05-27

### Added
- Scam Inspector can score selected rows directly from the table.
- Batch force-LLM review requires explicit `FORCE LLM` confirmation and warns about Claude cost/rate limits.
- Scam/Relevance audit viewer shows recent scoring, override, queue, and relevance actions.
- Source health trends and failed-run drill-down are visible from the inspector.
- Scoring layer copy explains rule, ML, LLM, and manual override meanings.

### Changed
- Scam and relevance actions now write audit events for selected scoring, single scoring, rescore queueing, and relevance refreshes.
- API metadata, frontend package metadata, README, project memory, and QA docs now target `0.22.0`.

---

## [0.21.0] — 2026-05-27

### Added
- Dedicated Job Detail Company and Requirements sections when headed source text supports reliable extraction.
- Richer action status messaging for save/apply/hide/scoring and autosaved notes.
- Source-level duplicate comparison for jobs found across multiple boards.
- Print-friendly Job Detail export view.

### Changed
- Source links now include per-board external IDs and trust source metadata.
- API metadata, frontend package metadata, README, project memory, and QA docs now target `0.21.0`.

---

## [0.20.0] — 2026-05-27

### Changed
- Cleaned up the usability audit so completed Job Feed/detail overlap lives only in the Done list.
- API metadata, frontend package metadata, README, project memory, and QA docs now target `0.20.0`.

---

## [0.19.0] — 2026-05-27

### Added
- Job Feed filters for job type, source trust, posting age buckets, and salary interval.
- Bulk unsave and bulk apply actions.
- Review queue counts beside queue filters.
- Per-row save/unsave, apply, and hide actions with inline feedback.
- Keyboard shortcut help dialog for the feed.
- Virtualized row rendering for larger feed pages.
- Mobile detail-panel mode that transitions to full-detail view with back/close behavior.

### Changed
- Saved views can now be renamed or deleted from the Job Feed filters.
- API metadata, frontend package metadata, README, project memory, and QA docs now target `0.19.0`.

---

## [0.18.0] — 2026-05-27

### Added
- Multi-user data-model plan covering PostgreSQL migration, shared canonical job pools, private user-owned state, and generated artifact ownership.
- `generated_artifacts` metadata for user-owned resume drafts, approved resume exports, and cover-letter exports.
- User-scoped generated-output cleanup and account deletion cleanup based on artifact ownership metadata.
- Account export now includes generated artifact metadata.

### Changed
- `job_sources` remains the canonical per-board duplicate/source metadata model for cross-board URL, salary, trust source, and external ID preservation.
- API metadata, frontend package metadata, README, project memory, and QA docs now target `0.18.0`.

---

## [0.17.0] — 2026-05-27

### Added
- SMTP password reset email delivery when `SMTP_HOST` and `SMTP_FROM` are configured.
- DB-backed auth sessions with `jti` tracking and revocation.
- Session revocation on logout, password reset, and account deletion.
- Provider disconnect safety checks to prevent removing the last usable sign-in method.
- Admin user/role management API and Settings UI.
- Deployment readiness checks for SMTP, PostgreSQL, DB-backed session revocation, and provider callback URLs.

### Changed
- `ADMIN_EMAILS` can bootstrap admin role assignment for newly registered email/OAuth users.
- PostgreSQL readiness is required before public/cloud multi-user deployment is considered ready.
- API metadata, frontend package metadata, README, project memory, and QA docs now target `0.17.0`.

## [0.16.0] — 2026-05-27

### Added
- Linked-provider management API and Settings UI.
- Password change plus password reset-token request/confirm foundation.
- Account JSON export and account soft-delete/deactivation controls.
- Stronger clear-output, backup, and restore confirmations in Settings.
- Audit event storage and audit log viewer for sensitive settings/account actions and scam overrides.
- Deployment readiness checks for OAuth credentials, `AUTH_SECRET_KEY`, `AUTH_BASE_URL`, secure cookies, explicit CORS, and private deployment status.

### Changed
- Public deployment remains reported as private-only until production auth/provider settings are complete.
- Cloud Run docs now list production OAuth callback URLs, Secret Manager guidance, and PostgreSQL/Cloud SQL requirements before multi-user cloud use.
- API metadata, frontend package metadata, README, project memory, and QA docs now target `0.16.0`.

## [0.15.0] — 2026-05-27

### Added
- Per-job document history in Resume Tailor with tailored resume versions and cover letter versions.
- Re-download/re-export actions for generated resume and cover-letter versions.
- Regenerate actions for AI resume bullets and cover letters.
- Approval, pending, and exported status indicators for generated documents.
- Application tracker document attachments for the tailored resume and cover letter used.
- Browser-stored export format defaults in Settings.
- Backend validation that tracker document attachments belong to the current user and job.

### Changed
- Tailored resume exports now record `exported_at` and `export_path`.
- API metadata, frontend package metadata, README, project memory, and QA docs now target `0.15.0`.

## [0.14.0] — 2026-05-27

### Added
- Web Profile page with personal info, target roles, skills, work history, education, certifications, and job preferences.
- Web resume import, resume history, and active resume selection.
- Resume Tailor no-resume state now routes users to `/profile`.
- TF-IDF cosine similarity support in resume matching.

## [0.13.0] — 2026-05-27

### Added
- Manual scam rescore, force LLM review, reset score, and relevance re-rank actions.
- Scam Inspector background scoring for all unscored jobs.
- Board health warning banners and board health API.
- Override history, scam layer badges, relevance score bar, and clearer scam/relevance detail rendering.

## [0.12.0] — 2026-05-27

### Added
- Sectioned Job Detail panel with Overview, Signals, Description, Source Links, Resume Match, Notes, Company Notes, and Timeline.
- Formatted job descriptions with heading/bullet/paragraph detection, link injection, and collapse/expand for long posts.
- Posting age, salary normalization, personal job notes, company notes, source links, and job timeline history.

## [0.11.0] — 2026-05-27

### Added
- Job feed filters for company, posted date range, salary range, remote/hybrid/on-site, applied/not-applied, and review queues.
- Stable job feed sort controls for relevance, salary, posted date, scam score, company, and direction.
- Bulk job selection with save, hide, score, and mark-viewed actions.
- Built-in and user-saved job feed views backed by local storage.
- Toast feedback for bulk actions and keyboard navigation for feed rows.
- Mobile/tablet responsive job feed layout.

### Changed
- API metadata, README, frontend package metadata, and project memory docs now target `0.11.0`.
- Job feed API accepts richer filter/sort parameters and exposes a bulk action route.

## [0.10.0] — 2026-05-27

### Added
- Real web authentication with email/password plus Google, Apple, Microsoft, and LinkedIn OAuth entrypoints.
- HTTP-only cookie sessions, authenticated `/api/auth/me`, login, logout, register, and provider callback routes.
- SQLite auth schema for users, provider identities, per-user job state, and privacy settings.
- Per-user save/hide/view job state while keeping scraped `raw_jobs` shared.
- Per-user LLM-backed route rate limiting.
- Scam override audit metadata for reviewer, timestamp, and prior verdict.
- Settings controls for privacy retention, clear generated outputs, backup/restore, OAuth provider status, and model artifact/hash health.
- Login/register UI with provider logos and mode-specific OAuth button copy.
- Auth regression tests for protected routes and email session flow.

### Changed
- API metadata, README, frontend package metadata, and project memory docs now target `0.10.0`.
- Protected API routes now require an authenticated session instead of the old `current_user_id() == 1` shim.
- Search profiles, resumes, applications, tailored resumes, cover letters, downloads, and exports are scoped through the current user.
- CORS remains local by default but can be explicitly configured with `CORS_ALLOW_ORIGINS`.
- Cloud Run docs now use private deployment guidance and secure auth environment settings.

### Fixed
- Existing SQLite databases now migrate cleanly before new per-user indexes are created.
- Frontend downloads now include credentials so authenticated file exports continue to work.

## [0.9.0] — 2026-05-26

### Added
- FastAPI backend under `api/` with jobs, scam, resume, applications, settings, and cover-letter routers
- Service layer under `services/` for jobs, scam, resume, applications, and cover letters
- Vite React frontend under `frontend/` with job feed, scam inspector, resume tailor, tracker, and settings pages
- Cover-letter generation, edit, approval, and DOCX export workflow
- Stored bullet approval workflow for tailored resumes
- `PROJECT_AUDIT.md` documenting current security issues, technical gaps, edge cases, product gaps, and next tasks
- `Dockerfile`, `.dockerignore`, and `DEPLOY_CLOUD_RUN.md` for Google Cloud Run backend deployment prep

### Changed
- Project version updated to `0.9.0` in README, API metadata, frontend package metadata, and project memory docs
- Phase 4 task list updated to reflect Tasks 3-10 as locally implemented on `qa`
- README project structure and next steps updated for the web app era
- API CORS remains local-only at `http://localhost:5173` until real authentication exists
- API startup now initializes the SQLite schema through FastAPI lifespan for container startup

### Fixed
- Fresh schema now includes `raw_jobs.is_bookmarked`, `cover_letters`, and the cover-letter lookup index instead of relying only on migrations
- Railway/Docker builds now use Python 3.11 and align NumPy to `python-jobspy`'s `numpy==1.26.3` requirement to avoid dependency resolution failures.
- Railway now relies on the Dockerfile `CMD` for port expansion instead of a literal `railway.json` `$PORT` start command.
- Railway startup migration now checks SQLite index metadata safely instead of reading the wrong `sqlite_master` column.
- Railway now builds and serves the React frontend from FastAPI so the public root URL shows the web UI.
- API hardening keeps CORS local-only until real auth exists, serves downloads only from generated outputs, scopes cover-letter mutations through the current-user shim, and warns before LLM resume/cover-letter generation sends PII.
- Resume matching and LLM generation now fail soft on empty/short descriptions, cap oversized prompt text, handle malformed or partial LLM output, avoid export filename collisions, and tolerate common Job Bank/WorkBC response-shape changes.

## [0.8.1] — 2026-05-25

### Changed
- `db/database.py`: added `utc_now_iso()` helper; all `datetime.now(timezone.utc).isoformat()` calls consolidated through it
- `db/database.py`: added `get_scam_list()`, `get_scam_stats()`, `get_ranked_jobs()` helpers; moved raw SQL out of CLI handlers
- `db/database.py`: `_migrate()` now warns when `raw_jobs.hash` UNIQUE index is missing on legacy databases
- `main.py`: added `get_current_user_id()` shim; replaced all 11 hardcoded `user_id=1` literals
- `main.py`: CLI commands (`jobs show`, `profile show`, `resume gaps`, `resume rank`, `resume tailor`, `resume export-draft`, `scam list`, `scam stats`, `scam explain`) now use db-layer helpers instead of inline SQL
- `scam/rule_filter.py`: `HARD_FLAG_THRESHOLD`, `SUSPICIOUS_THRESHOLD`, salary thresholds now read from env vars (`SCAM_HARD_FLAG_THRESHOLD`, `SCAM_SUSPICIOUS_THRESHOLD`, `SCAM_SALARY_UNREALISTIC_THRESHOLD`, `SCAM_SALARY_TOO_HIGH_THRESHOLD`)
- `scam/ml_scorer.py`: `FLAG_THRESHOLD` and model file paths now read from env vars (`SCAM_ML_FLAG_THRESHOLD`, `SCAM_MODEL_PATH`, etc.)
- `scam/llm_scorer.py`: model version changed from snapshot string to alias `claude-haiku-4-5`; error logs no longer include job description text (PII); uses `logging.exception()` for proper tracebacks
- `scraper/runner.py`: `INTER_BOARD_DELAY` now reads from `SCRAPER_INTER_BOARD_DELAY` env var; removed dead `search_profiles` UPDATE in `finally` block; removed unused `board_fail` variable
- `scraper/normalizer.py`: uses `utc_now_iso()` from db layer

---

## [0.8.0] — 2026-05-24

### Added
- Canadian resume export command: `resume export --format pdf|docx|tex|ats|all`
- ReportLab PDF export, ATS-safe plain text export, and Overleaf/moderncv LaTeX export
- Applied-job tracking: `track apply`, `track status`, `track pipeline`, `track follow-up`, `track follow-ups`
- `applied_jobs` table with follow-up dates and application statuses
- `resume rank --include-applied`; applied jobs are excluded by default
- Canada Job Bank (`jobbank`) and WorkBC (`workbc`) scraper sources
- `trust_source` column for government/commercial source tagging
- Phase 4 planning artifacts: `jobhunter-phase4-plan.html`, `PHASE4_TASKS.md`, and `PHASE4_TASK1_BASELINE.md`
- Root `CLAUDE.md` with hard AI-agent rules for terse output, tests before proceeding, and security-sensitive work

### Changed
- Government sources get a lower prior scam risk in the rule scorer.
- Default search profile example now includes `jobbank` and `workbc`.
- Phase 4 Task 1/2 planning docs now reconcile with current `qa` schema: `applied_jobs` and `tailored_resumes` are the canonical application/resume state tables.

### Fixed
- Added forced LLM re-score support for one job at a time: `python main.py scam score --id JOB_ID --force-llm`.

---

## [0.7.0] — 2026-05-23

### Added
- **Relevance filtering** (`relevance/scorer.py`) — every newly scraped job is automatically scored for relevance to its search keywords using a two-stage approach: fast keyword-token overlap (free, no API) → Claude Haiku for borderline cases
- `relevance_score`, `relevance_flag`, `relevance_reason` columns added to `raw_jobs` via auto-migration in `db/database.py`
- `jobs list --relevant` / `--irrelevant` flags — filter the job list by relevance verdict
- `jobs list --keywords "office manager"` — scope relevance filter to a specific search, preventing results from different searches mixing together
- Trained ML model artifacts copied to `models/` — scam ML scoring now active (Random Forest on EMSCAD dataset)

### Fixed
- **Craigslist RSS blocked (403)** — switched fallback scraper from `?format=rss` endpoint (Cloudflare-blocked) to `/jsonsearch/jjj/` JSON API; live Craigslist scraping now works without `pycraigslist`
- **`pycraigslist` not installable on Python 3.13** — `cchardet` dependency fails to build (`longintrepr.h` removed in Python 3.12+); JSON fallback is now the primary path
- **Craigslist jobs false-flagged as scams** — `_rule_no_company` and `_rule_short_description` now skip the penalty for `source_board = craigslist` (company names and descriptions are not available in Craigslist search results)
- **`ModuleNotFoundError: No module named 'docx'`** — `python-docx` was in requirements but not installed; resolved and verified
- **`RequestsDependencyWarning`** — `chardet 7.4.3` exceeded requests' `< 6.0.0` check; removed `chardet` from requirements and uninstalled it (requests uses `charset-normalizer` instead)
- **`AANTHROPIC_API_KEY` typo in `.env`** — double-A prefix prevented Claude API from loading; corrected to `ANTHROPIC_API_KEY`
- **Craigslist test mock missing `.headers`** — `FakeResponse` in `test_craigslist_adapter.py` lacked a `.headers` attribute causing `_fetch_with_retry` to crash; added `FakeHeaders` stub

### Changed
- `scraper/craigslist_adapter.py` — replaced XML/RSS parsing with JSON parsing; removed `xml.etree.ElementTree` import; geo-cluster items (no direct title/URL) are skipped
- `db/database.py` — `init_db()` now calls `_migrate()` to add new columns to existing databases without requiring a manual schema reset
- `db/schema.sql` — added `relevance_score`, `relevance_flag`, `relevance_reason` columns

---

## [0.6.0] — 2026-05-22

### Fixed
- **Infinite loop in `scam score --all`** — failed jobs now receive `scam_score=-1 / scam_layer=error` sentinel so they exit the `WHERE scam_score IS NULL` query and are never re-fetched
- **Scrape broken on all boards** — `python-jobspy 1.1.13` dropped the `verbose` kwarg; removed from `_jobspy_kwargs` in `scraper/runner.py`
- **Resume summary hardcoded as "Administrative professional"** — replaced with `_infer_role_label()` that detects domain (HR, Healthcare, Finance, Software, etc.) from job title and resume text; `"manager"` removed from Product keywords to prevent false matches on "office manager"
- **Double-penalty for missing company** — `_rule_no_location_no_company` split into `_rule_no_location` with separate, smaller weights (+0.10/+0.15) so a missing company is only penalised once
- **DB connection leaks** — all manual `conn = get_connection()` / `conn.close()` patterns in `main.py` replaced with `with db_connection() as conn:` context manager (new helper in `db/database.py`)
- **Craigslist 403 Forbidden** — replaced partial `"Mozilla/5.0 JobHunterAI/1.0"` User-Agent with full Chrome 124 UA string plus `Accept`, `Accept-Language`, `Accept-Encoding`, `Connection`, and `Cache-Control` headers; added `_fetch_with_retry()` with 3 attempts and exponential backoff; added gzip/brotli decompression; improved error messages to distinguish Cloudflare rate-limit from other failures

### Changed
- `scam/llm_scorer.py` — removed dead `delay` parameter from `score_batch()` (throttling is handled inside `score_job()` via `_throttle()`)
- `scam list` and `scam stats` — filter out `scam_layer = 'error'` sentinel rows from all counts and listings
- `scraper/rule_filter.py` — rule registry renamed `_rule_no_location`; `_ROLE_KEYWORDS` in tailor now ordered so specific domains win over the broad admin catch-all

### Added
- **ML model integrity check** — `scam/ml_scorer.py` verifies SHA-256 hashes before loading pickle files; training script (`notebooks/train_scam_model.py`) writes `scam_model_hashes.json` on export
- **Board name validation at CLI** — `scrape` and `profile add` now fail fast with a clear error for unknown board names instead of silently skipping at the runner level
- **Partial index on `scam_score IS NULL`** — `db/schema.sql` gains `idx_jobs_unscored` for faster scoring-loop queries on large datasets

---

## [0.5.0] — 2026-05-22

### Added
- `scraper/craigslist_adapter.py` — optional Craigslist adapter using `pycraigslist` when available and RSS fallback otherwise
- `craigslist` board support in scraper profiles
- Glassdoor location fallback attempts for stricter location parsing
- Free-tier Claude scam scoring configuration and throttling
- `resume rank` job-fit ranking command and tests
- DOCX table text extraction for resumes
- Vectorized ML batch scoring

### Changed
- ML scam feature set now excludes EMSCAD-only `has_company_logo` and `has_questions`
- Colab training script now matches live inference features
- LLM scam scoring falls back for suspicious rule-only jobs when ML artifacts are missing
- JobSpy arguments are board-specific: `country_indeed` is passed only to Indeed and Glassdoor

---

## [0.4.0] — 2026-05-22

### Added
- `resume/ranker.py` — ranks clean jobs by fit score (keyword 65% + phrase 35%)
- `resume/exporter.py` — exports tailoring reports as DOCX
- `resume export-draft` CLI command
- `tests/test_resume_ranker.py`, `tests/test_resume_exporter.py`

### Changed
- Resume tailoring (`resume/tailor.py`) tightened evidence checks — suggestions now require explicit resume support before being surfaced
- `resume/parser.py` hardened against malformed PDF/DOCX inputs

---

## [0.3.0] — 2026-05-22

### Added
- `resume/` module: `parser.py`, `matcher.py`, `tailor.py`
- `resume import`, `resume show`, `resume gaps`, `resume rank`, `resume tailor` CLI commands
- `resumes` table added to SQLite schema
- `tests/test_resume_parser.py`, `tests/test_resume_matcher.py`, `tests/test_resume_tailor.py`

---

## [0.2.0] — 2026-05-22

### Added
- `scam/` module: `pipeline.py`, `rule_filter.py`, `ml_scorer.py`, `llm_scorer.py`, `features.py`
- 3-layer scam detection pipeline (rule → ML → LLM)
- `scam score`, `scam list`, `scam stats`, `scam seed-test` CLI commands
- `notebooks/train_scam_model.py` and `notebooks/COLAB_SCAM_TRAINING.md`
- `models/` directory for trained `.pkl` artifacts
- `scam_score`, `scam_flag`, `scam_reason`, `scam_layer` columns in `raw_jobs`
- `.env.example` with Claude API configuration keys
- `tests/test_rule_filter.py`, `tests/test_ml_scorer.py`, `tests/test_pipeline.py`, `tests/test_features.py`

---

## [0.1.0] — 2026-05-22

### Added
- Initial scraper using `python-jobspy`
- SQLite database with `raw_jobs`, `search_profiles`, `scrape_runs` tables
- `scraper/runner.py` — JobSpy orchestrator with deduplication
- `scraper/normalizer.py` — field standardization, salary normalization, dedup hash
- `db/schema.sql`, `db/database.py`
- `main.py` CLI with `init`, `scrape`, `profile`, `jobs` commands
- Saved search profiles (`config/search_profiles.json`)
- SHA256 deduplication by (title + company + location)
- Support for 5 job boards: Indeed, LinkedIn, Glassdoor, ZipRecruiter, Google
