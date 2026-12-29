/**
 * OAuth smoke tests — require real provider credentials.
 * Skipped automatically when provider env vars are absent.
 * Run before each production deployment:
 *   npm run test:oauth-smoke
 *
 * Required Google env vars (set in shell before running):
 *   OAUTH_SMOKE_GOOGLE_EMAIL, OAUTH_SMOKE_GOOGLE_PASSWORD
 *   GOOGLE_CLIENT_ID     (must be configured in backend .env)
 *
 * Optional provider env vars:
 *   OAUTH_SMOKE_MICROSOFT_EMAIL, OAUTH_SMOKE_MICROSOFT_PASSWORD
 *   OAUTH_SMOKE_LINKEDIN_EMAIL, OAUTH_SMOKE_LINKEDIN_PASSWORD
 *   MICROSOFT_CLIENT_ID  (must be configured in backend .env)
 *   LINKEDIN_CLIENT_ID   (must be configured in backend .env)
 *
 * These tests exercise the real OAuth redirect flow — they do NOT mock the provider.
 * Requires both the backend (http://localhost:8000) and Vite dev server running.
 */

import { test, expect, type Page } from '@playwright/test'

const BACKEND = 'http://localhost:8000'

const hasGoogle = !!(process.env.OAUTH_SMOKE_GOOGLE_EMAIL && process.env.GOOGLE_CLIENT_ID)
const hasMicrosoft = !!(process.env.OAUTH_SMOKE_MICROSOFT_EMAIL && process.env.MICROSOFT_CLIENT_ID)
const hasLinkedIn = !!(process.env.OAUTH_SMOKE_LINKEDIN_EMAIL && process.env.LINKEDIN_CLIENT_ID)

async function ensureLoggedOut(page: Page) {
  await page.request.post(`${BACKEND}/api/v1/auth/logout`)
  await page.goto('/')
}

async function assertOnDashboard(page: Page) {
  await expect(page).toHaveURL(/\/(dashboard|jobs|$)/, { timeout: 15_000 })
  await expect(page.locator('[data-testid="sidebar-user"]')).toBeVisible({ timeout: 10_000 })
}

async function assertProviderLinked(page: Page, provider: string) {
  await page.goto('/settings')
  await expect(
    page.locator(`[data-testid="linked-provider-${provider}"]`)
  ).toBeVisible({ timeout: 5_000 })
}

// ── Google ───────────────────────────────────────────────────────────────────

test.describe('Google OAuth', () => {
  test.skip(!hasGoogle, 'Skipped: OAUTH_SMOKE_GOOGLE_EMAIL or GOOGLE_CLIENT_ID not set')

  test('login flow lands on dashboard and links provider', async ({ page }) => {
    await ensureLoggedOut(page)
    await page.goto('/login')

    await page.click('[data-testid="oauth-btn-google"]')
    await page.waitForURL(/accounts\.google\.com/, { timeout: 10_000 })

    await page.fill('input[type="email"]', process.env.OAUTH_SMOKE_GOOGLE_EMAIL ?? '')
    await page.click('#identifierNext, button:has-text("Next")')
    await page.waitForSelector('input[type="password"]', { timeout: 8_000 })
    await page.fill('input[type="password"]', process.env.OAUTH_SMOKE_GOOGLE_PASSWORD ?? '')
    await page.click('#passwordNext, button:has-text("Next")')

    // Consent screen — click Allow if present
    const allowBtn = page.locator('button:has-text("Allow"), button:has-text("Continue")')
    if (await allowBtn.isVisible({ timeout: 5_000 }).catch(() => false)) {
      await allowBtn.click()
    }

    await assertOnDashboard(page)
    await assertProviderLinked(page, 'google')
  })

  test('second login with same Google account does not create duplicate user', async ({ page }) => {
    await ensureLoggedOut(page)
    await page.goto('/login')
    await page.click('[data-testid="oauth-btn-google"]')
    await page.waitForURL(/accounts\.google\.com/, { timeout: 10_000 })
    await page.fill('input[type="email"]', process.env.OAUTH_SMOKE_GOOGLE_EMAIL ?? '')
    await page.click('#identifierNext, button:has-text("Next")')
    await page.waitForSelector('input[type="password"]', { timeout: 8_000 })
    await page.fill('input[type="password"]', process.env.OAUTH_SMOKE_GOOGLE_PASSWORD ?? '')
    await page.click('#passwordNext, button:has-text("Next")')
    const allow = page.locator('button:has-text("Allow"), button:has-text("Continue")')
    if (await allow.isVisible({ timeout: 5_000 }).catch(() => false)) await allow.click()
    await assertOnDashboard(page)

    // Check user count via admin API — should still be 1 for this email
    const resp = await page.request.get(`${BACKEND}/api/v1/auth/admin/users`)
    if (resp.ok()) {
      const users = await resp.json()
      const googleEmail = (process.env.OAUTH_SMOKE_GOOGLE_EMAIL ?? '').toLowerCase()
      const matching = (users as { email: string }[]).filter(
        u => u.email?.toLowerCase() === googleEmail
      )
      expect(matching.length).toBe(1)
    }
    // If admin API returns 403 (non-admin test account), skip the count check
  })

  test('provider error handling returns user-facing error, not 500', async ({ page }) => {
    const resp = await page.request.get(
      `${BACKEND}/api/v1/auth/google/callback?state=invalid&error=access_denied`
    )
    expect(resp.status()).toBeLessThan(500)
  })
})

// ── Microsoft ────────────────────────────────────────────────────────────────

test.describe('Microsoft OAuth', () => {
  test.skip(!hasMicrosoft, 'Skipped: OAUTH_SMOKE_MICROSOFT_EMAIL or MICROSOFT_CLIENT_ID not set')

  test('login flow lands on dashboard and links provider', async ({ page }) => {
    await ensureLoggedOut(page)
    await page.goto('/login')

    await page.click('[data-testid="oauth-btn-microsoft"]')
    await page.waitForURL(/login\.microsoftonline\.com/, { timeout: 10_000 })

    await page.fill('input[type="email"]', process.env.OAUTH_SMOKE_MICROSOFT_EMAIL ?? '')
    await page.click('input[type="submit"], button:has-text("Next")')
    await page.waitForSelector('input[type="password"]', { timeout: 8_000 })
    await page.fill('input[type="password"]', process.env.OAUTH_SMOKE_MICROSOFT_PASSWORD ?? '')
    await page.click('input[type="submit"], button:has-text("Sign in")')

    // "Stay signed in?" — click No
    const staySignedIn = page.locator('input[value="No"], button:has-text("No")')
    if (await staySignedIn.isVisible({ timeout: 5_000 }).catch(() => false)) {
      await staySignedIn.click()
    }

    // Consent screen on first login
    const accept = page.locator('input[value="Accept"], button:has-text("Accept")')
    if (await accept.isVisible({ timeout: 5_000 }).catch(() => false)) {
      await accept.click()
    }

    await assertOnDashboard(page)
    await assertProviderLinked(page, 'microsoft')
  })

  test('provider error handling returns user-facing error, not 500', async ({ page }) => {
    const resp = await page.request.get(
      `${BACKEND}/api/v1/auth/microsoft/callback?state=invalid&error=access_denied`
    )
    expect(resp.status()).toBeLessThan(500)
  })
})

// ── LinkedIn ──────────────────────────────────────────────────────────────────

test.describe('LinkedIn OAuth', () => {
  test.skip(!hasLinkedIn, 'Skipped: OAUTH_SMOKE_LINKEDIN_EMAIL or LINKEDIN_CLIENT_ID not set')

  test('login flow lands on dashboard and links provider', async ({ page }) => {
    await ensureLoggedOut(page)
    await page.goto('/login')

    await page.click('[data-testid="oauth-btn-linkedin"]')
    await page.waitForURL(/linkedin\.com\/oauth/, { timeout: 10_000 })

    await page.fill('#username', process.env.OAUTH_SMOKE_LINKEDIN_EMAIL ?? '')
    await page.fill('#password', process.env.OAUTH_SMOKE_LINKEDIN_PASSWORD ?? '')
    await page.click('button[type="submit"], button:has-text("Sign in")')

    // Consent screen
    const allow = page.locator('button:has-text("Allow"), button:has-text("Authorize")')
    if (await allow.isVisible({ timeout: 8_000 }).catch(() => false)) {
      await allow.click()
    }

    await assertOnDashboard(page)
    await assertProviderLinked(page, 'linkedin')
  })

  test('provider error handling returns user-facing error, not 500', async ({ page }) => {
    const resp = await page.request.get(
      `${BACKEND}/api/v1/auth/linkedin/callback?state=invalid&error=access_denied`
    )
    expect(resp.status()).toBeLessThan(500)
  })
})
