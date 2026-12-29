# OAuth Provider Production Setup

This guide walks through registering the production Google OAuth app. Google is
the required production provider for now; Apple, Microsoft, and LinkedIn remain
supported by the codebase but are optional until their apps are created.

Callback URL pattern: `{AUTH_BASE_URL}/api/v1/auth/{provider}/callback`

Callback failures redirect back to the sign-in screen with a stable, non-sensitive
error code. The page explains the failure, offers a fresh provider attempt, and
keeps email/password sign-in available; provider tokens and raw validation details
are never placed in the browser URL.

Example for `AUTH_BASE_URL=https://jobhunter.example.com`:
- Google:    `https://jobhunter.example.com/api/v1/auth/google/callback`
- Apple:     `https://jobhunter.example.com/api/v1/auth/apple/callback` (optional)
- Microsoft: `https://jobhunter.example.com/api/v1/auth/microsoft/callback` (optional)
- LinkedIn:  `https://jobhunter.example.com/api/v1/auth/linkedin/callback` (optional)

For **local development**, replace the domain with `http://localhost:8000`.
Apple does not permit `localhost` — use an ngrok or Cloudflare tunnel for local Apple testing.

---

## Google

### Prerequisites
- Google account with access to [Google Cloud Console](https://console.cloud.google.com)

### Steps

1. Open [Google Cloud Console](https://console.cloud.google.com) → select or create a project.
2. Go to **APIs & Services** → **OAuth consent screen**.
   - User type: **External**. The provider can authenticate Google accounts, while
     `PRIVATE_OWNER_EMAIL` remains the application-level single-user allowlist.
   - Fill in App name, User support email, Developer contact email.
   - Scopes: click **Add or remove scopes** → add `openid`, `email`, `profile`.
   - Save and continue through all steps.
3. Go to **APIs & Services** → **Credentials** → **Create Credentials** → **OAuth client ID**.
   - Application type: **Web application**.
   - Name: `JobHunterAI` (or any label).
   - **Authorized JavaScript origins**: add `http://localhost:5173` (dev) and your production frontend URL.
   - **Authorized redirect URIs**: add `http://localhost:8000/api/v1/auth/google/callback` (dev) and `{AUTH_BASE_URL}/api/v1/auth/google/callback` (prod).
   - Click **Create**.
4. Copy the **Client ID** and **Client Secret** from the dialog.
5. Add these to the private host's ignored `.env.private` file:
   ```
   GOOGLE_CLIENT_ID=<Client ID>
   GOOGLE_CLIENT_SECRET=<Client Secret>
   ```

### Verification
Sign in via Google from the login page → Settings → API Status card should show Google as **ready**.

---

## Optional: Microsoft (Entra ID)

### Prerequisites
- Microsoft account with access to [Azure Portal](https://portal.azure.com)

### Steps

1. Open [Azure Portal](https://portal.azure.com) → **Microsoft Entra ID** → **App registrations** → **New registration**.
2. Name: `JobHunterAI`.
3. Supported account types: **Accounts in any organizational directory and personal Microsoft accounts (Multitenant + personal)**.
4. Redirect URI: select **Web**, enter `http://localhost:8000/api/v1/auth/microsoft/callback` for dev.
5. Click **Register**.
6. From the app **Overview** page, copy **Application (client) ID** → this is `MICROSOFT_CLIENT_ID`.
7. Go to **Certificates & secrets** → **Client secrets** → **New client secret**.
   - Description: `jobhunter-prod`, Expires: 24 months.
   - Click **Add**.
   - Copy the **Value** column immediately (it is hidden after you navigate away) → this is `MICROSOFT_CLIENT_SECRET`.
8. To add the production callback URL later: go to **Authentication** → under **Web** → **Add URI** → `{AUTH_BASE_URL}/api/v1/auth/microsoft/callback`.
9. Add these to the private host's ignored `.env.private` file:
   ```
   MICROSOFT_CLIENT_ID=<Application (client) ID>
   MICROSOFT_CLIENT_SECRET=<Secret Value>
   ```

### Verification
Sign in via Microsoft from the login page → Microsoft account should link successfully.

---

## Optional: LinkedIn

### Prerequisites
- LinkedIn account with access to [LinkedIn Developer Portal](https://www.linkedin.com/developers/)

### Steps

1. Open [LinkedIn Developer Portal](https://www.linkedin.com/developers/) → **My Apps** → **Create app**.
2. App name: `JobHunterAI`, LinkedIn Page: your company/personal page, App logo: optional.
3. Click **Create app**.
4. Go to the **Auth** tab.
   - Under **OAuth 2.0 settings** → **Authorized redirect URLs for your app** → **Add redirect URL**:
     - Dev: `http://localhost:8000/api/v1/auth/linkedin/callback`
     - Prod: `{AUTH_BASE_URL}/api/v1/auth/linkedin/callback`
5. Go to the **Products** tab → request access to **Sign In with LinkedIn using OpenID Connect**.
   (This is required for the `openid profile email` scopes used by this app.)
6. Back on the **Auth** tab, copy **Client ID** and **Client Secret**.
7. Add these to the private host's ignored `.env.private` file:
   ```
   LINKEDIN_CLIENT_ID=<Client ID>
   LINKEDIN_CLIENT_SECRET=<Client Secret>
   ```

### Notes
- LinkedIn requires product approval for Sign In with OpenID Connect — approval is usually instant for new apps.
- LinkedIn does not allow IP-based or bare `localhost` URIs; `http://localhost` with a port (e.g. `http://localhost:8000`) is accepted.

### Verification
Sign in via LinkedIn from the login page → LinkedIn account should link successfully.

---

## Optional: Apple

### Prerequisites
- Paid Apple Developer account ($99 USD/year) at [developer.apple.com](https://developer.apple.com)
- A registered domain with HTTPS (Apple does not allow `http://localhost`)
- For local testing: use an ngrok or Cloudflare tunnel to get a public HTTPS URL

### Steps

1. Open [Apple Developer](https://developer.apple.com) → **Certificates, Identifiers & Profiles** → **Identifiers**.
2. Register a new **App ID**: enable **Sign In with Apple** capability.
3. Register a new **Services ID** (this is your OAuth client):
   - Description: `JobHunterAI Web`
   - Identifier: e.g. `com.yourname.jobhunter.web` → this is `APPLE_CLIENT_ID`
   - Enable **Sign In with Apple** → **Configure**:
     - Primary App ID: select the App ID from step 2.
     - Domains: add your production domain (e.g. `jobhunter.example.com`).
     - Return URLs: add `{AUTH_BASE_URL}/api/v1/auth/apple/callback`.
4. Generate a **Sign In with Apple** private key:
   - Go to **Keys** → **Register a New Key** → enable **Sign In with Apple** → **Configure** → select your App ID.
   - Download the `.p8` file immediately (only available once).
   - Note the **Key ID**.
5. `APPLE_CLIENT_SECRET` for Apple is a short-lived JWT you generate from the `.p8` key.
   Use `scripts/generate_apple_secret.py` (see below).
6. Add these to the private host's secret environment:
   ```
   APPLE_CLIENT_ID=com.yourname.jobhunter.web
   APPLE_CLIENT_SECRET=<generated JWT>
   ```

### Generating `APPLE_CLIENT_SECRET`

Apple's client secret is a JWT signed with your `.p8` private key, valid for up to 6 months.
Run the helper script:

```bash
pip install PyJWT cryptography   # one-time install
python scripts/generate_apple_secret.py \
    --key-file /path/to/AuthKey_XXXXXXXX.p8 \
    --key-id XXXXXXXXXX \
    --team-id XXXXXXXXXX \
    --client-id com.yourname.jobhunter.web
```

Paste the printed JWT as `APPLE_CLIENT_SECRET`. Re-run before it expires (every ~6 months).

### Verification
Sign in via Apple in a production browser (Apple does not work on localhost) → Apple account links successfully.

---

## Secret Storage: Private Host Environment

Keep deployment secrets in the ignored `.env.private` file used by
`scripts/deploy-private.ps1`, or in the equivalent secret manager exposed by
your host. Never commit that file or bake its values into the container image.

Required production variables for Google OAuth:
```
AUTH_BASE_URL=https://your-production-domain.com
GOOGLE_CLIENT_ID=
GOOGLE_CLIENT_SECRET=
```

Optional provider variables can remain blank until those providers are ready:
`MICROSOFT_CLIENT_ID`, `MICROSOFT_CLIENT_SECRET`, `LINKEDIN_CLIENT_ID`,
`LINKEDIN_CLIENT_SECRET`, `APPLE_CLIENT_ID`, and `APPLE_CLIENT_SECRET`.

---

## Pre-Deployment OAuth Smoke Checklist

Run the automated smoke tests before each production deployment:

```bash
cd frontend
OAUTH_SMOKE_GOOGLE_EMAIL=operator@example.test \
OAUTH_SMOKE_GOOGLE_PASSWORD=yourpassword \
npm run test:oauth-smoke
```

See `frontend/tests/e2e/oauth-smoke.spec.ts` for optional Microsoft and LinkedIn smoke env vars.

Manual fallback checklist if automated tests are not available:
- [ ] Google: sign in with a Google account → lands on dashboard, email shown in sidebar
- [ ] Google: sign in with same account again → does not create a duplicate user
- [ ] Settings → Linked Providers shows Google as connected
- [ ] Disconnect Google only if another sign-in method is available, then re-login with Google to re-link
- [ ] Error case: revoke app access in provider dashboard → callback returns a clear error, not a 500
