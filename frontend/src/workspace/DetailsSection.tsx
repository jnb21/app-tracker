import { useState, type FormEvent } from 'react'
import { ApiError, messageOf } from '../api/client'
import { applications, type Application, type ApplicationChanges } from '../api/endpoints'
import { Field, fieldErrors } from '../components/Field'
import { formatDay } from '../lib/dates'
import { useWorkspace } from './workspace'

const WORK_MODES = { remote: 'Remote', hybrid: 'Hybrid', onsite: 'On site' } as const

/** The application's fields, read-only until "Edit". Only changed fields are sent. */
export function DetailsSection({ application }: { application: Application }) {
  const { changed } = useWorkspace()
  const [editing, setEditing] = useState(false)
  const [form, setForm] = useState(application)
  const [errors, setErrors] = useState<Record<string, string>>({})
  const [busy, setBusy] = useState(false)

  function start() {
    setForm(application)
    setErrors({})
    setEditing(true)
  }

  async function save(event: FormEvent) {
    event.preventDefault()
    const fields = [
      'company',
      'role',
      'location',
      'work_mode',
      'posting_url',
      'applied_on',
      'job_description',
    ] as const
    const changes: Record<string, unknown> = {}
    for (const key of fields) if (form[key] !== application[key]) changes[key] = form[key] || null
    if (!Object.keys(changes).length) return setEditing(false)
    setBusy(true)
    try {
      await applications.update(application.id, changes as ApplicationChanges)
      changed()
      setEditing(false)
    } catch (error) {
      if (error instanceof ApiError && error.fields.length) setErrors(fieldErrors(error.fields))
      else if (error instanceof ApiError && error.code === 'date_in_future')
        setErrors({ applied_on: error.message })
      else setErrors({ form: messageOf(error) })
    } finally {
      setBusy(false)
    }
  }

  const set = (key: keyof Application) => (e: { target: { value: string } }) =>
    setForm({ ...form, [key]: e.target.value })

  if (!editing) {
    return (
      <section className="section" aria-labelledby="details-title">
        <div className="section-head">
          <h3 id="details-title" className="section-title">
            Details
          </h3>
          <button type="button" className="btn btn-ghost" onClick={start}>
            Edit
          </button>
        </div>
        <dl className="facts">
          <dt>Location</dt>
          <dd>{application.location || '—'}</dd>
          <dt>Work mode</dt>
          <dd>
            {application.work_mode
              ? WORK_MODES[application.work_mode as keyof typeof WORK_MODES]
              : '—'}
          </dd>
          <dt>Applied</dt>
          <dd>{formatDay(application.applied_on, true)}</dd>
        </dl>
        {application.job_description && (
          <div className="description">{application.job_description}</div>
        )}
      </section>
    )
  }

  return (
    <section className="section" aria-labelledby="details-title">
      <h3 id="details-title" className="section-title">
        Edit details
      </h3>
      <form className="stack" onSubmit={save} noValidate>
        {errors.form && (
          <p className="alert alert-error" role="alert">
            {errors.form}
          </p>
        )}
        <Field label="Company" error={errors.company}>
          {(p) => <input {...p} className="input" value={form.company} onChange={set('company')} />}
        </Field>
        <Field label="Role" error={errors.role}>
          {(p) => <input {...p} className="input" value={form.role} onChange={set('role')} />}
        </Field>
        <Field label="Location" error={errors.location}>
          {(p) => (
            <input
              {...p}
              className="input"
              value={form.location ?? ''}
              onChange={set('location')}
            />
          )}
        </Field>
        <Field label="Work mode">
          {(p) => (
            <select
              {...p}
              className="input"
              value={form.work_mode ?? ''}
              onChange={set('work_mode')}
            >
              <option value="">Not specified</option>
              {Object.entries(WORK_MODES).map(([id, label]) => (
                <option key={id} value={id}>
                  {label}
                </option>
              ))}
            </select>
          )}
        </Field>
        <Field label="Posting link" error={errors.posting_url}>
          {(p) => (
            <input
              {...p}
              className="input"
              type="url"
              value={form.posting_url ?? ''}
              onChange={set('posting_url')}
            />
          )}
        </Field>
        <Field label="Applied on" error={errors.applied_on}>
          {(p) => (
            <input
              {...p}
              className="input"
              type="date"
              value={form.applied_on ?? ''}
              onChange={set('applied_on')}
            />
          )}
        </Field>
        <Field label="Job description" error={errors.job_description}>
          {(p) => (
            <textarea
              {...p}
              className="input"
              rows={6}
              value={form.job_description ?? ''}
              onChange={set('job_description')}
            />
          )}
        </Field>
        <div className="item-actions">
          <button className="btn btn-primary" disabled={busy}>
            {busy ? 'Saving…' : 'Save'}
          </button>
          <button type="button" className="btn btn-secondary" onClick={() => setEditing(false)}>
            Cancel
          </button>
        </div>
      </form>
    </section>
  )
}
