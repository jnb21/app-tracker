import { useState, type FormEvent, type ReactNode } from 'react'
import { ApiError, messageOf } from '../api/client'
import { profile, type Session } from '../api/endpoints'
import { Dialog } from '../components/Dialog'
import { Field } from '../components/Field'
import { useToast } from '../components/Toast'
import { formatMoment } from '../lib/dates'
import { useMe, useSession } from '../lib/session'
import { readTheme, saveTheme, type ThemeChoice } from '../lib/theme'
import { useAsync } from '../workspace/useAsync'
import './Settings.css'

export function Settings() {
  const { is_demo: demo } = useMe()
  return (
    <div className="settings">
      <h1>Settings</h1>
      {demo && (
        <p className="alert alert-info">
          This is the shared demo account, so only the appearance can be changed here. Create your
          own account to try the rest.
        </p>
      )}
      <Locked when={demo}>
        <ProfileSection />
      </Locked>
      <AppearanceSection />
      <Locked when={demo}>
        <PasswordSection />
        <EmailSection />
        <DevicesSection />
        <DeleteSection />
      </Locked>
    </div>
  )
}

/** On the shared demo account, every control inside is disabled (the API refuses them too). */
function Locked({ when, children }: { when: boolean; children: ReactNode }) {
  if (!when) return children
  return (
    <fieldset className="settings-locked" disabled>
      {children}
    </fieldset>
  )
}

function Section({ title, children }: { title: string; children: ReactNode }) {
  const id = `settings-${title.toLowerCase().replace(/\W+/g, '-')}`
  return (
    <section className="settings-section" aria-labelledby={id}>
      <h2 id={id}>{title}</h2>
      {children}
    </section>
  )
}

function useSubmit() {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<ApiError | null>(null)
  const [done, setDone] = useState<string | null>(null)
  async function run(action: () => Promise<string>) {
    setBusy(true)
    setError(null)
    setDone(null)
    try {
      setDone(await action())
    } catch (failure) {
      setError(
        failure instanceof ApiError ? failure : new ApiError(0, 'unknown', messageOf(failure)),
      )
    } finally {
      setBusy(false)
    }
  }
  return { busy, error, done, run }
}

function ProfileSection() {
  const me = useMe()
  const { setMe } = useSession()
  const [name, setName] = useState(me.display_name ?? '')
  const [phone, setPhone] = useState(me.phone ?? '')
  const [zone, setZone] = useState(me.time_zone)
  const [reminders, setReminders] = useState(me.reminder_emails)
  const { busy, error, done, run } = useSubmit()
  const zones = Intl.supportedValuesOf('timeZone')

  function submit(event: FormEvent) {
    event.preventDefault()
    void run(async () => {
      setMe(
        await profile.update({
          display_name: name || null,
          phone: phone || null,
          time_zone: zone,
          reminder_emails: reminders,
        }),
      )
      return 'Saved.'
    })
  }

  const fieldProblem = (f: string) => error?.fields.find((x) => x.field === f)?.problem
  return (
    <Section title="Profile">
      <form className="form-grid-2" onSubmit={submit} noValidate>
        <Field label="Name">
          {(p) => (
            <input
              {...p}
              className="input"
              maxLength={100}
              value={name}
              onChange={(e) => setName(e.target.value)}
            />
          )}
        </Field>
        <Field
          label="Phone"
          hint="With the country code, e.g. +14165551234"
          error={fieldProblem('phone') && 'Use the format +14165551234.'}
        >
          {(p) => (
            <input
              {...p}
              className="input"
              type="tel"
              value={phone}
              onChange={(e) => setPhone(e.target.value.replace(/[\s()-]/g, ''))}
            />
          )}
        </Field>
        <Field
          label="Time zone"
          hint="Reminders arrive at 8:00 here."
          error={error?.code === 'invalid_time_zone' ? error.message : null}
        >
          {(p) => (
            <select {...p} className="input" value={zone} onChange={(e) => setZone(e.target.value)}>
              {zones.map((z) => (
                <option key={z} value={z}>
                  {z.replaceAll('_', ' ')}
                </option>
              ))}
            </select>
          )}
        </Field>
        <label className="checkbox span-2">
          <input
            type="checkbox"
            checked={reminders}
            onChange={(e) => setReminders(e.target.checked)}
          />
          Email me reminders before interviews and deadlines
        </label>
        <div className="span-2 settings-actions">
          <button className="btn btn-primary" disabled={busy}>
            Save profile
          </button>
          <Status
            error={
              error && !error.fields.length && error.code !== 'invalid_time_zone'
                ? error.message
                : null
            }
            done={done}
          />
        </div>
      </form>
    </Section>
  )
}

function AppearanceSection() {
  const [choice, setChoice] = useState<ThemeChoice>(readTheme())
  return (
    <Section title="Appearance">
      <div className="segmented" role="radiogroup" aria-label="Theme">
        {(['system', 'light', 'dark'] as const).map((c) => (
          <button
            key={c}
            type="button"
            role="radio"
            aria-checked={choice === c}
            onClick={() => {
              setChoice(c)
              saveTheme(c)
            }}
          >
            {c === 'system' ? 'System' : c === 'light' ? 'Light' : 'Dark'}
          </button>
        ))}
      </div>
      <p className="muted settings-note">Remembered on this browser.</p>
    </Section>
  )
}

function PasswordSection() {
  const [current, setCurrent] = useState('')
  const [next, setNext] = useState('')
  const { busy, error, done, run } = useSubmit()

  function submit(event: FormEvent) {
    event.preventDefault()
    void run(async () => {
      await profile.changePassword(current, next)
      setCurrent('')
      setNext('')
      return 'Changed. Your other devices were signed out.'
    })
  }

  return (
    <Section title="Password">
      <form className="form-grid-2" onSubmit={submit} noValidate>
        <Field
          label="Current password"
          error={error?.code === 'wrong_password' ? error.message : null}
        >
          {(p) => (
            <input
              {...p}
              className="input"
              type="password"
              autoComplete="current-password"
              value={current}
              onChange={(e) => setCurrent(e.target.value)}
            />
          )}
        </Field>
        <Field
          label="New password"
          hint="At least 12 characters."
          error={error?.code.startsWith('password_') ? error.message : null}
        >
          {(p) => (
            <input
              {...p}
              className="input"
              type="password"
              autoComplete="new-password"
              value={next}
              onChange={(e) => setNext(e.target.value)}
            />
          )}
        </Field>
        <div className="span-2 settings-actions">
          <button className="btn btn-secondary" disabled={busy || !current || !next}>
            Change password
          </button>
          <Status
            done={done}
            error={
              error && error.code !== 'wrong_password' && !error.code.startsWith('password_')
                ? error.message
                : null
            }
          />
        </div>
      </form>
    </Section>
  )
}

function EmailSection() {
  const me = useMe()
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const { busy, error, done, run } = useSubmit()

  function submit(event: FormEvent) {
    event.preventDefault()
    void run(async () => {
      const { message } = await profile.changeEmail(email, password)
      setPassword('')
      return message
    })
  }

  return (
    <Section title="Email">
      <p className="settings-note">
        Signed in as <strong>{me.email}</strong>
        {!me.email_verified && ' (not confirmed yet)'}
      </p>
      <form className="form-grid-2" onSubmit={submit} noValidate>
        <Field
          label="New email"
          error={
            error && ['invalid_email', 'same_email'].includes(error.code) ? error.message : null
          }
        >
          {(p) => (
            <input
              {...p}
              className="input"
              type="email"
              autoComplete="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
            />
          )}
        </Field>
        <Field
          label="Current password"
          error={error?.code === 'wrong_password' ? error.message : null}
        >
          {(p) => (
            <input
              {...p}
              className="input"
              type="password"
              autoComplete="current-password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
            />
          )}
        </Field>
        <div className="span-2 settings-actions">
          <button className="btn btn-secondary" disabled={busy || !email || !password}>
            Send a confirmation link
          </button>
          <Status
            done={done}
            error={
              error && !['invalid_email', 'same_email', 'wrong_password'].includes(error.code)
                ? error.message
                : null
            }
          />
        </div>
      </form>
    </Section>
  )
}

function DevicesSection() {
  const toast = useToast()
  const { setMe } = useSession()
  const sessions = useAsync(() => profile.sessions(), [])

  async function end(s: Session) {
    try {
      await profile.endSession(s.id)
      if (s.current) setMe(null)
      else sessions.reload()
    } catch (error) {
      toast(messageOf(error))
    }
  }

  return (
    <Section title="Signed-in devices">
      <ul className="devices">
        {sessions.data?.map((s) => (
          <li key={s.id}>
            <div>
              <p>
                {describeAgent(s.user_agent)}
                {s.current && <span className="tag device-current">This device</span>}
              </p>
              <p className="muted settings-note">
                Last active {formatMoment(s.last_seen_at)}
                {s.ip && ` · ${s.ip}`}
              </p>
            </div>
            <button type="button" className="btn btn-ghost" onClick={() => void end(s)}>
              Sign out
            </button>
          </li>
        ))}
      </ul>
      <button
        type="button"
        className="btn btn-secondary"
        onClick={() => void profile.endAllSessions().then(() => setMe(null))}
      >
        Sign out everywhere
      </button>
    </Section>
  )
}

/** "Chrome on macOS" from a user agent, without a library: good enough to recognise a device. */
function describeAgent(agent: string | null): string {
  if (!agent) return 'Unknown device'
  const browser = /Edg\//.test(agent)
    ? 'Edge'
    : /Firefox\//.test(agent)
      ? 'Firefox'
      : /Chrome\//.test(agent)
        ? 'Chrome'
        : /Safari\//.test(agent)
          ? 'Safari'
          : 'Browser'
  const os = /iPhone|iPad/.test(agent)
    ? 'iOS'
    : /Android/.test(agent)
      ? 'Android'
      : /Mac OS X/.test(agent)
        ? 'macOS'
        : /Windows/.test(agent)
          ? 'Windows'
          : /Linux/.test(agent)
            ? 'Linux'
            : ''
  return os ? `${browser} on ${os}` : browser
}

function DeleteSection() {
  const { setMe } = useSession()
  const [open, setOpen] = useState(false)
  const [password, setPassword] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  async function confirm(event: FormEvent) {
    event.preventDefault()
    setBusy(true)
    try {
      await profile.deleteAccount(password)
      setMe(null) // signed out everywhere; signing in again offers to restore
    } catch (failure) {
      setError(messageOf(failure))
      setBusy(false)
    }
  }

  return (
    <Section title="Delete account">
      <p className="settings-note">
        Everything is deleted 7 days after you ask. Until then, signing in lets you restore it.
      </p>
      <button type="button" className="btn btn-danger" onClick={() => setOpen(true)}>
        Delete my account
      </button>
      <Dialog
        open={open}
        title="Delete your account?"
        onClose={() => setOpen(false)}
        footer={
          <>
            <button type="button" className="btn btn-secondary" onClick={() => setOpen(false)}>
              Keep my account
            </button>
            <button
              type="submit"
              form="delete-account"
              className="btn btn-danger"
              disabled={busy || !password}
            >
              Delete my account
            </button>
          </>
        }
      >
        <form id="delete-account" className="stack" onSubmit={confirm}>
          <p>
            Your searches, applications, notes and events will be deleted for good in 7 days. You'll
            be signed out everywhere now.
          </p>
          <Field label="Your password" error={error}>
            {(p) => (
              <input
                {...p}
                className="input"
                type="password"
                autoComplete="current-password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
              />
            )}
          </Field>
        </form>
      </Dialog>
    </Section>
  )
}

function Status({ done, error }: { done: string | null; error: string | null }) {
  if (error)
    return (
      <p className="alert alert-error" role="alert">
        {error}
      </p>
    )
  if (done)
    return (
      <p className="muted settings-note" role="status">
        {done}
      </p>
    )
  return null
}
