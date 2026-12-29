# What was tested

The portfolio snapshot was exercised on Windows with Python 3.11 and Node.js 24. The suite used a temporary authentication secret, inline tasks and offline model loading.

| Check | Observed result | Boundary |
| --- | --- | --- |
| Clean snapshot | SQLite migrations completed, OpenAPI returned 200 and anonymous job access returned 401 | FastAPI test client, disposable database. |
| Python suite | 468 passed, 2 skipped | Live Job Bank and WorkBC requests skipped. |
| Chromium | 17 passed, 7 skipped | Synthetic API responses. External OAuth smoke tests skipped. |
| Frontend | Build, lint and formatting smoke test passed | Local production build. |
| Standalone demo | Four outputs matched the transcript | Fresh Python environment with only the demo requirements. |

## Reproduce

From the repository root with the [full Python environment](../README.md#run-the-full-app) active and a disposable local configuration, set JOBHUNTER_TASKS_INLINE=true, JOBHUNTER_TASK_QUEUE_MODE=inline and HF_HUB_OFFLINE=1 in the process environment.

```sh
python -m pytest -q -rs -p no:cacheprovider
cd frontend
npm ci
npm run build
npm run lint
npm run test:format
npx playwright install chromium
npm run test:e2e
```

Leave port 5173 free for the browser test server. Set CAPTURE_PORTFOLIO=1 for the browser test process to regenerate the screenshots using the [app shell fixtures](../frontend/tests/e2e/app-shell.spec.ts). The interface uses synthetic responses in these tests. The separate command-line demonstration runs the real rule code.

## What the examples establish

The [four examples](../demo/cases.json) exercise rule behavior, including a known false positive. They were deliberately selected to illustrate the decisions. They cannot estimate precision, recall, fraud prevalence or the performance of the trained classifier. A future evaluation would need independently labeled listings, duplicate separation across splits, time-based holdout and error analysis by source.

This review did not test paid APIs, real resumes, third-party accounts, external board access or a hosted deployment. The [CI workflow](../.github/workflows/qa.yml) no longer suppresses advisories. See the [dependency review](dependencies.md) for the scope of local checks.

## Project provenance

Cheshan Panawaththe Widanelage developed this application with AI-assisted development and review. The portfolio edition presents a single snapshot of version 0.62.0 with a standalone example, documentation updates and UI corrections. The private development repository retains the original history. The changelog describes earlier development, including internal files omitted from this edition.

The original application code is distributed under [Apache 2.0](../LICENSE). External services, dependencies, models and datasets have their own terms. No trained weights or third-party job datasets are bundled.
