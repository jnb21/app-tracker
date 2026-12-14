import { useState, type FormEvent } from 'react'
import { useNavigate } from 'react-router'
import { messageOf } from './api/client'
import { profile } from './api/endpoints'
import { AuthLayout } from './auth/AuthLayout'
import { Field } from './components/Field'
import { useSession } from './lib/session'
import { SEASONS, nextTerm } from './lib/terms'

/** The welcome survey: which version, and the first term (purpose.md, section 2). */
export function Onboarding() {
  const navigate = useNavigate()
  const { setMe } = useSession()
  const suggested = nextTerm()
  const [mode, setMode] = useState<'internship' | 'full_time'>('internship')
  const [season, setSeason] = useState(suggested.season)
  const [year, setYear] = useState(suggested.year)
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  async function submit(event: FormEvent) {
    event.preventDefault()
    setBusy(true)
    setError(null)
    try {
      const result = await profile.onboard({ mode, term_season: season, term_year: year })
      setMe(result.me)
      navigate(`/searches/${result.search.id}`, { replace: true })
    } catch (failure) {
      setError(messageOf(failure))
      setBusy(false)
    }
  }

  return (
    <AuthLayout title="Welcome to App Tracker">
      <form onSubmit={submit}>
        {error && (
          <p className="alert alert-error" role="alert">
            {error}
          </p>
        )}
        <fieldset className="choices">
          <legend className="label">What are you looking for?</legend>
          <label className="choice">
            <input
              type="radio"
              name="mode"
              checked={mode === 'internship'}
              onChange={() => setMode('internship')}
            />
            <span>
              <strong>Internships</strong>
              <span className="muted">Co-op terms, one search per term</span>
            </span>
          </label>
          <label className="choice">
            <input
              type="radio"
              name="mode"
              checked={mode === 'full_time'}
              onChange={() => setMode('full_time')}
            />
            <span>
              <strong>Full-time jobs</strong>
              <span className="muted">Coming soon: you'll start with internships</span>
            </span>
          </label>
        </fieldset>
        <div className="term-pick">
          <Field label="First term">
            {(props) => (
              <select
                {...props}
                className="input"
                value={season}
                onChange={(e) => setSeason(e.target.value as typeof season)}
              >
                {SEASONS.map((s) => (
                  <option key={s.id} value={s.id}>
                    {s.label}
                  </option>
                ))}
              </select>
            )}
          </Field>
          <Field label="Year">
            {(props) => (
              <input
                {...props}
                className="input"
                type="number"
                min={2016}
                max={2100}
                value={year}
                onChange={(e) => setYear(Number(e.target.value))}
              />
            )}
          </Field>
        </div>
        <button className="btn btn-primary btn-block" disabled={busy}>
          {busy ? 'Setting up…' : 'Get started'}
        </button>
      </form>
    </AuthLayout>
  )
}
