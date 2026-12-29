# JobHunter AI

[![QA](https://github.com/cheshanj/jobhunter-ai-portfolio/actions/workflows/qa.yml/badge.svg?branch=main)](https://github.com/cheshanj/jobhunter-ai-portfolio/actions/workflows/qa.yml)

**Cheshan Panawaththe Widanelage** · [GitHub](https://github.com/cheshanj) · Python · FastAPI · React · TypeScript · SQLite

I built JobHunter AI to answer two questions about a job posting. Does it fit the candidate, and is there a reason to be cautious? The app keeps relevance and scam screening separate. A strong skills match can still deserve a closer look.

[Try four examples](#try-the-screening-rules) · [Explore the system](#how-it-works) · [Run the app](#run-the-full-app) · [Review the tests](docs/verification.md)

![Job feed with a fictional office coordinator role open in the detail pane](docs/job-feed.png)

*The React interface running against synthetic Playwright responses. The scores in the screenshots are fixtures.*

## Try the screening rules

From a fresh checkout with Python 3.11, run these commands in a virtual environment. Only package installation needs internet access. The demo uses the application's [rule filter](scam/rule_filter.py) without opening a database, loading a trained model or calling an external service.

```sh
python -m pip install -r demo/requirements.txt
python -m demo
```

| Fictional listing | Rule score | Decision at 0.60 |
| --- | ---: | --- |
| A · Detailed service desk role | 0.00 | Continue |
| B · Anonymous listing requesting a passport and fee | 1.00 | Flag |
| C · Travel office warning applicants against sending a passport | 0.80 | Flag |
| D · Brief service desk role | 0.30 | Continue |

**Case C is a false positive.** The short description adds 0.30 and the word “passport” adds 0.50. The pattern matcher misses the word “Never”. A reviewer can inspect the reasons and override a verdict. The score is a sum of rule weights, not a probability of fraud.

[Read the four inputs](demo/cases.json) · [Inspect the recorded output](docs/demo-output.txt) · [Check the regression test](tests/test_portfolio_demo.py)

## How it works

```mermaid
flowchart LR
    A[Source adapters] --> B[Normalized listings in SQLite]
    B --> C[Risk rules]
    C --> D[Optional ML and LLM review]
    C --> E[Scam Inspector]
    D --> E
    B --> F[Profile relevance]
    F --> G[Job feed]
    E --> G
    G --> H[Resume edits for review]
    H --> I[Approved export]
```

- **Risk review.** The [scoring pipeline](scam/pipeline.py) records reasons and can use a local classifier and optional language model. A listing that clears the first layer still needs review.
- **Candidate fit.** [Relevance scoring](relevance/) compares listings with profile information. The application can fall back to lexical matching when a semantic model is unavailable.
- **Resume editing.** The [resume workflow](resume/) presents proposed edits for review. Check every claim against the candidate's experience before exporting.
- **Application tracking.** The [API](docs/API_CONTRACT.md) connects the job feed, saved jobs, documents and application status.

![Scam Inspector showing an unscored listing and the available review stages](docs/inspector.png)

## Run the full app

Use Python 3.11.15 and Node.js 24. The full install includes ML libraries and is much larger than the demo. In a new checkout, create a virtual environment with `python -m venv .venv`. Activate it with `.\.venv\Scripts\Activate.ps1` in PowerShell or `source .venv/bin/activate` in Bash.

For Linux x86-64 with a CPU, use the two [Dockerfile](Dockerfile) installation commands for PyTorch and the constrained runtime in place of the Windows pip command. Other platforms can resolve requirements.txt directly, but the audited versions may differ.

In the repository root, install dependencies and create a local configuration. The exclusive file creation below preserves any existing .env file.

```sh
# Windows x64, Python 3.11.15
python -m pip install -r requirements.txt -c constraints-windows.txt
python -c "import secrets; open('.env','x').write('AUTH_SECRET_KEY=' + secrets.token_urlsafe(48))"
python main.py init
python -m uvicorn api.main:app --host 127.0.0.1 --port 8000
```

In a second terminal, start the web client and open [localhost:5173](http://localhost:5173).

```sh
cd frontend
npm ci
npm run dev
```

The full app starts with an empty search profile list. The four demo cases run separately. Use fictional data and consult the [CLI reference](docs/CLI.md) and [configuration template](.env.example) before enabling additional features.

## Scope and privacy

This version targets local, single-user evaluation. Keep it off the public internet. Shared hosting and PostgreSQL support remain unfinished. Review the [data model](docs/MULTI_USER_DATA_MODEL.md) and [security notes](SECURITY.md) before adding real data. External job sources require permission and may change. Optional AI requests may transmit content and incur charges.

[Change history](CHANGELOG.md) · [Source and usage notes](docs/verification.md)


## License

Copyright 2026 Cheshan Panawaththe Widanelage. Original JobHunter AI code is licensed under the [Apache License 2.0](LICENSE). See [NOTICE](NOTICE) and [third-party terms](THIRD_PARTY_NOTICES.md) for dependencies and external content.
