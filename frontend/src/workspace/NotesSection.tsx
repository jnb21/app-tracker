import { useState, type FormEvent } from 'react'
import { messageOf } from '../api/client'
import { notes } from '../api/endpoints'
import { useToast } from '../components/Toast'
import { formatMoment } from '../lib/dates'
import { useAsync } from './useAsync'
import { useWorkspace } from './workspace'

export function NotesSection({ applicationId }: { applicationId: number }) {
  const toast = useToast()
  const { revision, changed } = useWorkspace()
  const list = useAsync(() => notes.list(applicationId), [applicationId, revision])
  const [draft, setDraft] = useState('')
  const [editing, setEditing] = useState<{ id: number; body: string } | null>(null)
  const [confirming, setConfirming] = useState<number | null>(null)
  const [error, setError] = useState<string | null>(null)

  async function add(event: FormEvent) {
    event.preventDefault()
    if (!draft.trim()) return
    try {
      await notes.add(applicationId, draft)
      setDraft('')
      setError(null)
      changed()
    } catch (failure) {
      setError(messageOf(failure))
    }
  }

  async function save() {
    if (!editing) return
    try {
      await notes.edit(editing.id, editing.body)
      setEditing(null)
      changed()
    } catch (failure) {
      toast(messageOf(failure))
    }
  }

  async function remove(id: number) {
    try {
      await notes.remove(id)
      setConfirming(null)
      changed()
    } catch (failure) {
      toast(messageOf(failure))
    }
  }

  return (
    <section className="section" aria-labelledby="notes-title">
      <h3 id="notes-title" className="section-title">
        Notes
      </h3>
      <form className="stack" onSubmit={add}>
        <label className="visually-hidden" htmlFor="new-note">
          New note
        </label>
        <textarea
          id="new-note"
          className="input"
          rows={3}
          maxLength={10000}
          placeholder="Recruiter name, interview questions, follow-up plans…"
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
          aria-describedby={error ? 'note-error' : undefined}
        />
        {error && (
          <p id="note-error" className="alert alert-error" role="alert">
            {error}
          </p>
        )}
        {draft.trim() && (
          <button className="btn btn-secondary" style={{ justifySelf: 'start' }}>
            Add note
          </button>
        )}
      </form>
      <div className="stack">
        {list.data?.map((n) => (
          <article key={n.id} className="item">
            {editing?.id === n.id ? (
              <>
                <textarea
                  className="input"
                  rows={4}
                  value={editing.body}
                  aria-label="Edit the note"
                  onChange={(e) => setEditing({ id: n.id, body: e.target.value })}
                />
                <div className="item-actions">
                  <button type="button" className="btn btn-primary" onClick={() => void save()}>
                    Save
                  </button>
                  <button
                    type="button"
                    className="btn btn-secondary"
                    onClick={() => setEditing(null)}
                  >
                    Cancel
                  </button>
                </div>
              </>
            ) : (
              <>
                <p className="note-body">{n.body}</p>
                <p className="item-meta">
                  {formatMoment(n.created_at)}
                  {n.edited && ' · edited'}
                </p>
                <div className="item-actions">
                  {confirming === n.id ? (
                    <>
                      <span className="item-meta">Delete this note for good?</span>
                      <button
                        type="button"
                        className="btn btn-danger"
                        onClick={() => void remove(n.id)}
                      >
                        Delete note
                      </button>
                      <button
                        type="button"
                        className="btn btn-ghost"
                        onClick={() => setConfirming(null)}
                      >
                        Keep it
                      </button>
                    </>
                  ) : (
                    <>
                      <button
                        type="button"
                        className="btn btn-ghost"
                        onClick={() => setEditing({ id: n.id, body: n.body })}
                      >
                        Edit
                      </button>
                      <button
                        type="button"
                        className="btn btn-ghost"
                        onClick={() => setConfirming(n.id)}
                      >
                        Delete
                      </button>
                    </>
                  )}
                </div>
              </>
            )}
          </article>
        ))}
      </div>
    </section>
  )
}
