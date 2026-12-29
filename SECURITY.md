# Handling data and reporting issues

Use fictional profiles and listings for demonstrations. The standalone rule demo does not submit applications, contact employers or send data to model providers.

For the full application, use a unique local authentication secret and keep the API bound to loopback. Treat SQLite files, uploads, resume drafts, generated documents, logs, model artifacts and training exports as private. Review exports manually before sharing. Keep training consent off unless you understand the export destination and retention plan.

Before enabling a paid model, review the relevant prompt construction and provider terms. Job text and candidate content can leave the machine. Do not use real personal information in a shared demo. Respect job-board access restrictions and stop on access denials.

If you find a security concern, use a private channel to reach [the maintainer](https://github.com/cheshanj). Use GitHub private vulnerability reporting if available. Do not include real resumes, personal contact details, credentials or database dumps in public issues. Include the affected revision, minimal fictional input, expected behavior and observed result.
