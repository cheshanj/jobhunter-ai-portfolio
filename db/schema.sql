-- ─────────────────────────────────────────────
-- JobHunter AI — SQLite Schema
-- ─────────────────────────────────────────────

CREATE TABLE IF NOT EXISTS raw_jobs (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,

    -- Core fields
    title           TEXT NOT NULL,
    company         TEXT,
    location        TEXT,
    city            TEXT,
    province        TEXT,
    country         TEXT DEFAULT 'Canada',

    -- Job details
    job_type        TEXT,          -- fulltime, parttime, contract, internship
    is_remote       INTEGER DEFAULT 0,
    salary_min      REAL,
    salary_max      REAL,
    salary_currency TEXT DEFAULT 'CAD',
    salary_interval TEXT,          -- yearly, hourly, monthly

    -- Description
    description     TEXT,
    description_len INTEGER,       -- word count

    -- Source
    source_board    TEXT NOT NULL, -- indeed, linkedin, glassdoor, etc.
    trust_source    TEXT DEFAULT 'commercial',
    url             TEXT,
    job_id_external TEXT,          -- board's own job ID

    -- Timestamps
    posted_at       TEXT,          -- as reported by board (ISO)
    scraped_at      TEXT NOT NULL, -- when we scraped it (ISO)

    -- Deduplication
    hash            TEXT UNIQUE NOT NULL,

    -- Scam detection (filled by Phase 2)
    scam_score      REAL DEFAULT NULL,
    scam_flag       INTEGER DEFAULT NULL,  -- 0=clean, 1=scam
    scam_reason     TEXT DEFAULT NULL,
    scam_layer      TEXT DEFAULT NULL,     -- rule, ml, llm, override

    -- Override audit trail (populated only when scam_layer='override')
    override_at         TEXT DEFAULT NULL,  -- ISO 8601 UTC timestamp
    override_reason     TEXT DEFAULT NULL,  -- user-supplied reason (same as scam_reason)
    prior_scam_score    REAL DEFAULT NULL,  -- score before override
    prior_scam_flag     INTEGER DEFAULT NULL,
    prior_scam_layer    TEXT DEFAULT NULL,
    override_user_id    INTEGER DEFAULT NULL,

    -- Relevance (filled after scrape)
    relevance_score REAL DEFAULT NULL,
    relevance_flag  INTEGER DEFAULT NULL,  -- 1=relevant, 0=irrelevant
    relevance_reason TEXT DEFAULT NULL,

    -- Status
    is_active       INTEGER DEFAULT 1,     -- 0 if job removed/expired
    is_bookmarked   INTEGER DEFAULT 0,     -- 1 if user saved/bookmarked
    viewed_at       TEXT DEFAULT NULL,     -- ISO timestamp when opened in feed
    applied         INTEGER DEFAULT 0,     -- 1 if user applied

    -- Search context
    search_keywords TEXT,
    search_location TEXT
);

-- ─────────────────────────────────────────────
-- Search profiles — saved search configs
-- ─────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS search_profiles (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id         INTEGER NOT NULL DEFAULT 1,
    name            TEXT NOT NULL,
    keywords        TEXT NOT NULL,
    location        TEXT NOT NULL,
    radius_km       INTEGER DEFAULT 50,
    boards          TEXT NOT NULL,         -- JSON array: ["indeed","linkedin"]
    results_per_board INTEGER DEFAULT 50,
    remote          INTEGER DEFAULT 0,
    job_type        TEXT DEFAULT NULL,     -- fulltime, parttime, contract
    is_active       INTEGER DEFAULT 1,
    created_at      TEXT NOT NULL,
    last_run_at     TEXT DEFAULT NULL
);

-- ─────────────────────────────────────────────
-- Scrape runs — audit log of every run
-- ─────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS scrape_runs (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    profile_name     TEXT NOT NULL,
    started_at       TEXT NOT NULL,
    finished_at      TEXT DEFAULT NULL,
    jobs_found       INTEGER DEFAULT 0,
    jobs_new         INTEGER DEFAULT 0,
    jobs_duplicate   INTEGER DEFAULT 0,
    jobs_cross_board INTEGER DEFAULT 0,    -- same job found on a different board
    jobs_failed      INTEGER DEFAULT 0,
    status           TEXT DEFAULT 'running', -- running, done, failed
    error_msg        TEXT DEFAULT NULL,
    user_id          INTEGER DEFAULT NULL  -- NULL = scheduled/system run
);

-- ─────────────────────────────────────────────
-- Resume profile — imported user resume text
-- ─────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS resumes (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id         INTEGER NOT NULL DEFAULT 1,
    source_path     TEXT NOT NULL,
    file_name       TEXT NOT NULL,
    file_type       TEXT NOT NULL,
    raw_text        TEXT NOT NULL,
    word_count      INTEGER NOT NULL,
    imported_at     TEXT NOT NULL,
    is_active       INTEGER DEFAULT 1
);

-- ─────────────────────────────────────────────
-- Users — one row per user (single-user for now)
-- ─────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS users (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    email           TEXT UNIQUE,
    password_hash   TEXT,
    display_name    TEXT,
    avatar_url      TEXT,
    role            TEXT DEFAULT 'user',   -- 'user' | 'admin'
    is_active       INTEGER DEFAULT 1,
    created_at      TEXT NOT NULL,
    updated_at      TEXT NOT NULL,
    last_login_at   TEXT DEFAULT NULL
);

CREATE TABLE IF NOT EXISTS user_identities (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id          INTEGER NOT NULL REFERENCES users(id),
    provider         TEXT NOT NULL,
    provider_subject TEXT NOT NULL,
    email            TEXT,
    email_verified   INTEGER DEFAULT 0,
    created_at       TEXT NOT NULL,
    last_login_at    TEXT DEFAULT NULL,
    UNIQUE(provider, provider_subject)
);

CREATE TABLE IF NOT EXISTS job_user_state (
    user_id       INTEGER NOT NULL REFERENCES users(id),
    job_id        INTEGER NOT NULL REFERENCES raw_jobs(id),
    is_bookmarked INTEGER DEFAULT 0,
    is_hidden     INTEGER DEFAULT 0,
    viewed_at     TEXT DEFAULT NULL,
    notes         TEXT DEFAULT NULL,
    updated_at    TEXT NOT NULL,
    PRIMARY KEY (user_id, job_id)
);

CREATE TABLE IF NOT EXISTS privacy_settings (
    user_id                  INTEGER PRIMARY KEY REFERENCES users(id),
    retention_days           INTEGER DEFAULT 365,
    generated_retention_days INTEGER DEFAULT 90,
    allow_training_data_use  INTEGER DEFAULT 0,
    created_at               TEXT NOT NULL,
    updated_at               TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS user_settings (
    user_id    INTEGER NOT NULL REFERENCES users(id),
    key        TEXT NOT NULL,
    value      TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (user_id, key)
);

CREATE TABLE IF NOT EXISTS audit_events (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id     INTEGER REFERENCES users(id),
    event_type  TEXT NOT NULL,
    entity_type TEXT,
    entity_id   TEXT,
    summary     TEXT,
    metadata    TEXT,
    created_at  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS ml_training_events (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id     INTEGER NOT NULL REFERENCES users(id),
    job_id      INTEGER REFERENCES raw_jobs(id),
    event_type  TEXT NOT NULL,
    label       TEXT NOT NULL,
    weight      REAL DEFAULT 1.0,
    metadata    TEXT,
    created_at  TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_ml_training_events_user_created ON ml_training_events(user_id, created_at);
CREATE INDEX IF NOT EXISTS idx_ml_training_events_job ON ml_training_events(job_id);

CREATE TABLE IF NOT EXISTS password_reset_tokens (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id    INTEGER NOT NULL REFERENCES users(id),
    token_hash TEXT NOT NULL UNIQUE,
    expires_at TEXT NOT NULL,
    used_at    TEXT DEFAULT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS auth_sessions (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id    INTEGER NOT NULL REFERENCES users(id),
    jti        TEXT NOT NULL UNIQUE,
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    revoked_at TEXT DEFAULT NULL
);

-- ─────────────────────────────────────────────
-- User profiles — skills, experience, preferences
-- Source of truth for all resume tailoring
-- ─────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS user_profiles (
    id                   INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id              INTEGER NOT NULL DEFAULT 1,

    -- Contact
    full_name            TEXT,
    email                TEXT,
    phone                TEXT,
    phone_country_code   TEXT DEFAULT '+1',
    city                 TEXT,
    province             TEXT,
    country              TEXT DEFAULT 'Canada',
    postal_code          TEXT,
    linkedin_url         TEXT,

    -- Current role
    current_title        TEXT,
    years_experience     INTEGER,
    summary              TEXT,

    -- Preferences (JSON arrays)
    preferred_titles     TEXT,      -- ["Office Manager", "Operations Manager"]
    salary_min           REAL,
    salary_max           REAL,
    work_type            TEXT,      -- onsite / remote / hybrid
    preferred_locations  TEXT,      -- ["Vancouver, BC", "Victoria, BC"]

    -- Structured resume data (JSON)
    skills               TEXT,      -- [{skill, years, level}]
    work_experience      TEXT,      -- [{title, company, start, end, location, bullets[]}]
    education            TEXT,      -- [{degree, institution, field, year}]
    certifications       TEXT,      -- [{name, issuer, year, credential_id}]

    -- Raw resume
    resume_raw_text      TEXT,
    resume_file_path     TEXT,

    -- State
    onboarding_complete  INTEGER DEFAULT 0,
    created_at           TEXT NOT NULL,
    updated_at           TEXT NOT NULL,

    FOREIGN KEY (user_id) REFERENCES users(id)
);

-- ─────────────────────────────────────────────
-- Tailored resumes — per-job approval records
-- ─────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS tailored_resumes (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id         INTEGER NOT NULL DEFAULT 1,
    job_id          INTEGER NOT NULL,
    created_at      TEXT NOT NULL,

    -- JSON array of {original, rewritten, change_type, reasoning, status}
    -- status: accepted | rejected | edited | skipped | flagged
    changes_made    TEXT,

    -- JSON gap analysis snapshot from the time tailoring was run
    gap_report      TEXT DEFAULT NULL,

    -- 1 if any critical change (reframed/strengthened/quantified) has status=skipped
    has_unapproved  INTEGER DEFAULT 0,

    exported_at     TEXT DEFAULT NULL,
    export_path     TEXT DEFAULT NULL,
    archived_at     TEXT DEFAULT NULL,

    FOREIGN KEY (user_id) REFERENCES users(id),
    FOREIGN KEY (job_id)  REFERENCES raw_jobs(id)
);

-- ─────────────────────────────────────────────
-- Applied jobs — application pipeline tracking
-- ─────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS applied_jobs (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id      INTEGER NOT NULL,
    job_id       INTEGER NOT NULL REFERENCES raw_jobs(id),
    applied_at   TEXT NOT NULL,
    status       TEXT DEFAULT 'applied',
    -- applied → interviewing → offered → rejected → withdrawn
    notes        TEXT,
    follow_up_at TEXT,
    contact_person TEXT,
    application_url TEXT,
    portal_login_note TEXT,
    interview_date TEXT,
    next_action TEXT,
    follow_up_notes TEXT,
    rejection_reason TEXT,
    updated_at   TEXT NOT NULL,
    UNIQUE(user_id, job_id)
);

-- ─────────────────────────────────────────────
-- Cover letters — per-job generated letters
-- ─────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS cover_letters (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id      INTEGER NOT NULL,
    job_id       INTEGER NOT NULL REFERENCES raw_jobs(id),
    created_at   TEXT NOT NULL,
    content      TEXT NOT NULL,
    approved     INTEGER DEFAULT 0,
    exported_at  TEXT,
    export_path  TEXT,
    archived_at  TEXT DEFAULT NULL
);

-- ─────────────────────────────────────────────
-- Generated artifacts — user-owned exported files
-- ─────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS generated_artifacts (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id        INTEGER NOT NULL REFERENCES users(id),
    artifact_type  TEXT NOT NULL,          -- resume_draft, resume_export, cover_letter
    source_table   TEXT,
    source_id      INTEGER,
    job_id         INTEGER REFERENCES raw_jobs(id),
    file_path      TEXT NOT NULL UNIQUE,
    file_name      TEXT NOT NULL,
    mime_type      TEXT,
    file_size      INTEGER DEFAULT 0,
    created_at     TEXT NOT NULL,
    downloaded_at  TEXT DEFAULT NULL,
    deleted_at     TEXT DEFAULT NULL
);

-- ─────────────────────────────────────────────
-- Background tasks — durable local queue/status records
-- ─────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS background_tasks (
    id          TEXT PRIMARY KEY,
    user_id     INTEGER NOT NULL REFERENCES users(id),
    kind        TEXT NOT NULL,
    label       TEXT,
    status      TEXT NOT NULL DEFAULT 'queued', -- queued, running, succeeded, failed
    payload     TEXT NOT NULL,
    created_at  TEXT NOT NULL,
    started_at  TEXT,
    finished_at TEXT,
    message     TEXT,
    result      TEXT,
    error       TEXT,
    attempts    INTEGER DEFAULT 0,
    worker_id   TEXT,
    progress_current INTEGER DEFAULT NULL,
    progress_total   INTEGER DEFAULT NULL
);

-- ─────────────────────────────────────────────
-- Job sources — one row per (job, board) pair
-- Populated alongside raw_jobs to preserve per-board
-- URLs and salary data that would otherwise be lost
-- when the same job is scraped from multiple boards.
-- ─────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS job_sources (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id           INTEGER NOT NULL REFERENCES raw_jobs(id) ON DELETE CASCADE,
    source_board     TEXT NOT NULL,
    url              TEXT,
    job_id_external  TEXT,
    trust_source     TEXT DEFAULT 'commercial',
    salary_min       REAL,
    salary_max       REAL,
    salary_currency  TEXT DEFAULT 'CAD',
    salary_interval  TEXT,
    scraped_at       TEXT NOT NULL,
    UNIQUE(job_id, source_board)
);

-- ─────────────────────────────────────────────
-- Indexes
-- ─────────────────────────────────────────────
CREATE INDEX IF NOT EXISTS idx_jobs_hash        ON raw_jobs(hash);
CREATE INDEX IF NOT EXISTS idx_jobs_scraped_at  ON raw_jobs(scraped_at);
CREATE INDEX IF NOT EXISTS idx_jobs_source      ON raw_jobs(source_board);
CREATE INDEX IF NOT EXISTS idx_jobs_scam_flag   ON raw_jobs(scam_flag);
CREATE INDEX IF NOT EXISTS idx_jobs_company     ON raw_jobs(company);
CREATE INDEX IF NOT EXISTS idx_resumes_active   ON resumes(is_active);
CREATE INDEX IF NOT EXISTS idx_jobs_unscored    ON raw_jobs(id) WHERE scam_score IS NULL;
CREATE INDEX IF NOT EXISTS idx_applied_jobs_user_status ON applied_jobs(user_id, status);
CREATE INDEX IF NOT EXISTS idx_applied_jobs_follow_up   ON applied_jobs(user_id, follow_up_at);
CREATE INDEX IF NOT EXISTS idx_audit_events_user_created ON audit_events(user_id, created_at);
CREATE INDEX IF NOT EXISTS idx_password_reset_user       ON password_reset_tokens(user_id, expires_at);
CREATE INDEX IF NOT EXISTS idx_auth_sessions_user        ON auth_sessions(user_id, expires_at, revoked_at);
CREATE INDEX IF NOT EXISTS idx_cover_letters_user_job   ON cover_letters(user_id, job_id);
CREATE INDEX IF NOT EXISTS idx_generated_artifacts_user  ON generated_artifacts(user_id, deleted_at);
CREATE INDEX IF NOT EXISTS idx_generated_artifacts_source ON generated_artifacts(source_table, source_id);
CREATE INDEX IF NOT EXISTS idx_job_sources_job          ON job_sources(job_id);
CREATE INDEX IF NOT EXISTS idx_job_sources_board        ON job_sources(source_board);
CREATE INDEX IF NOT EXISTS idx_background_tasks_status  ON background_tasks(status, created_at);

-- ─────────────────────────────────────────────
-- Company notes — per-user notes keyed by company name
-- ─────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS company_notes (
    user_id      INTEGER NOT NULL REFERENCES users(id),
    company_name TEXT NOT NULL,
    notes        TEXT NOT NULL DEFAULT '',
    updated_at   TEXT NOT NULL,
    PRIMARY KEY (user_id, company_name)
);
