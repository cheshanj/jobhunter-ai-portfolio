# Multi-User And Data Model Plan

Last updated: 2026-07-19

## Current Runtime Status

PostgreSQL is a plan, not a supported runtime. Current services and repositories use `sqlite3` and
SQLite-specific SQL, no PostgreSQL driver is declared, the migration set has not been proven portable,
and PostgreSQL integration tests do not exist. `DATABASE_URL=postgresql://...` records configuration
intent only; deployment readiness must remain blocked until the work below is complete.

## Decisions

- Job postings live in one shared canonical pool: `raw_jobs`.
- User-owned state stays separate: saved/hidden/viewed jobs, notes, applications, resumes, profiles, tailored documents, cover letters, search profiles, privacy settings, sessions, and audit events.
- Future scrape profiles should add to the shared job pool by default. This avoids duplicate scam/relevance scoring and lets users benefit from cross-board deduplication.
- Private search profiles are still user-owned. Their search terms and run history are private even when newly discovered jobs become canonical shared rows.
- Per-board job appearances live in `job_sources`, one row per `(job_id, source_board)`, preserving board URL, external ID, trust source, salary range, salary interval, and scrape timestamp.
- Generated files must be represented in `generated_artifacts` so cleanup and downloads can be tied to the owning user.
- Roles remain simple for now: `user` and `admin`. Last-admin protection, self-role-change blocking, admin deactivation re-auth, and audit events are implemented. Before wider multi-user rollout, continue to pair roles with PostgreSQL, secure cookies, provider credentials, and private-by-default hosting.

## PostgreSQL Migration Plan

1. Keep SQLite for local/private mode and add a PostgreSQL adapter selected by `DATABASE_URL`.
2. Introduce versioned migrations instead of relying only on SQLite `CREATE TABLE IF NOT EXISTS` and ad hoc `_migrate()` calls.
3. Build the PostgreSQL schema around the current target model:
   - `raw_jobs` as the shared canonical job table.
   - `job_sources` for per-board metadata and duplicate appearances.
   - `users`, `user_identities`, `auth_sessions`, `password_reset_tokens`, `privacy_settings`, and `audit_events`.
   - User-owned workflow tables: `search_profiles`, `resumes`, `user_profiles`, `job_user_state`, `company_notes`, `tailored_resumes`, `cover_letters`, `applied_jobs`, and `generated_artifacts`.
4. Replace SQLite-specific SQL with portable helpers or dialect-specific query branches where needed:
   - `INSERT OR IGNORE` -> PostgreSQL `ON CONFLICT DO NOTHING`.
   - SQLite partial indexes and datetime expressions -> PostgreSQL equivalents.
   - JSON text columns can remain text initially, then move to `jsonb` after tests cover serialization.
5. Add a one-way SQLite-to-PostgreSQL migration command:
   - Export canonical rows first: users, raw jobs, job sources.
   - Export user-owned rows next with FK checks enabled.
   - Preserve IDs during the first migration to keep local references stable.
   - Validate row counts and sample foreign-key integrity after import.
6. Add CI/local test coverage against PostgreSQL before enabling public multi-user deployment.
7. Only then mark `postgres_supported=true` and gate public deployment readiness on proven PostgreSQL connectivity/migrations, secure cookies, configured OAuth callbacks, SMTP password reset, strong auth secrets, and private-by-default hosting.

## Generated Artifact Ownership

`generated_artifacts` records every generated file that can be downloaded or cleaned up:

- `user_id`: owner.
- `artifact_type`: `resume_draft`, `resume_export`, `cover_letter`, or future artifact category.
- `source_table` and `source_id`: originating record such as `tailored_resumes` or `cover_letters`.
- `job_id`: optional job context.
- `file_path`, `file_name`, `mime_type`, `file_size`.
- `created_at`, `downloaded_at`, `deleted_at`.

Settings cleanup should delete only active artifacts owned by the current user and then set `deleted_at`. Account deletion should remove owned generated files before deactivating the account.

## Follow-Up Work

- Backfill artifact metadata for legacy files already present in `outputs/`.
- Track `downloaded_at` whenever a generated artifact is served.
