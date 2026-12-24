import { Wand2 } from 'lucide-react'
import { useRef, useState, type FormEvent } from 'react'
import { ApiError, messageOf } from '../api/client'
import { applications, type NewApplication, type Stage } from '../api/endpoints'
import { Dialog } from '../components/Dialog'
import { Field, fieldErrors } from '../components/Field'
import { useToast } from '../components/Toast'
import { todayIso } from '../lib/dates'
import { descriptionWarning, importNote, importPosting } from '../lib/postings'
import { STAGES } from '../lib/stages'
import { useWorkspace } from './workspace'

type Props = {
  open: boolean
  searchId: number
  onClose: () => void
  onCreated: (id: number) => void
}

const EMPTY = {
  posting_url: '',
  company: '',
  role: '',
  location: '',
  work_mode: '',
  job_description: '',
  stage: 'applied' as Stage,
  applied_on: '',
}

/** Paste a link to fill the form (no AI: the page's own job data), check, save. Says so when the
 * page didn't give the whole job description. */
export function AddApplicationDialog({ open, searchId, onClose, onCreated }: Props) {
  const toast = useToast()
  const { changed } = useWorkspace()
  const [form, setForm] = useState(EMPTY)
  const [errors, setErrors] = useState<Record<string, string>>({})
  const [filling, setFilling] = useState(false)
  const [fillNote, setFillNote] = useState<string | null>(null)
  const [descriptionNote, setDescriptionNote] = useState<string | null>(null)
  // The import the form is waiting for. Closing the form or starting another one changes it, so
  // a late answer never fills in the wrong form.
  const currentImport = useRef(0)
  const [duplicate, setDuplicate] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  function close() {
    currentImport.current += 1
    setForm(EMPTY)
    setErrors({})
    setFilling(false)
    setFillNote(null)
    setDescriptionNote(null)
    setDuplicate(null)
    onClose()
  }

  const set = (key: keyof typeof EMPTY) => (e: { target: { value: string } }) => {
    setForm((f) => ({ ...f, [key]: e.target.value }))
    setDuplicate(null)
  }

  async function autofill() {
    if (!/^https?:\/\/\S+$/.test(form.posting_url.trim())) {
      setErrors({ posting_url: 'Paste a full link, starting with https://' })
      return
    }
    const thisImport = ++currentImport.current
    const isCurrent = () => currentImport.current === thisImport
    setFilling(true)
    setErrors({})
    setFillNote(null)
    setDescriptionNote(null)
    try {
      const found = await importPosting(form.posting_url.trim(), isCurrent)
      if (!found) return
      setForm((f) => ({
        ...f,
        company: found.company ?? f.company,
        role: found.role ?? f.role,
        location: found.location ?? f.location,
        work_mode: found.work_mode ?? f.work_mode,
        job_description: found.job_description ?? f.job_description,
      }))
      setFillNote(importNote(found))
      // No warning about finding nothing if the user had already pasted the text themselves.
      const alreadyPasted = !found.job_description && form.job_description.trim()
      setDescriptionNote(alreadyPasted ? null : descriptionWarning(found))
    } catch (error) {
      if (isCurrent()) setFillNote(messageOf(error))
    } finally {
      if (isCurrent()) setFilling(false)
    }
  }

  async function save(event: FormEvent, confirmDuplicate = false) {
    event.preventDefault()
    setBusy(true)
    setErrors({})
    const body: NewApplication = {
      company: form.company,
      role: form.role,
      location: form.location || null,
      work_mode: (form.work_mode || null) as NewApplication['work_mode'],
      posting_url: form.posting_url.trim() || null,
      job_description: form.job_description || null,
      stage: form.stage,
      applied_on: form.stage === 'saved' ? null : form.applied_on || null,
      confirm_duplicate: confirmDuplicate,
    }
    try {
      const created = await applications.create(searchId, body)
      changed()
      close()
      onCreated(created.id)
      toast(`Added ${created.company}`)
    } catch (error) {
      if (error instanceof ApiError && error.code === 'possible_duplicate')
        setDuplicate(error.message)
      else if (error instanceof ApiError && error.code === 'date_in_future')
        setErrors({ applied_on: error.message })
      else if (error instanceof ApiError && error.fields.length)
        setErrors(fieldErrors(error.fields))
      else setErrors({ form: messageOf(error) })
    } finally {
      setBusy(false)
    }
  }

  return (
    <Dialog
      open={open}
      title="Add an application"
      onClose={close}
      wide
      footer={
        duplicate ? (
          <>
            <button type="button" className="btn btn-secondary" onClick={() => setDuplicate(null)}>
              Go back
            </button>
            <button
              type="button"
              className="btn btn-primary"
              disabled={busy}
              onClick={(e) => void save(e, true)}
            >
              Save anyway
            </button>
          </>
        ) : (
          <>
            <button type="button" className="btn btn-secondary" onClick={close}>
              Cancel
            </button>
            <button
              type="submit"
              form="add-application"
              className="btn btn-primary"
              disabled={busy}
            >
              {busy ? 'Saving…' : 'Save application'}
            </button>
          </>
        )
      }
    >
      <form id="add-application" className="form-grid-2" onSubmit={(e) => void save(e)} noValidate>
        {errors.form && (
          <p className="alert alert-error span-2" role="alert">
            {errors.form}
          </p>
        )}
        {duplicate && (
          <p className="alert alert-info span-2" role="alert">
            {duplicate}
          </p>
        )}
        <div className="span-2 autofill">
          <Field
            label="Posting link"
            error={errors.posting_url}
            hint={fillNote ?? 'Paste it to fill in the rest.'}
          >
            {(p) => (
              <input
                {...p}
                className="input"
                type="url"
                placeholder="https://"
                value={form.posting_url}
                onChange={set('posting_url')}
              />
            )}
          </Field>
          <button
            type="button"
            className="btn btn-secondary"
            onClick={() => void autofill()}
            disabled={filling || !form.posting_url}
          >
            <Wand2 size={16} aria-hidden /> {filling ? 'Reading…' : 'Fill from link'}
          </button>
        </div>
        <Field label="Company" error={errors.company}>
          {(p) => (
            <input
              {...p}
              className="input"
              required
              maxLength={120}
              value={form.company}
              onChange={set('company')}
            />
          )}
        </Field>
        <Field label="Role" error={errors.role}>
          {(p) => (
            <input
              {...p}
              className="input"
              required
              maxLength={200}
              value={form.role}
              onChange={set('role')}
            />
          )}
        </Field>
        <Field label="Location" error={errors.location}>
          {(p) => (
            <input
              {...p}
              className="input"
              maxLength={120}
              value={form.location}
              onChange={set('location')}
            />
          )}
        </Field>
        <Field label="Work mode">
          {(p) => (
            <select {...p} className="input" value={form.work_mode} onChange={set('work_mode')}>
              <option value="">Not specified</option>
              <option value="remote">Remote</option>
              <option value="hybrid">Hybrid</option>
              <option value="onsite">On site</option>
            </select>
          )}
        </Field>
        <Field label="Stage">
          {(p) => (
            <select {...p} className="input" value={form.stage} onChange={set('stage')}>
              {STAGES.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.label}
                </option>
              ))}
            </select>
          )}
        </Field>
        {form.stage !== 'saved' && (
          <Field label="Applied on" error={errors.applied_on} hint="Leave empty for today.">
            {(p) => (
              <input
                {...p}
                className="input"
                type="date"
                max={todayIso()}
                value={form.applied_on}
                onChange={set('applied_on')}
              />
            )}
          </Field>
        )}
        <div className="span-2">
          {descriptionNote && (
            <p className="alert alert-info" role="status">
              {descriptionNote}
            </p>
          )}
          <Field
            label="Job description"
            error={errors.job_description}
            hint="Postings disappear: keeping the text is useful later."
          >
            {(p) => (
              <textarea
                {...p}
                className="input"
                rows={5}
                value={form.job_description}
                onChange={(e) => {
                  set('job_description')(e)
                  setDescriptionNote(null)
                }}
              />
            )}
          </Field>
        </div>
      </form>
    </Dialog>
  )
}
