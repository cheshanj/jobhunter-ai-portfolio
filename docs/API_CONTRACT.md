# API Contract

JobHunter AI exposes the stable web API under `/api/v1`.

The legacy `/api` prefix remains available for compatibility, but new frontend
and integration work should use `/api/v1`. Keep breaking response-shape changes
inside a new version prefix instead of changing `/api/v1` in place.

## Error envelope

Errors return a stable JSON envelope:

```json
{
  "error": {
    "code": "not_found",
    "message": "Job 123 not found.",
    "field": "job_id"
  }
}
```

`field` and `details` are optional. Frontend code should branch on
`error.code`, not on the human-facing `error.message`.

Common codes:

| HTTP | Code |
|------|------|
| 401 | `authentication_required` |
| 401 | `invalid_credentials` |
| 403 | `forbidden` |
| 404 | `not_found` |
| 409 | `conflict` |
| 422 | `validation_failed` |
| 429 | `rate_limited` |
| 500 | `internal_server_error` |

`POST /api/v1/auth/login` always returns `invalid_credentials` for email/password
credential failures. Clients must not infer whether an email exists from login
responses; a "create account" prompt should be driven by the user's selected UI
mode, not by a server-side no-account signal.

Browser bootstrapping uses `GET /api/v1/auth/status`, which returns HTTP 200 with
`{ "authenticated": false, "user": null }` when signed out. Strict consumers can
continue using `GET /api/v1/auth/me`, which returns 401 without a valid session.

Resume empty-state views use `GET /api/v1/resume/current`, which returns HTTP 200
with `null` when no resume has been imported. `GET /api/v1/resume/active` retains
its strict 404 contract when an active resume is required.

## Browser OAuth callbacks

`GET /api/v1/auth/{provider}/callback` is a browser navigation endpoint. Successful
callbacks redirect to `AUTH_SUCCESS_REDIRECT` and set the session cookie. Failed
callbacks also redirect there, clear the one-time OAuth state cookie, and add only
the stable `oauth_error` and `provider` query parameters; raw provider tokens and
validation details are never placed in the URL.

Current recovery codes are `access_denied`, `session_expired`,
`token_exchange_failed`, `id_token_invalid`, `account_not_allowed`,
`provider_unavailable`, and the generic `oauth_failed`. The unauthenticated React
shell maps these codes to retry and email/password fallback actions.

## Structured profile sections

`user_profiles.skills` and `user_profiles.certifications` have canonical shapes
owned by `candidate_profile/fields.py`:

```json
{
  "skills": [{"skill": "Medical billing", "years": 2, "level": "advanced"}],
  "certifications": [
    {"name": "CPHR Candidate", "issuer": "CPHR BC & Yukon",
     "year": "2024", "credential_id": "1321722"}
  ]
}
```

`UserProfile` coerces both fields before validation, so legacy plain strings and
hand-edited exports that key skills as `name` are accepted on
`POST /api/v1/resume/profile/import` and normalized rather than rejected.
Entries without a usable name are dropped. Clients should render certifications
through the same field set instead of printing the record.

## Job catalogue cleanup

`POST /api/v1/jobs/purge` deletes stale postings from the shared job catalogue:

```json
{"older_than_days": 30, "keep_tracked": true}
```

`older_than_days: null` clears the entire catalogue. With `keep_tracked` true
(the default) jobs that have application, tailoring, or cover-letter history are
preserved. The response reports `deleted`, `skipped_tracked`, and `remaining`,
and each call writes a `jobs.purge` audit event. `python main.py jobs clean`
exposes the same operation from the CLI.

## Background tasks

Task status is stored in SQLite in `background_tasks`, so the task center and
admin dashboard can show recent queued, running, succeeded, and failed work even
after an API restart.

`POST /api/v1/settings/profiles/scrape-active` queues a sequential refresh of
every active search profile for the signed-in user. If a scrape task is already
queued or running, that task is returned instead of creating a duplicate. The
task result includes aggregate profile and job counts; clients should poll
`GET /api/v1/settings/tasks/{task_id}` and reload job queries after success.

Countable work may also expose `progress_current` and `progress_total` on the
task record. When both are present and `progress_total > 0`, clients can render
determinate progress; otherwise they should keep using the status/message fields.

The task endpoint automatically reconciles stale local worker records, marks
dead workers as failed, and prunes older terminal task records so the floating
task center does not accumulate old succeeded/failed rows. Clients should treat
queued/running tasks plus the newest terminal task as the primary status surface.

Default local behavior is still ergonomic:

```bash
JOBHUNTER_TASK_QUEUE_MODE=thread
```

For an out-of-process local worker, start the API with:

```bash
JOBHUNTER_TASK_QUEUE_MODE=sqlite
```

Then run a worker process from the project root:

```bash
python -m api.task_worker
```

Use `python -m api.task_worker --once` for a single queued task in tests,
scheduled jobs, or debugging.
