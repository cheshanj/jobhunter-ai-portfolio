# JobHunter AI Frontend

React + TypeScript + Vite app for JobHunter AI.

## Scripts

- `npm run dev` — local Vite server
- `npm run build` — TypeScript + production build
- `npm run lint` — ESLint
- `npm run test:e2e:install` — install Playwright Chromium
- `npm run test:e2e` — Playwright smoke tests

Playwright tests mock `/api/v1` responses for deterministic app-shell coverage. Backend/frontend contract coverage lives in `tests/test_frontend_api_contract.py`.
