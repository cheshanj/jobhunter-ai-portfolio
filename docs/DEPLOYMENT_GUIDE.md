# Deployment Guide

## Supported Hosted Mode: Private Single User

The supported hosted topology is one application container, persistent SQLite storage, and one
permitted owner email. The container binds to `127.0.0.1:8080` by default so an HTTPS reverse proxy
or hosting platform can terminate TLS in front of it. Public multi-user mode remains unsupported.

1. Copy `.env.private.example` to `.env.private`.
2. Set `PRIVATE_OWNER_EMAIL` to the only account that may register, sign in, reset a password, or
   complete OAuth. That owner is automatically an admin.
3. Set a 32+ character `AUTH_SECRET_KEY`, the external HTTPS `AUTH_BASE_URL`, the same explicit
   `CORS_ALLOW_ORIGINS`, Google credentials, and SMTP credentials.
4. Register `{AUTH_BASE_URL}/api/v1/auth/google/callback` in Google Cloud.
5. Run from PowerShell:

```powershell
.\scripts\deploy-private.ps1
```

The script validates Compose and the environment, builds and starts the container, waits for its
health check, then runs strict private-deployment and hosted Google OAuth readiness checks inside
the deployed container.

The Compose stack persists:

- SQLite under the `jobhunter_data` named volume.
- Generated documents and online database backups under `jobhunter_outputs`.
- Retained resume uploads under `jobhunter_uploads`.
- Model artifacts from the host's `./models` directory, mounted read-only.

The stack also runs the official FlareSolverr container for Craigslist challenge handling. The app
uses `http://flaresolverr:8191` on the private Compose network; host-local development uses
`CRAIGSLIST_FLARESOLVERR_URL=http://127.0.0.1:8191`. Port 8191 binds only to loopback. Leave
`CRAIGSLIST_PROXY_URL` blank unless you have a trusted forward-proxy provider; public free proxies
can observe traffic and are not added automatically.

The application image installs the CPU-only PyTorch wheel before the sentence-transformer stack.
This keeps the private deployment capable of loading verified relevance artifacts without bundling
unused CUDA libraries.

Do not run `docker compose down -v`; `-v` deletes the persistent volumes. The normal update flow is
to pull the new source and rerun `deploy-private.ps1`. Use the in-app admin backup before upgrades.

Keep `PRIVATE_BIND_ADDRESS=127.0.0.1` when the reverse proxy runs on the same host. Set it to
`0.0.0.0` only when a managed platform or firewall provides the HTTPS/private ingress boundary.
The application container itself does not terminate TLS.

An unset `PRIVATE_OWNER_EMAIL` preserves local development behavior, but strict private deployment
readiness fails. Changing the configured owner immediately invalidates sessions belonging to the
old email.

## Role System

JobHunter AI has two roles: `user` and `admin`.

- `user`: manages own jobs, resumes, profile, and applications.
- `admin`: lists users, changes roles, and deactivates accounts in Settings.

Server-side rules:
- Non-admin users receive `403` on admin routes.
- Last active admin cannot be demoted or deactivated.
- Admins cannot change their own role.
- Admin deactivation requires password re-entry.

## Google OAuth Smoke Readiness

Run this after setting `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, and `AUTH_SECRET_KEY` in `.env`:

```bash
python main.py deploy google-oauth --strict
```

This check intentionally ignores SMTP, PostgreSQL, and non-Google OAuth providers so Google can be verified first.

## Deployment Readiness CLI

Run this after setting environment variables, before exposing the deployment:

```bash
python main.py deploy readiness --strict
```

Use `--json-output` when a deployment script needs machine-readable readiness status. In private
mode, strict readiness requires the owner restriction, HTTPS origin/cookies, explicit CORS, Google,
and SMTP, while accepting persistent SQLite. Public mode continues to require PostgreSQL runtime
support. Secret values are never printed.

PostgreSQL is not implemented in the application data path yet. The repositories still use
`sqlite3`, the PostgreSQL driver is not installed, portable migrations are incomplete, and no
PostgreSQL integration suite exists. A `postgresql://...` value therefore sets
`postgres_configured=true` but leaves `postgres_supported=false` and public readiness blocked.

## Production Checklist

- `AUTH_SECRET_KEY` is 32+ random characters.
- `AUTH_BASE_URL` is the production origin.
- `AUTH_COOKIE_SECURE=true`.
- `CORS_ALLOW_ORIGINS` lists explicit production origins. `*` is rejected because authenticated requests use credentials.
- SMTP is configured for password reset.
- PostgreSQL adapter, driver, portable migrations, SQLite migration path, and integration tests are implemented before public multi-user deployment.
- `PUBLIC_DEPLOYMENT_ENABLED=true` only after all readiness items pass.

Roles do not replace HTTPS, database isolation, provider credential setup, or strong secrets. Until
PostgreSQL runtime support is complete, use SQLite only for local/private operation and do not treat
a successful URL parse or environment-only readiness check as deployment proof.

## Data Retention

The privacy setting named **Inactive resume/upload retention days** applies to inactive resume
records and files retained under the user's upload directory. **Generated output retention days**
applies to generated-artifact records and owned files under `outputs/`. Cleanup runs lazily when
privacy settings are viewed or saved; there is no scheduled retention worker. This cleanup does
not delete scraped jobs or the user's active resume record.
