# Dependency review

The Windows application used CPython 3.11.15 and Node.js 24. The [inventory](dependencies.csv) contains the Python packages installed for this run and all npm lockfile entries, including development tools and platform alternatives. The [license notes](../THIRD_PARTY_NOTICES.md) cover the source release.

| Scope | Result |
| --- | --- |
| [Windows environment](../constraints-windows.txt) | 104 installed distributions. Dependency consistency check passed. pip-audit reported zero known advisories with no exclusions. |
| [Linux x86-64 CPU resolution](../constraints-linux-cpu.txt) | 104 resolved distributions. Zero known advisories after pinning Soup Sieve. The PyTorch CPU wheel was matched against its upstream PyPI version. No container was run. |
| [Frontend](../frontend/package-lock.json) | npm audit reported zero known advisories including development packages. The production bundle includes third-party-licenses.txt. |

## Changes

- pypdf reads text-layer PDFs from profile imports, resume imports and dataset archives. Typst renders PDFs from a fixed template. User fields enter as data. Tests cover accented text, literal markup, multiple pages, blank documents, encryption and malformed input.
- PyJWT replaces python-jose. The application still requires RS256 and checks issuer, audience, timestamps, subject, nonce and the access-token hash when present. Synthetic tests cover successful verification and rejected credentials.
- The ML stack uses Transformers 5.27.1 and Sentence Transformers 5.7.0. Local imports passed. Training, external model downloads and production inference were outside this check.
- React Router, Vite and transitive packages were updated. A custom favicon replaces the starter assets.

## Repeat the checks

Use a fresh virtual environment and the [installation guide](../README.md#run-the-full-app). Install pip-audit separately, then run the following for the reviewed Windows versions.

```sh
python -m pip check
pip-audit --strict --no-deps --disable-pip -r constraints-windows.txt
cd frontend
npm ci
npm audit
```

These constraints pin versions without artifact hashes. Recheck after dependency changes. Results describe advisories available when checked. Container OS layers, optional notebook environments, live providers and external job sources have separate risk profiles.
