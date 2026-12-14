import { useState, type FormEvent } from 'react'
import { ApiError, messageOf } from '../api/client'
import { events, type CalendarEvent, type NewEvent } from '../api/endpoints'
import { Field } from '../components/Field'
import { useToast } from '../components/Toast'
import { formatMoment, formatWeekday, localInputToIso } from '../lib/dates'
import { EVENT_KINDS, REMINDER_STATUS, eventKindLabel } from '../lib/stages'
import { useAsync } from './useAsync'
import { useWorkspace } from './workspace'

/** Interviews, assessments and deadlines, each with its reminders and their status. */
export function EventsSection({ applicationId }: { applicationId: number }) {
  const toast = useToast()
  const { revision, changed } = useWorkspace()
  const list = useAsync(() => events.list(applicationId), [applicationId, revision])
  const [adding, setAdding] = useState(false)

  async function setStatus(e: CalendarEvent, status: 'done' | 'cancelled' | 'scheduled') {
    try {
      await events.update(e.id, { status })
      changed()
    } catch (error) {
      toast(messageOf(error))
    }
  }

  async function remove(e: CalendarEvent) {
    try {
      await events.remove(e.id)
      changed()
      toast(`Deleted ${e.title || eventKindLabel(e.kind)}`)
    } catch (error) {
      toast(messageOf(error))
    }
  }

  return (
    <section className="section" aria-labelledby="events-title">
      <div className="section-head">
        <h3 id="events-title" className="section-title">
          Events
        </h3>
        {!adding && (
          <button type="button" className="btn btn-ghost" onClick={() => setAdding(true)}>
            Add event
          </button>
        )}
      </div>
      {adding && <EventForm applicationId={applicationId} onDone={() => setAdding(false)} />}
      <div className="stack">
        {list.data?.length === 0 && !adding && (
          <p className="muted" style={{ fontSize: 'var(--text-sm)' }}>
            No interviews or deadlines yet.
          </p>
        )}
        {list.data?.map((e) => (
          <article key={e.id} className="item">
            <p>
              <strong>{e.title || eventKindLabel(e.kind)}</strong>
              {e.status !== 'scheduled' && <span className="muted"> · {e.status}</span>}
            </p>
            <p className="item-meta">
              {e.starts_at
                ? formatMoment(e.starts_at)
                : `${formatWeekday(e.due_on ?? '')} (all day)`}
            </p>
            {e.link && (
              <a
                href={e.link}
                target="_blank"
                rel="noreferrer noopener"
                style={{ fontSize: 'var(--text-xs)' }}
              >
                Open the link
              </a>
            )}
            <p className="item-meta">
              {e.reminders.length === 0
                ? 'No reminders: too soon, or already past.'
                : e.reminders
                    .map(
                      (r) =>
                        `${r.kind === 'before_48h' ? '2 days before' : 'Morning of'}: ${REMINDER_STATUS[r.status] ?? r.status}`,
                    )
                    .join(' · ')}
            </p>
            <div className="item-actions">
              {e.status === 'scheduled' ? (
                <>
                  <button
                    type="button"
                    className="btn btn-ghost"
                    onClick={() => void setStatus(e, 'done')}
                  >
                    Mark done
                  </button>
                  <button
                    type="button"
                    className="btn btn-ghost"
                    onClick={() => void setStatus(e, 'cancelled')}
                  >
                    Cancel
                  </button>
                </>
              ) : (
                <button
                  type="button"
                  className="btn btn-ghost"
                  onClick={() => void setStatus(e, 'scheduled')}
                >
                  Reschedule
                </button>
              )}
              <button type="button" className="btn btn-ghost" onClick={() => void remove(e)}>
                Delete
              </button>
            </div>
          </article>
        ))}
      </div>
    </section>
  )
}

function EventForm({ applicationId, onDone }: { applicationId: number; onDone: () => void }) {
  const { changed } = useWorkspace()
  const [kind, setKind] = useState<NewEvent['kind']>('interview')
  const [title, setTitle] = useState('')
  const [allDay, setAllDay] = useState(false)
  const [when, setWhen] = useState('')
  const [link, setLink] = useState('')
  const [error, setError] = useState<string | null>(null)

  async function submit(event: FormEvent) {
    event.preventDefault()
    if (!when) return setError('Choose when it happens.')
    try {
      await events.add(applicationId, {
        kind,
        title: title || null,
        link: link || null,
        ...(allDay ? { due_on: when } : { starts_at: localInputToIso(when) }),
      })
      changed()
      onDone()
    } catch (failure) {
      setError(
        failure instanceof ApiError && failure.fields.length
          ? failure.fields.map((f) => f.problem).join(' ')
          : messageOf(failure),
      )
    }
  }

  return (
    <form className="item stack" onSubmit={submit} noValidate>
      {error && (
        <p className="alert alert-error" role="alert">
          {error}
        </p>
      )}
      <Field label="Kind">
        {(p) => (
          <select
            {...p}
            className="input"
            value={kind}
            onChange={(e) => setKind(e.target.value as NewEvent['kind'])}
          >
            {EVENT_KINDS.map((k) => (
              <option key={k.id} value={k.id}>
                {k.label}
              </option>
            ))}
          </select>
        )}
      </Field>
      <Field label="Title (optional)">
        {(p) => (
          <input
            {...p}
            className="input"
            maxLength={120}
            placeholder="Final round"
            value={title}
            onChange={(e) => setTitle(e.target.value)}
          />
        )}
      </Field>
      <label className="checkbox">
        <input
          type="checkbox"
          checked={allDay}
          onChange={(e) => {
            setAllDay(e.target.checked)
            setWhen('')
          }}
        />{' '}
        All day (a deadline)
      </label>
      <Field
        label={allDay ? 'Day' : 'Date and time'}
        hint="Reminders: 2 days before and at 8:00 on the day."
      >
        {(p) => (
          <input
            {...p}
            className="input"
            type={allDay ? 'date' : 'datetime-local'}
            value={when}
            onChange={(e) => setWhen(e.target.value)}
          />
        )}
      </Field>
      <Field
        label="Link (optional)"
        hint="The meeting or assessment link, included in the reminder."
      >
        {(p) => (
          <input
            {...p}
            className="input"
            type="url"
            placeholder="https://"
            value={link}
            onChange={(e) => setLink(e.target.value)}
          />
        )}
      </Field>
      <div className="item-actions">
        <button className="btn btn-primary">Add event</button>
        <button type="button" className="btn btn-secondary" onClick={onDone}>
          Cancel
        </button>
      </div>
    </form>
  )
}
