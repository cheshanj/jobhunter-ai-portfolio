/** Formatting utilities for job detail display. */

// ── Age ───────────────────────────────────────────────────────────────────────

export function formatAge(dateStr: string | null | undefined): string {
  if (!dateStr) return 'Unknown date'
  const date = new Date(dateStr)
  if (isNaN(date.getTime())) return 'Unknown date'
  const diff = Date.now() - date.getTime()
  const secs = Math.floor(diff / 1000)
  if (secs < 60) return 'Just now'
  const mins = Math.floor(secs / 60)
  if (mins < 60) return `${mins}m ago`
  const hours = Math.floor(mins / 60)
  if (hours < 24) return `${hours}h ago`
  const days = Math.floor(hours / 24)
  if (days === 1) return '1 day ago'
  if (days < 7) return `${days} days ago`
  const weeks = Math.floor(days / 7)
  if (weeks === 1) return '1 week ago'
  if (weeks < 5) return `${weeks} weeks ago`
  const months = Math.floor(days / 30)
  if (months === 1) return '1 month ago'
  if (months < 12) return `${months} months ago`
  const years = Math.floor(days / 365)
  return years === 1 ? '1 year ago' : `${years} years ago`
}

// ── Salary normalisation ──────────────────────────────────────────────────────

const HOURS_PER_YEAR = 2080 // 52 weeks × 40 hours

export interface SalaryDisplay {
  display: string
  note: string | null
}

function fmtDollars(n: number): string {
  return `$${n.toLocaleString()}`
}

function fmtRange(a: number | null, b: number | null): string {
  if (a != null && b != null) return `${fmtDollars(a)} – ${fmtDollars(b)}`
  if (a != null) return `${fmtDollars(a)}+`
  if (b != null) return `up to ${fmtDollars(b)}`
  return ''
}

export function normalizeSalary(
  min: number | null,
  max: number | null,
  interval: string | null,
  currency: string | null,
): SalaryDisplay | null {
  if (min == null && max == null) return null
  const intervalLabel = interval ?? ''
  const currencySuffix = currency && currency !== 'CAD' ? ` ${currency}` : ''
  const display =
    fmtRange(min, max) +
    (intervalLabel ? ` / ${intervalLabel}` : '') +
    currencySuffix

  let note: string | null = null
  if (interval === 'hourly') {
    const yMin = min != null ? Math.round((min * HOURS_PER_YEAR) / 1000) * 1000 : null
    const yMax = max != null ? Math.round((max * HOURS_PER_YEAR) / 1000) * 1000 : null
    note = `~${fmtRange(yMin, yMax)} / year (full-time equiv.)`
  } else if (interval === 'monthly') {
    const yMin = min != null ? min * 12 : null
    const yMax = max != null ? max * 12 : null
    note = `~${fmtRange(yMin, yMax)} / year`
  } else if (interval === 'yearly' || interval === 'annual') {
    const hMin = min != null ? Math.round((min / HOURS_PER_YEAR) * 100) / 100 : null
    const hMax = max != null ? Math.round((max / HOURS_PER_YEAR) * 100) / 100 : null
    const hParts = [
      hMin != null ? `$${hMin.toFixed(2)}` : null,
      hMax != null ? `$${hMax.toFixed(2)}` : null,
    ].filter(Boolean)
    if (hParts.length) note = `~${hParts.join(' – ')} / hr (full-time equiv.)`
  }

  return { display, note }
}

// ── Description formatting ────────────────────────────────────────────────────

export type DescBlock =
  | { type: 'heading'; text: string }
  | { type: 'bullet'; text: string }
  | { type: 'paragraph'; text: string }

const BULLET_RE = /^[\s]*([•*·▪▸►✓✗-]|\d+[.):])\s+(.+)$/
const ALL_CAPS_RE = /^[A-Z][A-Z0-9\s&/()',.:-]{2,}$/
const MARKDOWN_HEADING_RE = /\*\*([^*\n]{3,80})\*\*/g
const MARKDOWN_ESCAPE_RE = new RegExp('\\\\([\\\\`*_{}\\[\\]()#+\\-.!>])', 'g')
const INLINE_BULLET_RE = /(\s)([•*·▪▸►✓✗-]|\d+[.):])\s+(?=\S)/g
const SECTION_LABEL_SOURCE = "job description|introduction|job overview|overview|position overview|role overview|summary|about us|about the company|about the role|who we are|organization|employer|our team|responsibilities?|duties|what you(?:'ll| will) do|day-to-day|requirements?|qualifications?|skills?|what you bring|experience|must have|nice to have|education|benefits?|perks|compensation|salary|schedule|how to apply|apply"
const SECTION_HEADING_EXACT_RE = new RegExp('^(' + SECTION_LABEL_SOURCE + ')\\s*:?$', 'i')
const INLINE_SECTION_LABEL_RE = new RegExp('(^|\\n|\\s{2,}|[.!?]\\s+)((' + SECTION_LABEL_SOURCE + ')\\s*:)\\s*(?=\\S)', 'gi')
const SENTENCE_SECTION_LABEL_RE = new RegExp('(\\S\\s)((' + SECTION_LABEL_SOURCE + ')\\s*:)\\s*(?=\\S)', 'gi')

function cleanInlineMarkdown(text: string): string {
  return text
    .replace(MARKDOWN_ESCAPE_RE, '$1')
    .replace(/\*\*([^*]+)\*\*/g, '$1')
    .replace(/\s+/g, ' ')
    .trim()
}

function isMarkdownHeading(text: string): boolean {
  const t = cleanInlineMarkdown(text)
  return SECTION_HEADING_EXACT_RE.test(t) && !/[.!?]/.test(t)
}

function normalizeInlineSectionLabels(text: string): string {
  return text
    .replace(INLINE_SECTION_LABEL_RE, (_match, _prefix: string, heading: string) => '\n' + cleanInlineMarkdown(heading).replace(/:$/, '') + '\n')
    .replace(SENTENCE_SECTION_LABEL_RE, (_match, prefix: string, heading: string) => prefix.trimEnd() + '\n' + cleanInlineMarkdown(heading).replace(/:$/, '') + '\n')
}

function normalizeDescriptionText(text: string): string {
  return normalizeInlineSectionLabels(
    text
      .replace(/\\n/g, '\n')
      .replace(/\r\n?/g, '\n')
      .replace(/<\s*br\s*\/?>/gi, '\n')
      .replace(/<\s*\/p\s*>/gi, '\n')
  )
    .replace(MARKDOWN_ESCAPE_RE, '$1')
    .replace(MARKDOWN_HEADING_RE, (match, heading: string) =>
      isMarkdownHeading(heading) ? '\n' + cleanInlineMarkdown(heading) + '\n' : match
    )
    .replace(/^\s*Job Description\s*\n(?=\S)/i, '')
    .replace(INLINE_BULLET_RE, '\n$2 ')
}

function isHeading(line: string): boolean {
  const t = cleanInlineMarkdown(line)
  if (t.length < 3 || t.length > 80) return false
  if (/^(this|you|we|the successful candidate)\b/i.test(t)) return false
  if (SECTION_HEADING_EXACT_RE.test(t) && !/[.!?]/.test(t)) return true
  if (t.endsWith(':') && t.length <= 60 && !/[.!?]/.test(t.slice(0, -1))) return true
  if (ALL_CAPS_RE.test(t) && /[A-Z]/.test(t) && !/[a-z]/.test(t)) return true
  return false
}

export function formatDescription(text: string): DescBlock[] {
  if (!text) return []
  const lines = normalizeDescriptionText(text).split('\n')
  const blocks: DescBlock[] = []
  let pending = ''

  const flush = () => {
    const t = pending.trim()
    if (t) blocks.push({ type: 'paragraph', text: t })
    pending = ''
  }

  for (const raw of lines) {
    const line = raw.trimEnd()
    if (!line.trim()) { flush(); continue }
    const bulletMatch = line.match(BULLET_RE)
    if (bulletMatch) {
      flush()
      blocks.push({ type: 'bullet', text: cleanInlineMarkdown(bulletMatch[2]) })
      continue
    }
    if (isHeading(line)) {
      flush()
      blocks.push({ type: 'heading', text: cleanInlineMarkdown(line).replace(/:$/, '') })
      continue
    }
    const cleanedLine = cleanInlineMarkdown(line)
    pending = pending ? `${pending} ${cleanedLine}` : cleanedLine
  }
  flush()
  return blocks
}

// ── Link injection ────────────────────────────────────────────────────────────

export type TextPart = string | { href: string; label: string }

const LINK_RE = /(https?:\/\/[^\s<>"')\]]+)/g

export function injectLinks(text: string): TextPart[] {
  const parts: TextPart[] = []
  let last = 0
  let match: RegExpExecArray | null
  LINK_RE.lastIndex = 0
  while ((match = LINK_RE.exec(text)) !== null) {
    if (match.index > last) parts.push(text.slice(last, match.index))
    parts.push({ href: match[1], label: match[1] })
    last = match.index + match[1].length
  }
  if (last < text.length) parts.push(text.slice(last))
  return parts
}
