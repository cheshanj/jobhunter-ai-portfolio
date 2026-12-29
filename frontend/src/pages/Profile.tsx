import { useEffect, useRef, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  BookOpen, Briefcase, CheckCircle, ChevronDown, ChevronUp,
  Download, FileJson, GitCompare, GraduationCap, MapPin, Plus, Save,
  Star, Trash2, Upload, UserCircle, X,
} from 'lucide-react'
import { resumeApi, type ProfileCertification, type ProfileSkill, type ProfileValidationResult, type ResumeDiffResult, type ResumeImportResult, type ResumeRecord, type UserProfile } from '../api/resume'
import { Empty, ErrorBanner, Spinner } from '../components/StateViews'

// ── Helpers ───────────────────────────────────────────────────────────────────

function emptyProfile(): Omit<UserProfile, 'user_id' | 'onboarding_complete'> {
  return {
    full_name: null, email: null, phone: null, phone_country_code: '+1',
    city: null, province: null, country: 'Canada', postal_code: null,
    linkedin_url: null, current_title: null, years_experience: null, summary: null,
    skills: [], work_experience: [], education: [], certifications: [],
    preferred_titles: [], preferred_locations: [],
    salary_min: null, salary_max: null, work_type: null,
  }
}

const PHONE_COUNTRY_CODES = [
  { code: '+1', label: 'Canada/US +1' },
  { code: '+44', label: 'UK +44' },
  { code: '+61', label: 'Australia +61' },
  { code: '+91', label: 'India +91' },
  { code: '+63', label: 'Philippines +63' },
]

const COUNTRIES = ['Canada', 'United States', 'United Kingdom', 'Australia', 'India', 'Philippines', 'Other']
const CANADIAN_PROVINCES = [
  ['British Columbia', 'British Columbia'],
  ['Alberta', 'Alberta'],
  ['Saskatchewan', 'Saskatchewan'],
  ['Manitoba', 'Manitoba'],
  ['Ontario', 'Ontario'],
  ['Quebec', 'Quebec'],
  ['New Brunswick', 'New Brunswick'],
  ['Nova Scotia', 'Nova Scotia'],
  ['Prince Edward Island', 'Prince Edward Island'],
  ['Newfoundland and Labrador', 'Newfoundland and Labrador'],
  ['Yukon', 'Yukon'],
  ['Northwest Territories', 'Northwest Territories'],
  ['Nunavut', 'Nunavut'],
]
const US_STATES = [
  ['WA', 'Washington'],
  ['OR', 'Oregon'],
  ['CA', 'California'],
  ['NY', 'New York'],
  ['TX', 'Texas'],
  ['FL', 'Florida'],
  ['IL', 'Illinois'],
  ['PA', 'Pennsylvania'],
  ['OH', 'Ohio'],
  ['MI', 'Michigan'],
]

function locationRegions(country: string | null | undefined): string[][] {
  if (country === 'United States') return US_STATES
  if (!country || country === 'Canada') return CANADIAN_PROVINCES
  return []
}

/**
 * Coerce a skill to the canonical shape. Mirrors candidate_profile/fields.py so
 * legacy rows and hand-edited profile JSON never reach the editors malformed.
 */
function normalizeSkill(value: unknown): ProfileSkill | null {
  if (typeof value === 'string') return value.trim() ? { skill: value.trim(), years: null, level: null } : null
  if (!value || typeof value !== 'object') return null
  const record = value as Record<string, unknown>
  const name = String(record.skill ?? record.name ?? '').trim()
  if (!name) return null
  const years = typeof record.years === 'number' ? record.years : Number(record.years) || null
  return { skill: name, years, level: record.level ? String(record.level) : null }
}

/** Coerce a certification to the canonical shape (accepts legacy strings). */
function normalizeCertification(value: unknown): ProfileCertification | null {
  if (typeof value === 'string') {
    return value.trim() ? { name: value.trim(), issuer: null, year: null, credential_id: null } : null
  }
  if (!value || typeof value !== 'object') return null
  const record = value as Record<string, unknown>
  const name = String(record.name ?? record.title ?? '').trim()
  if (!name) return null
  const text = (v: unknown) => (v == null || v === '' ? null : String(v))
  return {
    name,
    issuer: text(record.issuer),
    year: text(record.year),
    credential_id: text(record.credential_id),
  }
}

function normalizeProfile(profile: Partial<UserProfile> | null | undefined): UserProfile {
  return {
    user_id: profile?.user_id ?? 1,
    onboarding_complete: profile?.onboarding_complete ?? null,
    ...emptyProfile(),
    ...profile,
    skills: (profile?.skills ?? []).map(normalizeSkill).filter((s): s is ProfileSkill => s !== null),
    work_experience: profile?.work_experience ?? [],
    education: profile?.education ?? [],
    certifications: (profile?.certifications ?? [])
      .map(normalizeCertification)
      .filter((c): c is ProfileCertification => c !== null),
    preferred_titles: profile?.preferred_titles ?? [],
    preferred_locations: profile?.preferred_locations ?? [],
  }
}

function profileFieldLabel(field: string): string {
  return field
    .replace(/_/g, ' ')
    .replace(/\b\w/g, char => char.toUpperCase())
}

function downloadJson(filename: string, data: unknown) {
  const blob = new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' })
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = filename
  link.click()
  URL.revokeObjectURL(url)
}

function validationTone(score: number): string {
  if (score >= 0.75) return 'var(--success)'
  if (score >= 0.45) return 'var(--warning)'
  return 'var(--danger)'
}

function ProfileValidationCard({ validation }: { validation?: ProfileValidationResult }) {
  if (!validation) return null
  const pct = Math.round(validation.score * 100)
  const sectionStatus = (section: ProfileValidationResult['sections'][number]) => {
    if (!section.counts_toward_score && section.warnings.length > 0) return section.warnings[0]
    if (section.complete) return 'Ready'
    return section.missing[0] ?? section.warnings[0] ?? 'Needs review'
  }
  return (
    <div className="settings-card" style={{ display: 'grid', gap: 14, marginBottom: 18 }}>
      <div style={{ display: 'flex', alignItems: 'flex-start', justifyContent: 'space-between', gap: 12 }}>
        <div>
          <span className="settings-card-title">Profile Quality</span>
          <p style={{ fontSize: 12, color: 'var(--text-3)', marginTop: 2 }}>
            Completeness now drives the Dashboard setup checklist and resume matching confidence.
          </p>
        </div>
        <span className={validation.complete ? 'bdg bdg-success' : 'bdg bdg-warning'}>{pct}%</span>
      </div>
      <div className="resume-progress-track" aria-hidden="true">
        <div className="resume-progress-fill" style={{ width: `${pct}%`, background: validationTone(validation.score) }} />
      </div>
      {validation.next_actions.length > 0 && (
        <div style={{ display: 'grid', gap: 6 }}>
          {validation.next_actions.map(item => (
            <div key={item} style={{ display: 'flex', gap: 8, alignItems: 'flex-start', fontSize: 12, color: 'var(--text-2)' }}>
              <span style={{ width: 6, height: 6, borderRadius: 99, background: validationTone(validation.score), marginTop: 7, flexShrink: 0 }} />
              <span>{item}</span>
            </div>
          ))}
        </div>
      )}
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(150px, 1fr))', gap: 8 }}>
        {validation.sections.map(section => (
          <div key={section.id} className="surface-block" style={{ padding: 10 }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', gap: 8, marginBottom: 4 }}>
              <strong style={{ fontSize: 12, color: 'var(--text)' }}>{section.label}</strong>
              {section.counts_toward_score !== false ? (
                <span style={{ fontSize: 11, fontWeight: 800, color: validationTone(section.score) }}>{Math.round(section.score * 100)}%</span>
              ) : (
                <span className="bdg bdg-neutral">Optional</span>
              )}
            </div>
            <p style={{ fontSize: 11, color: !section.counts_toward_score ? 'var(--text-3)' : section.complete ? 'var(--success)' : 'var(--text-3)' }}>
              {sectionStatus(section)}
            </p>
          </div>
        ))}
      </div>
    </div>
  )
}

// ── Section wrapper ───────────────────────────────────────────────────────────

function Section({
  icon, title, defaultOpen = true, lockedOpen = false, children,
}: {
  icon: React.ReactNode; title: string; defaultOpen?: boolean; lockedOpen?: boolean; children: React.ReactNode
}) {
  const [open, setOpen] = useState(defaultOpen)
  const isOpen = lockedOpen || open
  useEffect(() => {
    if (!defaultOpen && !lockedOpen) return undefined
    const timer = window.setTimeout(() => setOpen(true), 0)
    return () => window.clearTimeout(timer)
  }, [defaultOpen, lockedOpen])
  return (
    <div style={{ borderTop: '1px solid var(--border)', paddingTop: 16, marginTop: 16 }}>
      <button
        onClick={() => { if (!lockedOpen) setOpen(v => !v) }}
        aria-expanded={isOpen}
        style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', width: '100%', background: 'none', border: 'none', cursor: lockedOpen ? 'default' : 'pointer', padding: 0, marginBottom: isOpen ? 14 : 0, color: 'var(--text)', fontFamily: 'inherit' }}
      >
        <span style={{ fontWeight: 700, fontSize: 14, display: 'flex', alignItems: 'center', gap: 8 }}>
          {icon}{title}
        </span>
        {lockedOpen
          ? <span className="bdg bdg-success">From resume</span>
          : isOpen ? <ChevronUp size={14} style={{ color: 'var(--text-3)' }} /> : <ChevronDown size={14} style={{ color: 'var(--text-3)' }} />}
      </button>
      {isOpen && children}
    </div>
  )
}

// ── Form field components ─────────────────────────────────────────────────────

function Field({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <label style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
      <span style={{ fontSize: 11, fontWeight: 700, color: 'var(--text-3)', textTransform: 'uppercase', letterSpacing: '0.05em' }}>{label}</span>
      {children}
    </label>
  )
}

function TextInput({
  value, onChange, placeholder, type = 'text',
}: { value: string; onChange: (v: string) => void; placeholder?: string; type?: string }) {
  return (
    <input
      className="form-input"
      type={type}
      value={value}
      onChange={e => onChange(e.target.value)}
      placeholder={placeholder}
    />
  )
}

function PhoneInput({
  code,
  phone,
  onCodeChange,
  onPhoneChange,
}: {
  code: string
  phone: string
  onCodeChange: (v: string) => void
  onPhoneChange: (v: string) => void
}) {
  return (
    <div style={{ display: 'grid', gridTemplateColumns: '150px minmax(0, 1fr)', gap: 8 }}>
      <select
        className="form-input"
        value={code || '+1'}
        onChange={e => onCodeChange(e.target.value)}
        aria-label="Phone country code"
      >
        {PHONE_COUNTRY_CODES.map(item => (
          <option key={item.code} value={item.code}>{item.label}</option>
        ))}
      </select>
      <input
        className="form-input"
        type="tel"
        value={phone}
        onChange={e => onPhoneChange(e.target.value)}
        placeholder="604 555 0100"
        aria-label="Phone number"
      />
    </div>
  )
}

function LocationFields({
  profile,
  onChange,
}: {
  profile: UserProfile
  onChange: (patch: Partial<UserProfile>) => void
}) {
  const country = profile.country ?? 'Canada'
  const regions = locationRegions(country)
  return (
    <>
      <Field label="City">
        <TextInput value={profile.city ?? ''} onChange={v => onChange({ city: v || null })} placeholder="Mission" />
      </Field>
      <Field label={country === 'United States' ? 'State' : 'Province / region'}>
        {regions.length > 0 ? (
          <select
            className="form-input"
            value={profile.province ?? ''}
            onChange={e => onChange({ province: e.target.value || null })}
          >
            <option value="">Select region</option>
            {regions.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
          </select>
        ) : (
          <TextInput value={profile.province ?? ''} onChange={v => onChange({ province: v || null })} placeholder="Province, state, or region" />
        )}
      </Field>
      <Field label="Country">
        <select
          className="form-input"
          value={country}
          onChange={e => onChange({ country: e.target.value || null, province: null })}
        >
          {COUNTRIES.map(item => <option key={item} value={item}>{item}</option>)}
        </select>
      </Field>
      <Field label="Postal / ZIP code">
        <TextInput value={profile.postal_code ?? ''} onChange={v => onChange({ postal_code: v || null })} placeholder={country === 'United States' ? '98101' : 'V2V 1A1'} />
      </Field>
    </>
  )
}

function TextArea({ value, onChange, placeholder, rows = 3 }: { value: string; onChange: (v: string) => void; placeholder?: string; rows?: number }) {
  return (
    <textarea
      className="form-textarea"
      value={value}
      onChange={e => onChange(e.target.value)}
      placeholder={placeholder}
      rows={rows}
    />
  )
}

// ── Tag list (preferred_titles, preferred_locations) ──────────────────────────

function TagList({
  items, onChange, placeholder,
}: { items: string[]; onChange: (items: string[]) => void; placeholder?: string }) {
  const [input, setInput] = useState('')
  const add = () => {
    const v = input.trim()
    if (v && !items.includes(v)) onChange([...items, v])
    setInput('')
  }
  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
      <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6 }}>
        {items.map((item, i) => (
          <span key={i} className="bdg bdg-accent" style={{ display: 'flex', alignItems: 'center', gap: 4 }}>
            {item}
            <button
              type="button"
              aria-label={`Remove ${item}`}
              onClick={() => onChange(items.filter((_, j) => j !== i))}
              style={{ background: 'none', border: 'none', cursor: 'pointer', padding: 0, lineHeight: 1, color: 'inherit', display: 'flex' }}
            >
              <X size={10} />
            </button>
          </span>
        ))}
      </div>
      <div style={{ display: 'flex', gap: 6 }}>
        <input
          className="form-input"
          style={{ flex: 1 }}
          value={input}
          onChange={e => setInput(e.target.value)}
          placeholder={placeholder ?? 'Type and press Enter or Add'}
          onKeyDown={e => { if (e.key === 'Enter') { e.preventDefault(); add() } }}
        />
        <button className="btn btn-sm btn-outline" onClick={add} type="button">
          <Plus size={12} /> Add
        </button>
      </div>
    </div>
  )
}

// ── Certifications editor ─────────────────────────────────────────────────────

function CertificationsEditor({
  certifications, onChange,
}: { certifications: ProfileCertification[]; onChange: (v: ProfileCertification[]) => void }) {
  const add = () => onChange([...certifications, { name: '', issuer: null, year: null, credential_id: null }])
  const remove = (i: number) => onChange(certifications.filter((_, j) => j !== i))
  const update = (i: number, patch: Partial<ProfileCertification>) =>
    onChange(certifications.map((c, j) => j === i ? { ...c, ...patch } : c))

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
      {certifications.map((c, i) => (
        <div key={i} style={{ display: 'flex', gap: 6, alignItems: 'center', flexWrap: 'wrap' }}>
          <input
            className="form-input"
            style={{ flex: '2 1 200px' }}
            value={c.name ?? ''}
            onChange={e => update(i, { name: e.target.value })}
            placeholder="Certification name"
            aria-label={`Certification ${i + 1} name`}
          />
          <input
            className="form-input"
            style={{ flex: '2 1 180px' }}
            value={c.issuer ?? ''}
            onChange={e => update(i, { issuer: e.target.value || null })}
            placeholder="Issuing organization"
            aria-label={`Certification ${i + 1} issuer`}
          />
          <input
            className="form-input"
            style={{ width: 80 }}
            value={c.year ?? ''}
            onChange={e => update(i, { year: e.target.value || null })}
            placeholder="Year"
            aria-label={`Certification ${i + 1} year`}
          />
          <input
            className="form-input"
            style={{ flex: '1 1 140px' }}
            value={c.credential_id ?? ''}
            onChange={e => update(i, { credential_id: e.target.value || null })}
            placeholder="Credential ID"
            aria-label={`Certification ${i + 1} credential ID`}
          />
          <button
            className="icon-btn"
            onClick={() => remove(i)}
            title="Remove certification"
            type="button"
            aria-label={`Remove certification ${c.name || i + 1}`}
          >
            <Trash2 size={13} style={{ color: 'var(--danger)' }} />
          </button>
        </div>
      ))}
      <button className="btn btn-sm btn-ghost" onClick={add} style={{ alignSelf: 'flex-start' }} type="button">
        <Plus size={12} /> Add certification
      </button>
    </div>
  )
}

// ── Skills list ───────────────────────────────────────────────────────────────

type Skill = ProfileSkill

function SkillsEditor({ skills, onChange }: { skills: Skill[]; onChange: (v: Skill[]) => void }) {
  const add = () => onChange([...skills, { skill: '', years: null, level: null }])
  const remove = (i: number) => onChange(skills.filter((_, j) => j !== i))
  const update = (i: number, patch: Partial<Skill>) =>
    onChange(skills.map((s, j) => j === i ? { ...s, ...patch } : s))

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
      {skills.map((s, i) => (
        <div key={i} style={{ display: 'flex', gap: 6, alignItems: 'center' }}>
          <input
            className="form-input"
            style={{ flex: 2 }}
            value={s.skill}
            onChange={e => update(i, { skill: e.target.value })}
            placeholder="Skill name"
            aria-label={`Skill ${i + 1} name`}
          />
          <input
            className="form-input"
            style={{ width: 70 }}
            type="number"
            min={0}
            value={s.years ?? ''}
            onChange={e => update(i, { years: e.target.value ? Number(e.target.value) : null })}
            placeholder="Yrs"
            aria-label={`Skill ${i + 1} years`}
          />
          <select
            className="form-input"
            style={{ width: 110 }}
            value={s.level ?? ''}
            onChange={e => update(i, { level: e.target.value || null })}
            aria-label={`Skill ${i + 1} level`}
          >
            <option value="">Level</option>
            <option value="beginner">Beginner</option>
            <option value="intermediate">Intermediate</option>
            <option value="advanced">Advanced</option>
            <option value="expert">Expert</option>
          </select>
          <button className="icon-btn" onClick={() => remove(i)} title="Remove skill" type="button" aria-label={`Remove skill ${s.skill || i + 1}`}>
            <Trash2 size={13} style={{ color: 'var(--danger)' }} />
          </button>
        </div>
      ))}
      <button className="btn btn-sm btn-ghost" onClick={add} style={{ alignSelf: 'flex-start' }} type="button">
        <Plus size={12} /> Add skill
      </button>
    </div>
  )
}

// ── Work history editor ───────────────────────────────────────────────────────

type WorkEntry = {
  title: string; company: string
  start: string | null; end: string | null; location: string | null
  bullets: string[]
}

function WorkEntryCard({
  entry, onUpdate, onRemove, defaultOpen = false,
}: { entry: WorkEntry; onUpdate: (v: WorkEntry) => void; onRemove: () => void; defaultOpen?: boolean }) {
  const [open, setOpen] = useState(defaultOpen)
  useEffect(() => {
    if (!defaultOpen) return undefined
    const timer = window.setTimeout(() => setOpen(true), 0)
    return () => window.clearTimeout(timer)
  }, [defaultOpen])
  const set = (patch: Partial<WorkEntry>) => onUpdate({ ...entry, ...patch })
  const bulletsText = entry.bullets.join('\n')

  return (
    <div className="surface-block" style={{ display: 'flex', flexDirection: 'column', gap: 0 }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
        <button
          type="button"
          onClick={() => setOpen(v => !v)}
          style={{ flex: 1, background: 'none', border: 'none', cursor: 'pointer', textAlign: 'left', padding: 0, fontFamily: 'inherit' }}
        >
          <p style={{ fontSize: 13, fontWeight: 600, color: 'var(--text)' }}>
            {entry.title || 'New role'}{entry.company ? ` @ ${entry.company}` : ''}
          </p>
          <p style={{ fontSize: 11, color: 'var(--text-3)' }}>
            {[entry.start, entry.end].filter(Boolean).join(' – ')}{entry.location ? ` · ${entry.location}` : ''}
          </p>
        </button>
        <button className="icon-btn" onClick={() => setOpen(v => !v)} type="button" aria-label={open ? 'Collapse work entry' : 'Expand work entry'}>
          {open ? <ChevronUp size={12} /> : <ChevronDown size={12} />}
        </button>
        <button className="icon-btn" onClick={onRemove} title="Remove" type="button" aria-label={`Remove work entry ${entry.title || entry.company || 'new role'}`}>
          <Trash2 size={13} style={{ color: 'var(--danger)' }} />
        </button>
      </div>
      {open && (
        <div style={{ display: 'grid', gap: 10, marginTop: 12 }}>
          <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 8 }}>
            <Field label="Title">
              <TextInput value={entry.title} onChange={v => set({ title: v })} placeholder="Software Engineer" />
            </Field>
            <Field label="Company">
              <TextInput value={entry.company} onChange={v => set({ company: v })} placeholder="Acme Corp" />
            </Field>
            <Field label="Start (YYYY-MM)">
              <TextInput value={entry.start ?? ''} onChange={v => set({ start: v || null })} placeholder="2022-01" />
            </Field>
            <Field label="End (YYYY-MM or 'Present')">
              <TextInput value={entry.end ?? ''} onChange={v => set({ end: v || null })} placeholder="Present" />
            </Field>
          </div>
          <Field label="Location">
            <TextInput value={entry.location ?? ''} onChange={v => set({ location: v || null })} placeholder="Vancouver, BC" />
          </Field>
          <Field label="Bullets (one per line)">
            <TextArea
              value={bulletsText}
              onChange={v => set({ bullets: v.split('\n').map(l => l.trim()).filter(Boolean) })}
              placeholder="Managed team of 5…&#10;Reduced costs by 20%…"
              rows={5}
            />
          </Field>
        </div>
      )}
    </div>
  )
}

function WorkHistoryEditor({ entries, onChange, expandEntries = false }: { entries: WorkEntry[]; onChange: (v: WorkEntry[]) => void; expandEntries?: boolean }) {
  const add = () => onChange([...entries, { title: '', company: '', start: null, end: null, location: null, bullets: [] }])
  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
      {entries.map((e, i) => (
        <WorkEntryCard
          key={i}
          entry={e}
          onUpdate={v => onChange(entries.map((x, j) => j === i ? v : x))}
          onRemove={() => onChange(entries.filter((_, j) => j !== i))}
          defaultOpen={expandEntries}
        />
      ))}
      <button className="btn btn-sm btn-ghost" onClick={add} style={{ alignSelf: 'flex-start' }} type="button">
        <Plus size={12} /> Add position
      </button>
    </div>
  )
}

// ── Education editor ──────────────────────────────────────────────────────────

type EduEntry = { degree: string; institution: string; field: string | null; year: number | string | null }

function EducationEditor({ entries, onChange }: { entries: EduEntry[]; onChange: (v: EduEntry[]) => void }) {
  const add = () => onChange([...entries, { degree: '', institution: '', field: null, year: null }])
  const remove = (i: number) => onChange(entries.filter((_, j) => j !== i))
  const update = (i: number, patch: Partial<EduEntry>) => onChange(entries.map((e, j) => j === i ? { ...e, ...patch } : e))

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
      {entries.map((e, i) => (
        <div key={i} className="surface-block" style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 8 }}>
          <Field label="Degree / Credential">
            <TextInput value={e.degree} onChange={v => update(i, { degree: v })} placeholder="Bachelor of Science" />
          </Field>
          <Field label="Institution">
            <TextInput value={e.institution} onChange={v => update(i, { institution: v })} placeholder="UBC" />
          </Field>
          <Field label="Field of study">
            <TextInput value={e.field ?? ''} onChange={v => update(i, { field: v || null })} placeholder="Computer Science" />
          </Field>
          <div style={{ display: 'flex', alignItems: 'flex-end', gap: 8 }}>
            <Field label="Year">
              <TextInput value={String(e.year ?? '')} onChange={v => update(i, { year: v || null })} placeholder="2020" />
            </Field>
            <button className="icon-btn" onClick={() => remove(i)} title="Remove" style={{ marginBottom: 2 }} type="button" aria-label={`Remove education entry ${e.degree || e.institution || i + 1}`}>
              <Trash2 size={13} style={{ color: 'var(--danger)' }} />
            </button>
          </div>
        </div>
      ))}
      <button className="btn btn-sm btn-ghost" onClick={add} style={{ alignSelf: 'flex-start' }} type="button">
        <Plus size={12} /> Add education
      </button>
    </div>
  )
}

// ── Resume import & history ───────────────────────────────────────────────────

const RESUME_PARSE_STAGES = [
  { min: 0, label: 'Uploading resume' },
  { min: 22, label: 'Extracting text' },
  { min: 48, label: 'Reading profile details' },
  { min: 72, label: 'Saving resume history' },
  { min: 88, label: 'Preparing review prompt' },
]

function ResumeParseProgress({ fileName }: { fileName: string }) {
  const [progress, setProgress] = useState(8)

  useEffect(() => {
    const timer = window.setInterval(() => {
      setProgress(value => {
        if (value >= 92) return value
        const increment = value < 35 ? 7 : value < 70 ? 4 : 2
        return Math.min(92, value + increment)
      })
    }, 420)
    return () => window.clearInterval(timer)
  }, [])

  const stage = [...RESUME_PARSE_STAGES].reverse().find(item => progress >= item.min) ?? RESUME_PARSE_STAGES[0]

  return (
    <div role="status" aria-live="polite" style={{ display: 'grid', gap: 12, maxWidth: 420, margin: '0 auto', width: '100%' }}>
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'center', gap: 10 }}>
        <div className="resume-parse-pulse">
          <Upload size={16} />
        </div>
        <div style={{ textAlign: 'left', minWidth: 0 }}>
          <p style={{ fontSize: 13, fontWeight: 700, color: 'var(--text)' }}>{stage.label}</p>
          <p style={{ fontSize: 11, color: 'var(--text-3)', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
            {fileName}
          </p>
        </div>
      </div>
      <div
        className="resume-progress-track"
        role="progressbar"
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={progress}
        aria-label="Resume parsing progress"
      >
        <div className="resume-progress-fill" style={{ width: `${progress}%` }} />
      </div>
      <div style={{ display: 'flex', justifyContent: 'space-between', gap: 8, fontSize: 11, color: 'var(--text-3)' }}>
        <span>Parsing and matching fields</span>
        <span>{progress}%</span>
      </div>
    </div>
  )
}

function ResumeImportSection({ onImported }: { onImported: (result: ResumeImportResult) => void }) {
  const qc = useQueryClient()
  const inputRef = useRef<HTMLInputElement>(null)
  const [dragOver, setDragOver] = useState(false)
  const [importing, setImporting] = useState(false)
  const [importFileName, setImportFileName] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)

  const doImport = async (file: File) => {
    setImporting(true)
    setImportFileName(file.name)
    setError(null)
    try {
      const result = await resumeApi.importResume(file)
      qc.invalidateQueries({ queryKey: ['resume-active'] })
      qc.invalidateQueries({ queryKey: ['resume-history'] })
      qc.invalidateQueries({ queryKey: ['profile-validation'] })
      if (result.profile_updated && result.profile) {
        qc.setQueryData(['profile'], result.profile)
      }
      onImported(result)
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setImporting(false)
      setImportFileName(null)
    }
  }

  const handleFile = (file: File | undefined) => {
    if (!file) return
    if (!/\.(pdf|docx)$/i.test(file.name)) {
      setError('Only PDF and DOCX files are supported.')
      return
    }
    doImport(file)
  }

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
      <button
        type="button"
        className="resume-upload-dropzone"
        onClick={() => { if (!importing) inputRef.current?.click() }}
        onDragOver={e => { e.preventDefault(); setDragOver(true) }}
        onDragLeave={() => setDragOver(false)}
        onDrop={e => { e.preventDefault(); setDragOver(false); if (!importing) handleFile(e.dataTransfer.files[0]) }}
        disabled={importing}
        style={{
          border: `2px dashed ${dragOver ? 'var(--accent)' : 'var(--border)'}`,
          borderRadius: 8, padding: '24px 16px',
          textAlign: 'center', cursor: importing ? 'wait' : 'pointer',
          background: dragOver ? 'var(--surface-2)' : 'transparent',
          transition: 'all 0.15s',
        }}
      >
        {importing
          ? <ResumeParseProgress fileName={importFileName ?? 'Resume'} />
          : <>
              <Upload size={24} style={{ color: 'var(--text-3)', margin: '0 auto 8px' }} />
              <p style={{ fontSize: 13, color: 'var(--text-2)' }}>Drop PDF or DOCX here, or click to browse</p>
              <p style={{ fontSize: 11, color: 'var(--text-3)', marginTop: 4 }}>Adds a new active resume</p>
            </>
        }
      </button>
      <input ref={inputRef} type="file" accept=".pdf,.docx" style={{ display: 'none' }} onChange={e => handleFile(e.target.files?.[0])} />
      {error && <ErrorBanner message={error} />}
    </div>
  )
}

function ResumeHistorySection() {
  const qc = useQueryClient()
  const [deleteTarget, setDeleteTarget] = useState<ResumeRecord | null>(null)
  const deleteDialogRef = useRef<HTMLDivElement>(null)
  const deleteTriggerRef = useRef<HTMLElement | null>(null)
  const deletePendingRef = useRef(false)
  const [leftId, setLeftId] = useState('')
  const [rightId, setRightId] = useState('')
  const { data: records, isLoading } = useQuery({
    queryKey: ['resume-history'],
    queryFn: resumeApi.history,
  })
  const diff = useMutation<ResumeDiffResult, Error, { leftId: number; rightId: number }>({
    mutationFn: vars => resumeApi.diffResumes(vars.leftId, vars.rightId),
  })
  const activate = useMutation({
    mutationFn: (id: number) => resumeApi.activate(id),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['resume-history'] })
      qc.invalidateQueries({ queryKey: ['resume-active'] })
      qc.invalidateQueries({ queryKey: ['profile-validation'] })
    },
  })
  const remove = useMutation({
    mutationFn: (id: number) => resumeApi.deleteResume(id),
    onSuccess: () => {
      setDeleteTarget(null)
      qc.invalidateQueries({ queryKey: ['resume-history'] })
      qc.invalidateQueries({ queryKey: ['resume-active'] })
      qc.invalidateQueries({ queryKey: ['profile-validation'] })
    },
  })
  useEffect(() => {
    deletePendingRef.current = remove.isPending
  }, [remove.isPending])

  useEffect(() => {
    if (!deleteTarget) return undefined
    const dialog = deleteDialogRef.current
    dialog?.querySelector<HTMLElement>('[data-initial-focus]')?.focus()

    function handleKeyDown(event: KeyboardEvent) {
      if (event.key === 'Escape' && !deletePendingRef.current) {
        event.preventDefault()
        setDeleteTarget(null)
        return
      }
      if (event.key !== 'Tab' || !dialog) return
      const focusable = Array.from(dialog.querySelectorAll<HTMLElement>('button:not(:disabled), [href], input:not(:disabled), select:not(:disabled), textarea:not(:disabled), [tabindex]:not([tabindex="-1"])'))
      if (focusable.length === 0) return
      const first = focusable[0]
      const last = focusable[focusable.length - 1]
      if (event.shiftKey && document.activeElement === first) {
        event.preventDefault()
        last.focus()
      } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault()
        first.focus()
      }
    }

    document.addEventListener('keydown', handleKeyDown)
    return () => {
      document.removeEventListener('keydown', handleKeyDown)
      deleteTriggerRef.current?.focus()
    }
  }, [deleteTarget])

  if (isLoading) return <Spinner label="Loading resume history" />
  if (!records?.length) return (
    <Empty
      message="No resumes imported yet."
      detail="Upload a PDF or DOCX resume above so matching, tailoring, and exports have your real source material."
    />
  )
  const selectedLeftId = leftId || String(records[1]?.id ?? records[0].id)
  const selectedRightId = rightId || String(records[0].id)

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
      {records.length >= 2 && (
        <div className="surface-block" style={{ display: 'grid', gap: 10 }}>
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 10, flexWrap: 'wrap' }}>
            <div>
              <p style={{ fontSize: 13, fontWeight: 700, color: 'var(--text)' }}>Compare resume versions</p>
              <p style={{ fontSize: 11, color: 'var(--text-3)' }}>Review text changes before choosing the active source.</p>
            </div>
            <button className="btn btn-sm btn-outline" type="button" onClick={() => diff.mutate({ leftId: Number(selectedLeftId), rightId: Number(selectedRightId) })} disabled={!selectedLeftId || !selectedRightId || selectedLeftId === selectedRightId || diff.isPending}>
              <GitCompare size={12} /> {diff.isPending ? 'Comparing...' : 'Compare'}
            </button>
          </div>
          <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 8 }}>
            <select className="form-input" value={selectedLeftId} onChange={e => setLeftId(e.target.value)} aria-label="Older resume version">
              {records.map(r => <option key={r.id} value={r.id}>{r.file_name ?? `Resume #${r.id}`} · {r.imported_at?.slice(0, 10)}</option>)}
            </select>
            <select className="form-input" value={selectedRightId} onChange={e => setRightId(e.target.value)} aria-label="Newer resume version">
              {records.map(r => <option key={r.id} value={r.id}>{r.file_name ?? `Resume #${r.id}`} · {r.imported_at?.slice(0, 10)}</option>)}
            </select>
          </div>
          {diff.error && <ErrorBanner message={diff.error.message} />}
          {diff.data && (
            <div style={{ display: 'grid', gap: 8 }}>
              <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                <span className="bdg bdg-success">+{diff.data.summary.added ?? 0} added</span>
                <span className="bdg bdg-danger">-{diff.data.summary.removed ?? 0} removed</span>
                <span className="bdg bdg-neutral">{diff.data.summary.unchanged ?? 0} unchanged</span>
                {diff.data.truncated && <span className="bdg bdg-warning">Preview truncated</span>}
              </div>
              <div style={{ maxHeight: 260, overflow: 'auto', border: '1px solid var(--border)', borderRadius: 8, background: 'var(--surface)' }}>
                {diff.data.lines.map((line, index) => (
                  <div
                    key={`${line.kind}-${index}`}
                    style={{
                      padding: '4px 8px',
                      fontFamily: 'DM Mono, monospace',
                      fontSize: 11,
                      whiteSpace: 'pre-wrap',
                      color: line.kind === 'added' ? 'var(--success)' : line.kind === 'removed' ? 'var(--danger)' : 'var(--text-3)',
                      background: line.kind === 'added' ? 'var(--success-subtle)' : line.kind === 'removed' ? 'var(--danger-subtle)' : 'transparent',
                    }}
                  >
                    {line.kind === 'added' ? '+ ' : line.kind === 'removed' ? '- ' : '  '}{line.text || ' '}
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      )}
      {records.map((r: ResumeRecord) => (
        <div key={r.id} className="surface-block" style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
          <div style={{ flex: 1, minWidth: 0 }}>
            <p style={{ fontSize: 13, fontWeight: 600, color: 'var(--text)', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
              {r.file_name ?? '—'}
            </p>
            <p style={{ fontSize: 11, color: 'var(--text-3)' }}>
              {r.word_count?.toLocaleString()} words · {r.imported_at?.slice(0, 10)}
              {r.file_type && <span className="bdg bdg-neutral" style={{ marginLeft: 6 }}>.{r.file_type}</span>}
            </p>
          </div>
          {r.is_active
            ? <span className="bdg bdg-success" style={{ display: 'flex', alignItems: 'center', gap: 4 }}><CheckCircle size={10} /> Active</span>
            : <button
                className="btn btn-sm btn-ghost"
                onClick={() => activate.mutate(r.id)}
                disabled={activate.isPending || remove.isPending}
              >
                Set active
              </button>
          }
          <button
            className="icon-btn"
            onClick={event => {
              deleteTriggerRef.current = event.currentTarget
              setDeleteTarget(r)
            }}
            disabled={remove.isPending || activate.isPending}
            title="Hard delete resume"
            type="button"
            aria-label={`Delete resume ${r.file_name ?? r.id}`}
          >
            <Trash2 size={13} style={{ color: 'var(--danger)' }} />
          </button>
        </div>
      ))}
      {deleteTarget && (
        <div className="modal-overlay" role="presentation" onClick={() => !remove.isPending && setDeleteTarget(null)}>
          <div
            ref={deleteDialogRef}
            className="modal-box"
            role="dialog"
            aria-modal="true"
            aria-labelledby="delete-resume-title"
            aria-describedby="delete-resume-description"
            style={{ width: 'min(420px, calc(100vw - 32px))' }}
            onClick={e => e.stopPropagation()}
          >
            <div className="modal-header">
              <h2 className="modal-title" id="delete-resume-title">Delete Resume</h2>
              <button
                className="icon-btn"
                onClick={() => setDeleteTarget(null)}
                disabled={remove.isPending}
                title="Close"
                type="button"
                aria-label="Close delete resume dialog"
                data-initial-focus
              >
                <X size={14} />
              </button>
            </div>
            <div className="modal-body" style={{ padding: 18, display: 'grid', gap: 14 }}>
              <div className="surface-block-warning">
                <p style={{ fontSize: 13, fontWeight: 700, color: 'var(--text)', marginBottom: 4 }}>
                  Hard delete {deleteTarget.file_name ?? `resume #${deleteTarget.id}`}?
                </p>
                <p id="delete-resume-description" style={{ fontSize: 12, color: 'var(--text-2)', lineHeight: 1.5 }}>
                  The uploaded resume text will be removed. Your profile fields, saved jobs, tailoring history, and generated documents stay unchanged.
                </p>
              </div>
              <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 8 }}>
                <button
                  className="btn btn-sm btn-outline"
                  onClick={() => setDeleteTarget(null)}
                  disabled={remove.isPending}
                >
                  Cancel
                </button>
                <button
                  className="btn btn-sm btn-danger"
                  onClick={() => remove.mutate(deleteTarget.id)}
                  disabled={remove.isPending}
                >
                  <Trash2 size={12} />
                  {remove.isPending ? 'Deleting...' : 'Delete resume'}
                </button>
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}

// ── Main Profile page ─────────────────────────────────────────────────────────

export function Profile() {
  const qc = useQueryClient()
  const profileImportRef = useRef<HTMLInputElement>(null)
  const [historyRefresh, setHistoryRefresh] = useState(0)
  const [pendingSuggestion, setPendingSuggestion] = useState<{
    profile: UserProfile
    fields: string[]
  } | null>(null)

  const { data: rawProfile, isLoading, error } = useQuery({
    queryKey: ['profile'],
    queryFn: resumeApi.getProfileOrNull,
    retry: false,
  })
  const validation = useQuery({
    queryKey: ['profile-validation'],
    queryFn: resumeApi.validateProfile,
    retry: false,
  })
  const activeResume = useQuery({
    queryKey: ['active-resume'],
    queryFn: resumeApi.activeOrNull,
    retry: false,
  })

  const [draft, setDraft] = useState<Partial<UserProfile> | null>(null)
  const profile = draft ?? (rawProfile ? normalizeProfile(rawProfile) : null)
  const hasImportedResume = Boolean(activeResume.data || historyRefresh > 0)

  const [saveStatus, setSaveStatus] = useState<'idle' | 'saving' | 'saved' | 'error'>('idle')

  const save = useMutation({
    mutationFn: (data: Partial<UserProfile>) => resumeApi.updateProfile(data),
    onMutate: () => setSaveStatus('saving'),
    onSuccess: (updated) => {
      setSaveStatus('saved')
      setDraft(normalizeProfile(updated))
      qc.setQueryData(['profile'], updated)
      qc.invalidateQueries({ queryKey: ['profile-validation'] })
      setTimeout(() => setSaveStatus('idle'), 2500)
    },
    onError: () => setSaveStatus('error'),
  })

  const applyResumeSuggestion = useMutation({
    mutationFn: (data: UserProfile) => resumeApi.updateProfile(data),
    onSuccess: (updated) => {
      const normalized = normalizeProfile(updated)
      setDraft(normalized)
      qc.setQueryData(['profile'], updated)
      qc.invalidateQueries({ queryKey: ['profile-validation'] })
      setPendingSuggestion(null)
      setSaveStatus('saved')
      setTimeout(() => setSaveStatus('idle'), 2500)
    },
    onError: () => setSaveStatus('error'),
  })

  const set = (patch: Partial<UserProfile>) => {
    setDraft(prev => ({ ...(prev ?? emptyProfile()), ...patch }))
    setSaveStatus('idle')
  }

  const exportProfile = useMutation({
    mutationFn: resumeApi.exportProfile,
    onSuccess: data => downloadJson(`jobhunter-profile-${new Date().toISOString().slice(0, 10)}.json`, data),
  })

  const importProfile = useMutation({
    mutationFn: resumeApi.importProfile,
    onSuccess: updated => {
      const normalized = normalizeProfile(updated)
      setDraft(normalized)
      qc.setQueryData(['profile'], updated)
      qc.invalidateQueries({ queryKey: ['profile-validation'] })
      setSaveStatus('saved')
      setTimeout(() => setSaveStatus('idle'), 2500)
    },
    onError: () => setSaveStatus('error'),
  })

  const handleProfileImportFile = async (file: File | undefined) => {
    if (!file) return
    try {
      const data = JSON.parse(await file.text())
      const profileToImport = data.profile ?? data
      importProfile.mutate(normalizeProfile(profileToImport))
    } catch {
      setSaveStatus('error')
    } finally {
      if (profileImportRef.current) profileImportRef.current.value = ''
    }
  }

  const handleResumeImported = (result: ResumeImportResult) => {
    setHistoryRefresh(n => n + 1)
    qc.invalidateQueries({ queryKey: ['active-resume'] })
    if (result.profile_updated && result.profile) {
      const normalized = normalizeProfile(result.profile)
      setDraft(normalized)
      qc.setQueryData(['profile'], result.profile)
      qc.invalidateQueries({ queryKey: ['profile-validation'] })
      setPendingSuggestion(null)
      setSaveStatus('saved')
      setTimeout(() => setSaveStatus('idle'), 2500)
      return
    }
    if (result.profile_suggestions && result.profile_fields.length > 0) {
      setPendingSuggestion({
        profile: normalizeProfile(result.profile_suggestions),
        fields: result.profile_fields,
      })
    } else {
      setPendingSuggestion(null)
    }
  }

  if (isLoading) return (
    <div style={{ display: 'grid', placeItems: 'center', height: '100%' }}>
      <Spinner label="Loading profile" />
    </div>
  )

  // Treat 404 (no profile yet) as an empty profile
  const noProfile = !rawProfile && !draft
  const p = normalizeProfile(profile)

  return (
    <div className="scroll-page">
    <div className="page-content page-content-profile">
      {/* ── Page header ── */}
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 12, flexWrap: 'wrap', marginBottom: 24 }}>
        <div style={{ minWidth: 0, flex: '1 1 180px' }}>
          <h1 className="page-title" style={{ marginBottom: 2 }}>Profile</h1>
          <p className="page-subtitle">Your resume, skills, and job preferences</p>
        </div>
        <div style={{ display: 'flex', alignItems: 'center', gap: 10, flex: '1 1 auto', flexWrap: 'wrap', justifyContent: 'flex-end' }}>
          {saveStatus === 'saving' && <span role="status" style={{ fontSize: 12, color: 'var(--text-3)' }}>Saving…</span>}
          {saveStatus === 'saved' && <span role="status" style={{ fontSize: 12, color: 'var(--success)' }}>Saved</span>}
          {saveStatus === 'error' && <span role="alert" style={{ fontSize: 12, color: 'var(--danger)' }}>Save failed</span>}
          {error && !noProfile && <ErrorBanner message={(error as Error).message} />}
          <input
            ref={profileImportRef}
            type="file"
            accept="application/json,.json"
            style={{ display: 'none' }}
            onChange={e => handleProfileImportFile(e.target.files?.[0])}
          />
          <button
            className="btn btn-sm btn-outline"
            type="button"
            onClick={() => profileImportRef.current?.click()}
            disabled={importProfile.isPending}
          >
            <FileJson size={13} /> Import
          </button>
          <button
            className="btn btn-sm btn-outline"
            type="button"
            onClick={() => exportProfile.mutate()}
            disabled={exportProfile.isPending || noProfile}
          >
            <Download size={13} /> Export
          </button>
          <button
            className="btn btn-md btn-primary"
            disabled={save.isPending}
            onClick={() => save.mutate(p as UserProfile)}
          >
            <Save size={13} />
            {save.isPending ? 'Saving…' : 'Save profile'}
          </button>
        </div>
      </div>

      {noProfile && (
        <div style={{ padding: '12px 16px', background: 'var(--surface-2)', borderRadius: 8, border: '1px solid var(--border)', marginBottom: 16 }}>
          <p style={{ fontSize: 13, color: 'var(--text-2)' }}>No profile yet — fill in your details below and click <strong>Save profile</strong>.</p>
        </div>
      )}

      <ProfileValidationCard validation={validation.data} />
      {(validation.error || exportProfile.error || importProfile.error) && (
        <ErrorBanner message={((validation.error || exportProfile.error || importProfile.error) as Error).message} />
      )}

      {pendingSuggestion && (
        <div className="surface-block" style={{ marginBottom: 16, display: 'flex', alignItems: 'center', gap: 12 }}>
          <div style={{ flex: 1 }}>
            <p style={{ fontSize: 13, fontWeight: 700, color: 'var(--text)', marginBottom: 4 }}>Resume details found</p>
            <p style={{ fontSize: 12, color: 'var(--text-2)' }}>
              Update profile fields from this resume: {pendingSuggestion.fields.map(profileFieldLabel).join(', ')}.
            </p>
          </div>
          <button
            className="btn btn-sm btn-primary"
            onClick={() => applyResumeSuggestion.mutate(pendingSuggestion.profile)}
            disabled={applyResumeSuggestion.isPending}
          >
            {applyResumeSuggestion.isPending ? 'Updating…' : 'Update profile'}
          </button>
          <button
            className="btn btn-sm btn-outline"
            onClick={() => setPendingSuggestion(null)}
            disabled={applyResumeSuggestion.isPending}
          >
            Keep existing
          </button>
        </div>
      )}

      {/* ── Personal Info ── */}
      <Section icon={<UserCircle size={15} style={{ color: 'var(--accent)' }} />} title="Personal Info" lockedOpen={hasImportedResume}>
        <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 12 }}>
          <Field label="Full name">
            <TextInput value={p.full_name ?? ''} onChange={v => set({ full_name: v || null })} placeholder="Jane Smith" />
          </Field>
          <Field label="Current title">
            <TextInput value={p.current_title ?? ''} onChange={v => set({ current_title: v || null })} placeholder="Software Engineer" />
          </Field>
          <Field label="Email">
            <TextInput value={p.email ?? ''} onChange={v => set({ email: v || null })} placeholder="jane@example.com" type="email" />
          </Field>
          <Field label="Phone">
            <PhoneInput
              code={p.phone_country_code ?? '+1'}
              phone={p.phone ?? ''}
              onCodeChange={v => set({ phone_country_code: v || '+1' })}
              onPhoneChange={v => set({ phone: v || null })}
            />
          </Field>
          <LocationFields profile={p} onChange={set} />
          <div style={{ gridColumn: '1 / -1' }}>
            <Field label="LinkedIn URL">
              <TextInput value={p.linkedin_url ?? ''} onChange={v => set({ linkedin_url: v || null })} placeholder="https://linkedin.com/in/janesmith" />
            </Field>
          </div>
          <Field label="Years of experience">
            <TextInput value={String(p.years_experience ?? '')} onChange={v => set({ years_experience: v ? Number(v) || v : null })} placeholder="5" type="number" />
          </Field>
          <div style={{ gridColumn: '1 / -1' }}>
            <Field label="Professional summary">
              <TextArea value={p.summary ?? ''} onChange={v => set({ summary: v || null })} placeholder="A brief bio or objective statement for your resume header…" rows={4} />
            </Field>
          </div>
        </div>
      </Section>

      {/* ── Target Roles ── */}
      <Section icon={<Briefcase size={15} style={{ color: 'var(--accent)' }} />} title="Target Roles">
        <Field label="Job titles you're applying for">
          <TagList
            items={p.preferred_titles}
            onChange={v => set({ preferred_titles: v })}
            placeholder="e.g. Software Engineer"
          />
        </Field>
      </Section>

      {/* ── Skills ── */}
      <Section icon={<Star size={15} style={{ color: 'var(--accent)' }} />} title="Skills" lockedOpen={hasImportedResume}>
        <SkillsEditor skills={p.skills} onChange={v => set({ skills: v })} />
      </Section>

      {/* ── Work History ── */}
      <Section icon={<Briefcase size={15} style={{ color: 'var(--accent)' }} />} title="Work History" lockedOpen={hasImportedResume}>
        <WorkHistoryEditor
          entries={p.work_experience as WorkEntry[]}
          onChange={v => set({ work_experience: v })}
          expandEntries={hasImportedResume}
        />
      </Section>

      {/* ── Education & Certifications ── */}
      <Section icon={<GraduationCap size={15} style={{ color: 'var(--accent)' }} />} title="Education & Certifications" lockedOpen={hasImportedResume}>
        <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
          <div>
            <p style={{ fontSize: 11, fontWeight: 700, color: 'var(--text-3)', textTransform: 'uppercase', letterSpacing: '0.05em', marginBottom: 10 }}>Education</p>
            <EducationEditor entries={p.education as EduEntry[]} onChange={v => set({ education: v })} />
          </div>
          <div>
            <p style={{ fontSize: 11, fontWeight: 700, color: 'var(--text-3)', textTransform: 'uppercase', letterSpacing: '0.05em', marginBottom: 10 }}>Certifications</p>
            <CertificationsEditor certifications={p.certifications} onChange={v => set({ certifications: v })} />
          </div>
        </div>
      </Section>

      {/* ── Job Preferences ── */}
      <Section icon={<MapPin size={15} style={{ color: 'var(--accent)' }} />} title="Job Preferences">
        <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 12 }}>
          <Field label="Min salary (CAD/yr)">
            <TextInput value={String(p.salary_min ?? '')} onChange={v => set({ salary_min: v ? Number(v) : null })} placeholder="70000" type="number" />
          </Field>
          <Field label="Max salary (CAD/yr)">
            <TextInput value={String(p.salary_max ?? '')} onChange={v => set({ salary_max: v ? Number(v) : null })} placeholder="120000" type="number" />
          </Field>
          <Field label="Work type">
            <select
              className="form-input"
              value={p.work_type ?? ''}
              onChange={e => set({ work_type: e.target.value || null })}
            >
              <option value="">Any</option>
              <option value="onsite">Onsite</option>
              <option value="remote">Remote</option>
              <option value="hybrid">Hybrid</option>
            </select>
          </Field>
          <div style={{ gridColumn: '1 / -1' }}>
            <Field label="Preferred locations">
              <TagList items={p.preferred_locations} onChange={v => set({ preferred_locations: v })} placeholder="e.g. Vancouver, BC" />
            </Field>
          </div>
        </div>
      </Section>

      {/* ── Resume Import ── */}
      <Section icon={<Upload size={15} style={{ color: 'var(--accent)' }} />} title="Import Resume" lockedOpen={hasImportedResume}>
        <ResumeImportSection onImported={handleResumeImported} />
      </Section>

      {/* ── Resume History ── */}
      <Section key={`resume-history-${historyRefresh}`} icon={<BookOpen size={15} style={{ color: 'var(--accent)' }} />} title="Resume History" defaultOpen={historyRefresh > 0 || hasImportedResume} lockedOpen={hasImportedResume}>
        <ResumeHistorySection />
      </Section>

      {/* Bottom save button for long pages */}
      <div style={{ marginTop: 28, display: 'flex', justifyContent: 'flex-end' }}>
        <button
          className="btn btn-md btn-primary"
          disabled={save.isPending}
          onClick={() => save.mutate(p as UserProfile)}
        >
          <Save size={13} />
          {save.isPending ? 'Saving…' : 'Save profile'}
        </button>
      </div>
    </div>
    </div>
  )
}
