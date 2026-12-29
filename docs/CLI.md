# Command line reference

Run these commands from the repository root after [local setup](../README.md#run-the-full-app). Use fictional candidate data. External requests may incur charges. Only use sources you have permission to access.

All commands are run from the project root as `python main.py <command>`.

---

### Setup

```bash
python main.py init
# Initializes the SQLite database. Safe to run multiple times.
```

---

### Scraping

```bash
# One-off quick scrape (no profile needed)
python main.py scrape --keywords "data analyst" --location "Vancouver, BC"
python main.py scrape --keywords "office manager" --location "Surrey, BC" --boards indeed,linkedin
python main.py scrape --keywords "office manager" --location "Vancouver, BC" --boards indeed,glassdoor,jobbank,workbc
python main.py scrape --keywords "software developer" --location "Vancouver, BC" --remote
python main.py scrape --keywords "nurse" --location "Burnaby, BC" --job-type fulltime --results 30

# All scrape options
python main.py scrape \
  --keywords "project manager" \
  --location "Vancouver, BC" \
  --boards indeed,linkedin,glassdoor \   # comma-separated, no spaces
  --results 50 \                         # results per board (default: 50)
  --radius-km 50 \                       # search radius (default: 50)
  --remote \                             # remote jobs only
  --job-type fulltime                    # fulltime | parttime | contract | internship

# Run a saved profile
python main.py scrape --profile myprofile

# Run all active saved profiles
python main.py scrape --all
```

---

### Profiles

```bash
# List all saved profiles
python main.py profile list

# Add a profile
python main.py profile add \
  --name myprofile \
  --keywords "data analyst" \
  --location "Vancouver, BC" \
  --boards indeed,glassdoor \
  --results 50 \
  --radius-km 50 \
  --remote \
  --job-type fulltime

# Remove a profile
python main.py profile remove myprofile

# Build your resume/profile source of truth
python main.py onboarding run
# Alias: python main.py profile setup
```

---

### Viewing Jobs

```bash
# List recent jobs (default: last 20)
python main.py jobs list
python main.py jobs list --limit 50
python main.py jobs list --board indeed
python main.py jobs list --board linkedin --province BC
python main.py jobs list --limit 100 --board indeed --province BC

# Filter by relevance (scored automatically after each scrape)
python main.py jobs list --relevant                              # relevant to their search keywords
python main.py jobs list --irrelevant                           # off-topic / noise
python main.py jobs list --relevant --keywords "office manager" # scope to one search
python main.py jobs list --relevant -b craigslist               # relevant Craigslist only

# Full details for one job
python main.py jobs show 42

# Database summary
python main.py jobs stats

# List all supported boards
python main.py jobs boards

# Delete stale postings (jobs you applied to or tailored are kept)
python main.py jobs clean --older-than-days 30
python main.py jobs clean --all --yes
```

---

### Scam Detection

```bash
# Score all jobs not yet scored
python main.py scam score --all

# Score one job by ID
python main.py scam score --id 42

# Suppress per-job output (faster for large batches)
python main.py scam score --all --quiet

# List scored jobs (default: top 20 by score)
python main.py scam list
python main.py scam list --limit 50
python main.py scam list --flagged                    # flagged only
python main.py scam list --min-score 0.4              # at or above score threshold
python main.py scam list --province BC
python main.py scam list --reason email               # filter by reason text

# Detection summary
python main.py scam stats

# Insert synthetic scam jobs to validate the pipeline
python main.py scam seed-test
python main.py scam seed-test --no-score              # insert only, don't score
```

---

### Relevance Filtering

Every new job is automatically scored for relevance to its search keywords after scraping.
The scorer uses a fast keyword-overlap pass first; borderline cases go to Claude Haiku.

```bash
# Show only jobs relevant to their own search keywords
python main.py jobs list --relevant

# Scope to a specific search (avoids mixing "python developer" and "office manager" results)
python main.py jobs list --relevant --keywords "office manager"

# Inspect what got filtered out
python main.py jobs list --irrelevant --keywords "office manager"

# Combine with board filter
python main.py jobs list --relevant -b craigslist --keywords "office manager"
```

> **Note:** Haiku relevance scoring requires an Anthropic API credit balance.
> Fast-path scoring (keyword token overlap) works without credits and handles obvious mismatches.

---

### Resume Engine

```bash
# Import a resume (PDF, DOCX, TXT, or MD)
python main.py resume import "C:\path\to\resume.pdf"
python main.py resume import "C:\path\to\resume.docx"

# View active resume
python main.py resume show
python main.py resume show --full       # show full extracted text

# Keyword gap report for one job
python main.py resume gaps --job-id 42

# Rank all clean jobs by resume fit
python main.py resume rank
python main.py resume rank --limit 30
python main.py resume rank --limit 50 --province BC
python main.py resume rank --board indeed
python main.py resume rank --include-flagged          # include scam-flagged jobs too
python main.py resume rank --include-applied          # include already-applied jobs
python main.py resume rank --candidate-limit 500      # widen the candidate pool (default: 200)

# Generate tailoring suggestions for one job
python main.py resume tailor --job-id 42

# Export tailoring report as DOCX
python main.py resume export-draft --job-id 42
python main.py resume export-draft --job-id 42 --output-dir "C:\path\to\output"

# Export Canadian resume drafts
python main.py resume export --job-id 42 --format pdf
python main.py resume export --job-id 42 --format docx
python main.py resume export --job-id 42 --format tex
python main.py resume export --job-id 42 --format ats
python main.py resume export --job-id 42 --format all
```

---

### Application Tracking

```bash
python main.py track apply --job-id 42
python main.py track apply --job-id 42 --notes "Applied via LinkedIn"
python main.py track status --job-id 42 --status interviewing
python main.py track follow-up --job-id 42 --date 2026-05-31
python main.py track pipeline
python main.py track follow-ups
```

---

### Typical Full Workflow

```bash
# 1. First-time setup
python main.py init

# 2. Scrape jobs
python main.py scrape --keywords "your job title" --location "Vancouver, BC"

# 3. Score for scams
python main.py scam score --all
python main.py scam list --flagged      # review what was flagged

# 4. Import your resume
python main.py resume import "C:\path\to\resume.pdf"

# 5. See which jobs fit best
python main.py resume rank --province BC

# 6. Deep dive on a promising job
python main.py jobs show 42
python main.py resume gaps --job-id 42
python main.py resume tailor --job-id 42

# 7. Export the tailoring report
python main.py resume export-draft --job-id 42
```

---
