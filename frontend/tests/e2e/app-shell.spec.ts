import { expect, type Page, test } from '@playwright/test'
import AxeBuilder from '@axe-core/playwright'

const authUser = {
  id: 1,
  email: 'qa@example.test',
  display_name: 'QA User',
  avatar_url: null,
  role: 'admin',
  created_at: '2026-05-27T00:00:00Z',
  last_login_at: '2026-05-27T00:00:00Z',
}

const jobPage = {
  items: [
    {
      id: 101,
      title: 'Office Coordinator',
      company: 'North Shore Clinic',
      location: 'Vancouver, BC',
      city: 'Vancouver',
      province: 'BC',
      source_board: 'jobbank',
      trust_source: 'government',
      is_remote: 0,
      salary_min: 52000,
      salary_max: 61000,
      salary_currency: 'CAD',
      salary_interval: 'yearly',
      scam_score: 0.08,
      scam_flag: 0,
      relevance_score: 0.74,
      relevance_flag: 1,
      is_active: 1,
      is_bookmarked: 0,
      is_hidden: 0,
      viewed_at: null,
      applied: 0,
      scraped_at: '2026-05-27T00:00:00Z',
      posted_at: '2026-05-26T00:00:00Z',
      url: 'https://example.test/job/101',
    },
  ],
  total: 1,
  limit: 50,
  offset: 0,
}

const apiStatus = {
  anthropic_key_set: false,
  haiku_model: 'test-haiku',
  sonnet_model: 'test-sonnet',
  deployment_public_disabled: true,
  deployment_mode: 'private_single_user',
  private_owner_restricted: true,
  oauth_providers: { google: false },
  auth_base_url_set: false,
  auth_secret_strong: true,
  auth_cookie_secure: false,
  cors_explicit: true,
  ready_for_public: false,
  ready_for_deployment: true,
  readiness: [],
  smtp_configured: false,
  postgres_configured: false,
  postgres_supported: false,
  session_revocation_enabled: true,
  oauth_callback_urls: {},
}

const modelHealth = {
  available: false,
  metadata_ok: false,
  artifacts: [],
  relevance_model: {
    available: false,
    artifacts_present: false,
    artifacts_valid: false,
    runtime_loadable: false,
    model_dir: 'models/relevance_sentence_transformer',
    metadata_exists: false,
    hashes_exists: false,
    hashes_ok: null,
  },
}

const preferences = {
  default_boards: ['jobbank'],
  default_radius_km: 50,
  default_results_per_board: 50,
  default_remote: false,
  default_job_type: null,
  export_default_format: 'docx',
  enabled_boards: ['jobbank'],
  scam_model: 'test-haiku',
  resume_model: 'test-sonnet',
  llm_requests_per_minute: 4,
  llm_max_output_tokens: 300,
}

function mockPayload(path: string): unknown {
  if (path === '/auth/me') return authUser
  if (path === '/auth/status') return { authenticated: true, user: authUser }
  if (path === '/jobs/') return jobPage
  if (path === '/jobs/101') return {
    ...jobPage.items[0],
    description: 'Coordinate office operations and support the clinic team.',
    job_type: 'fulltime',
    notes: '',
    sources: [],
    scam_layer: 'rule',
    scam_reason: 'No suspicious signals.',
    relevance_reason: 'Strong profile match.',
  }
  if (path === '/jobs/101/company-notes') return { notes: '' }
  if (path === '/jobs/stats') return { total_jobs: 1, boards: [{ source_board: 'jobbank', n: 1 }], latest_scrape: null, total_runs: 0, scam_flagged: 0, new_jobs_today: 1, saved_jobs: 0 }
  if (path === '/jobs/queue-counts') return { new: 1, good_fit: 1, needs_scam_review: 0, ready_to_apply: 1 }
  if (path === '/applications/' || path === '/applications/follow-ups') return []
  if (path === '/scam/stats') return { total: 1, scored: 0, flagged: 0, by_layer: [] }
  if (path.startsWith('/scam/')) return []
  if (path === '/settings/status') return apiStatus
  if (path === '/settings/preferences') return preferences
  if (path === '/settings/privacy') return { retention_days: 90, generated_retention_days: 30, allow_training_data_use: false }
  if (path === '/settings/model-health') return modelHealth
  if (path === '/settings/board-health') return { boards: [], failed_runs: [], trends: [] }
  if (path === '/settings/ops-dashboard') return {
    db_stats: mockPayload('/jobs/stats'), scrape_runs: [], failed_runs: [], result_trends: [], llm_failures: [],
    error_events: [], source_counts: [], api_status: apiStatus, model_health: modelHealth,
    board_health: { boards: [], failed_runs: [], trends: [] }, tasks: [], failed_tasks: [],
  }
  if (path === '/settings/tasks') return []
  if (path === '/settings/profiles/scrape-active') return {
    id: 'refresh-task', kind: 'scrape', label: 'Refresh job feed', status: 'queued',
    created_at: '2026-07-19T00:00:00Z', started_at: null, finished_at: null,
    message: 'Queued', result: null, error: null,
  }
  if (path === '/settings/tasks/refresh-task') return {
    id: 'refresh-task', kind: 'scrape', label: 'Refresh job feed', status: 'succeeded',
    created_at: '2026-07-19T00:00:00Z', started_at: '2026-07-19T00:00:01Z', finished_at: '2026-07-19T00:00:02Z',
    message: 'Done', result: { profiles_run: 1, profiles_failed: 0, jobs_new: 2 }, error: null,
  }
  if (path.startsWith('/settings/') || path === '/auth/providers' || path === '/auth/sessions' || path === '/auth/admin/users') return []
  if (path === '/resume/profile/validation') return { score: 0, complete: false, sections: [], missing_required: [], warnings: [], next_actions: [] }
  if (path === '/resume/profile') return {
    user_id: 1, full_name: null, email: authUser.email, phone: null, phone_country_code: '+1', city: null,
    province: null, country: 'Canada', postal_code: null, linkedin_url: null, current_title: null,
    years_experience: null, summary: null, skills: [], work_experience: [], education: [], certifications: [],
    preferred_titles: [], preferred_locations: [], salary_min: null, salary_max: null, work_type: null, onboarding_complete: 0,
  }
  if (path === '/resume/active') return { id: 1, file_name: 'resume.pdf', file_type: 'pdf', word_count: 100, imported_at: null, is_active: 1 }
  if (path === '/resume/current') return { id: 1, file_name: 'resume.pdf', file_type: 'pdf', word_count: 100, imported_at: null, is_active: 1 }
  if (path === '/resume/history') return []
  if (path.startsWith('/resume/tailor/') && path.endsWith('/history')) return []
  if (path.startsWith('/cover-letters/history/')) return []
  return {}
}

async function mockApi(page: Page) {
  await page.route('**/api/v1/**', route => {
    const url = new URL(route.request().url())
    const path = url.pathname.replace('/api/v1', '')
    return route.fulfill({ json: mockPayload(path) })
  })
}

async function gotoMockedJobFeed(page: Page) {
  const jobsReady = page.waitForResponse(response => {
    const url = new URL(response.url())
    return url.pathname === '/api/v1/jobs/' && response.ok()
  })
  await page.goto('/jobs')
  await jobsReady
}

async function mockScamApi(page: Page) {
  await mockApi(page)
  const scamJob = {
    id: 101,
    title: 'Office Coordinator',
    company: 'North Shore Clinic',
    location: 'Vancouver, BC',
    source_board: 'jobbank',
    scam_score: null,
    scam_flag: null,
    scam_layer: null,
    scam_reason: null,
    override_at: null,
    override_user_id: null,
    override_reviewer: null,
    prior_scam_score: null,
    prior_scam_flag: null,
    prior_scam_layer: null,
  }
  await page.route('**/api/v1/scam/stats', route => route.fulfill({ json: { total: 1, scored: 0, flagged: 0, by_layer: [] } }))
  await page.route('**/api/v1/settings/board-health', route => route.fulfill({ json: { boards: [], failed_runs: [], trends: [] } }))
  await page.route('**/api/v1/scam/audit**', route => route.fulfill({ json: [] }))
  await page.route('**/api/v1/scam/unscored**', route => route.fulfill({ json: [scamJob] }))
  await page.route('**/api/v1/scam/101/explain', route => route.fulfill({ json: { ...scamJob, job_id: 101, live: false } }))
}

test('OAuth failures render an accessible recovery page instead of raw API output', async ({ page }) => {
  await mockApi(page)
  await page.route('**/api/v1/auth/status', route => route.fulfill({
    json: { authenticated: false, user: null },
  }))

  await page.goto('/?oauth_error=id_token_invalid&provider=google')

  const alert = page.getByRole('alert')
  await expect(page).toHaveTitle('Sign-in problem | JobHunter AI')
  await expect(alert).toBeFocused()
  await expect(alert.getByRole('heading', { name: 'Google response could not be verified' })).toBeVisible()
  await expect(alert.getByRole('link', { name: 'Try Google again' })).toHaveAttribute(
    'href',
    '/api/v1/auth/google/login',
  )
  await alert.getByRole('button', { name: 'Use email and password' }).click()
  await expect(alert).toHaveCount(0)
  await expect(page).toHaveURL('http://127.0.0.1:5173/')
  await expect(page.getByLabel('Email')).toBeVisible()

  await page.goto('/?oauth_error=provider_unavailable&provider=microsoft')
  await expect(page.getByRole('heading', { name: 'Microsoft sign-in is temporarily unavailable' })).toBeVisible()
  await expect(page.getByRole('link', { name: 'Try Microsoft again' })).toHaveAttribute(
    'href',
    '/api/v1/auth/microsoft/login',
  )
})

test('authenticated job feed renders with mocked backend contract shape', async ({ page }) => {
  await mockApi(page)

  await gotoMockedJobFeed(page)

  await expect(page.getByRole('navigation').getByText('Job Feed')).toBeVisible()
  await expect(page.getByText('Office Coordinator')).toBeVisible()
  await expect(page.getByText('North Shore Clinic')).toBeVisible()
  const company = await page.locator('.filter-search-field').last().boundingBox()
  const presets = await page.locator('.filter-preset-group').first().boundingBox()
  expect(company && presets && (company.x + company.width <= presets.x || company.y + company.height <= presets.y)).toBeTruthy()
  if (process.env.CAPTURE_PORTFOLIO) {
    await page.setViewportSize({ width: 1920, height: 960 })
    await page.getByRole('button', { name: /Open details for Office Coordinator/ }).click()
    await expect(page.getByText('Office Coordinator').nth(1)).toBeVisible()
    await page.screenshot({ path: '../docs/job-feed.png', animations: 'disabled' })
  }
  await expect(page.getByText('Background tasks')).toHaveCount(0)
})

test('job feed refresh runs active searches and reports newly discovered jobs', async ({ page }) => {
  await mockApi(page)
  await gotoMockedJobFeed(page)
  const submitted = page.waitForRequest(request =>
    request.url().endsWith('/api/v1/settings/profiles/scrape-active') && request.method() === 'POST',
  )

  await page.getByRole('button', { name: 'Refresh jobs' }).click()
  await submitted

  await expect(page.getByRole('status')).toContainText('Refresh complete: 2 new jobs across 1 profile.')
})

test('job feed has no automated WCAG A/AA violations', async ({ page }) => {
  await mockApi(page)
  await gotoMockedJobFeed(page)
  await expect(page.getByText('Office Coordinator')).toBeVisible()

  const results = await new AxeBuilder({ page })
    .withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa'])
    .analyze()

  expect(results.violations).toEqual([])
})

test('advanced job filters expose programmatic labels and saved-view dialog focus behavior', async ({ page }) => {
  await mockApi(page)
  await gotoMockedJobFeed(page)

  const moreFilters = page.getByRole('button', { name: 'More filters' })
  await moreFilters.click()
  await expect(page.getByRole('combobox', { name: 'Job board' })).toBeVisible()
  await expect(page.getByRole('combobox', { name: 'Salary interval' })).toBeVisible()
  await expect(page.getByRole('spinbutton', { name: 'Minimum salary' })).toBeVisible()
  await expect(page.getByRole('spinbutton', { name: 'Maximum salary' })).toBeVisible()

  const trigger = page.getByRole('button', { name: 'Save view' })
  await trigger.click()
  const dialog = page.getByRole('dialog', { name: 'Save View' })
  await expect(dialog.getByRole('button', { name: 'Close saved view dialog' })).toBeFocused()
  await page.keyboard.press('Shift+Tab')
  await expect(dialog.getByRole('button', { name: 'Save view' })).toBeFocused()
  await page.keyboard.press('Escape')
  await expect(dialog).toHaveCount(0)
  await expect(trigger).toBeFocused()
})

test('job rows expose a named open control and Space does not trigger the global selector from controls', async ({ page }) => {
  await mockApi(page)
  await gotoMockedJobFeed(page)

  const open = page.getByRole('button', { name: 'Open details for Office Coordinator at North Shore Clinic' })
  await expect(open).toBeVisible()
  await expect(page.locator('.job-row[role="button"]')).toHaveCount(0)
  await expect(open.locator('xpath=ancestor::*[@role="button"]')).toHaveCount(0)

  const save = page.getByRole('button', { name: 'Save job' })
  await save.focus()
  await page.keyboard.press('Space')
  await expect(page.getByText('0 selected')).toBeVisible()
})

test('mobile job detail receives focus and returns it to its opener when closed', async ({ page }) => {
  await page.setViewportSize({ width: 320, height: 720 })
  await mockApi(page)
  await gotoMockedJobFeed(page)

  const open = page.getByRole('button', { name: 'Open details for Office Coordinator at North Shore Clinic' })
  await open.click()
  const detail = page.locator('.job-detail-wrap')
  await expect(detail).toBeFocused()

  await page.getByRole('button', { name: 'Close job details' }).click()
  await expect(open).toBeFocused()
})

test('job feed keyboard help is named, traps focus, closes with Escape, and restores its trigger', async ({ page }) => {
  await mockApi(page)
  await gotoMockedJobFeed(page)

  const trigger = page.getByRole('button', { name: 'Help' })
  await trigger.click()
  const dialog = page.getByRole('dialog', { name: 'Keyboard Shortcuts' })
  const close = dialog.getByRole('button', { name: 'Close keyboard shortcuts' })
  await expect(close).toBeFocused()

  await page.keyboard.press('Tab')
  await expect(close).toBeFocused()
  await page.keyboard.press('Escape')
  await expect(dialog).toHaveCount(0)
  await expect(trigger).toBeFocused()
})

test('profile and admin pages do not overflow a 320px viewport', async ({ page }) => {
  await page.setViewportSize({ width: 320, height: 720 })
  await mockApi(page)

  for (const path of ['/profile', '/admin']) {
    await page.goto(path)
    const hasHorizontalOverflow = await page.evaluate(() => document.documentElement.scrollWidth > document.documentElement.clientWidth)
    expect(hasHorizontalOverflow).toBe(false)
  }
})

test('app shell exposes every authenticated route', async ({ page }) => {
  await mockApi(page)

  const expectedRoutes = [
    ['/dashboard', 'Dashboard'],
    ['/jobs', 'Job Feed'],
    ['/scam', 'Scam Inspector'],
    ['/resume', 'Gap Analysis'],
    ['/profile', 'Profile'],
    ['/tracker', 'Application Tracker'],
    ['/admin', 'Admin Ops'],
    ['/settings', 'Settings'],
  ] as const
  for (const [path, heading] of expectedRoutes) {
    await page.goto(path)
    await expect(page.getByRole('heading', { name: heading, exact: true })).toBeVisible()
  }
})

test('app shell manages skip focus, route titles, and unknown routes', async ({ page }) => {
  await mockApi(page)
  await page.goto('/profile')

  await expect(page).toHaveTitle('Profile | JobHunter AI')
  await expect(page.locator('#main-content')).toBeFocused()
  const skipLink = page.getByRole('link', { name: 'Skip to main content' })
  await skipLink.focus()
  await expect(skipLink).toBeFocused()
  await page.keyboard.press('Enter')
  await expect(page.locator('#main-content')).toBeFocused()

  await page.goto('/missing-page')
  await expect(page).toHaveTitle('Page not found | JobHunter AI')
  await expect(page.getByRole('heading', { name: 'Page not found' })).toBeVisible()
  await expect(page.getByRole('link', { name: 'Return to dashboard' })).toBeVisible()
})

test('profile resume delete dialog traps focus, closes with Escape, and restores focus', async ({ page }) => {
  await mockApi(page)
  await page.route('**/api/v1/resume/history', route => route.fulfill({ json: [{
    id: 9, file_name: 'accessible-resume.pdf', file_type: 'pdf', word_count: 250,
    imported_at: '2026-07-19T00:00:00Z', is_active: 1,
  }] }))
  await page.goto('/profile')

  const trigger = page.getByRole('button', { name: 'Delete resume accessible-resume.pdf' })
  await trigger.click()
  const dialog = page.getByRole('dialog', { name: 'Delete Resume' })
  await expect(dialog).toBeVisible()
  await expect(dialog.getByRole('button', { name: 'Close delete resume dialog' })).toBeFocused()
  await page.keyboard.press('Shift+Tab')
  await expect(dialog.getByRole('button', { name: 'Delete resume', exact: true })).toBeFocused()
  await page.keyboard.press('Escape')
  await expect(dialog).toHaveCount(0)
  await expect(trigger).toBeFocused()
})

test('resume job picker uses roving keyboard focus and exposes workflow state', async ({ page }) => {
  await mockApi(page)
  await page.route('**/api/v1/jobs/?**', route => route.fulfill({ json: {
    ...jobPage,
    items: [
      ...jobPage.items,
      { ...jobPage.items[0], id: 102, title: 'People Operations Coordinator', relevance_score: 0.65 },
    ],
    total: 2,
  } }))
  await page.goto('/resume')

  const options = page.getByRole('option')
  await expect(options).toHaveCount(2)
  await expect(options.nth(0)).toHaveAttribute('tabindex', '0')
  await expect(options.nth(1)).toHaveAttribute('tabindex', '-1')
  await options.nth(0).focus()
  await page.keyboard.press('ArrowDown')
  await expect(options.nth(1)).toBeFocused()
  await expect(options.nth(1)).toHaveAttribute('tabindex', '0')
  await expect(page.getByRole('navigation', { name: 'Resume tailoring workflow' }).getByRole('button', { name: /Gap Analysis/ })).toHaveAttribute('aria-current', 'step')
})

test('non-admin users cannot see or load the admin route', async ({ page }) => {
  await mockApi(page)
  await page.route('**/api/v1/auth/status', route => route.fulfill({
    json: { authenticated: true, user: { ...authUser, role: 'user' } },
  }))

  await page.goto('/admin')
  await expect(page).toHaveURL(/\/dashboard$/)
  await expect(page.getByRole('heading', { name: 'Dashboard' })).toBeVisible()
  await expect(page.getByRole('navigation').getByRole('link', { name: 'Admin Ops' })).toHaveCount(0)
})

test('override dialog is named, keyboard-contained, and closes with Escape', async ({ page }) => {
  await mockScamApi(page)
  await page.goto('/scam')

  await page.getByRole('button', { name: /Office Coordinator/ }).click()
  await expect(page.locator('.bdg').filter({ hasText: /^Unscored$/ }).first()).toBeVisible()
  await expect(page.getByText('Clean', { exact: true })).toHaveCount(0)
  if (process.env.CAPTURE_PORTFOLIO) {
    await page.setViewportSize({ width: 1480, height: 930 })
    await page.screenshot({ path: '../docs/inspector.png', animations: 'disabled' })
  }
  const trigger = page.getByRole('button', { name: 'Override' })
  await trigger.click()

  const dialog = page.getByRole('dialog', { name: 'Override Scam Verdict' })
  await expect(dialog).toBeVisible()
  await expect(dialog.getByRole('radiogroup', { name: 'Scam verdict' })).toBeVisible()
  await expect(dialog.getByRole('textbox', { name: 'Reason (required)' })).toBeVisible()
  await expect(dialog.getByRole('button', { name: 'Close override dialog' })).toBeFocused()

  await page.keyboard.press('Shift+Tab')
  await expect(dialog.getByRole('button', { name: 'Save Override' })).toBeFocused()
  await page.keyboard.press('Escape')
  await expect(dialog).toHaveCount(0)
  await expect(trigger).toBeFocused()
})

test('scam category tabs use selectable tab semantics and arrow-key navigation', async ({ page }) => {
  await mockScamApi(page)
  await page.goto('/scam')

  const tabs = page.getByRole('tablist', { name: 'Scam job categories' })
  const unscored = tabs.getByRole('tab', { name: /Unscored/ })
  const flagged = tabs.getByRole('tab', { name: /Flagged/ })
  await expect(unscored).toHaveAttribute('aria-selected', 'true')

  const row = page.getByRole('button', { name: /Office Coordinator/ })
  await expect(row.locator('input[type="checkbox"]')).toHaveCount(0)
  await expect(page.getByRole('checkbox', { name: 'Select Office Coordinator' })).toBeVisible()

  await unscored.focus()
  await page.keyboard.press('ArrowRight')
  await expect(flagged).toBeFocused()
  await expect(flagged).toHaveAttribute('aria-selected', 'true')
})

test('tracker application dialog is named, traps focus, closes on Escape, and restores focus', async ({ page }) => {
  await mockApi(page)
  const application = {
    job_id: 101, user_id: 1, status: 'applied', applied_at: '2026-05-27T00:00:00Z', follow_up_at: null,
    notes: null, contact_person: null, application_url: null, portal_login_note: null, interview_date: null,
    next_action: null, follow_up_notes: null, rejection_reason: null, updated_at: null,
    title: 'Office Coordinator', company: 'North Shore Clinic', tailored_resume_id: null, cover_letter_id: null, timeline: [],
  }
  await page.route('**/api/v1/applications/', route => route.fulfill({ json: [application] }))
  await page.goto('/tracker')

  const trigger = page.getByRole('button', { name: 'Open application Office Coordinator' })
  await trigger.click()
  const dialog = page.getByRole('dialog', { name: 'Office Coordinator' })
  await expect(dialog.getByRole('button', { name: 'Close application dialog' })).toBeFocused()
  await page.keyboard.press('Shift+Tab')
  await expect(dialog.getByRole('button', { name: 'Save', exact: true })).toBeFocused()
  await page.keyboard.press('Escape')
  await expect(dialog).toHaveCount(0)
  await expect(trigger).toBeFocused()
})
