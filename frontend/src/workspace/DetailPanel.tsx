import { ExternalLink, Trash2, X } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { messageOf } from '../api/client'
import { applications, type Stage } from '../api/endpoints'
import { ConfirmDelete } from '../components/ConfirmDelete'
import { StageTag } from '../components/StageTag'
import { ErrorState, Loading } from '../components/States'
import { useToast } from '../components/Toast'
import { STAGES, stageLabel } from '../lib/stages'
import { DetailsSection } from './DetailsSection'
import { EventsSection } from './EventsSection'
import { HistorySection } from './HistorySection'
import { NotesSection } from './NotesSection'
import { useAsync } from './useAsync'
import { useWorkspace } from './workspace'
import './DetailPanel.css'

/** One application, beside the list (or over it on smaller screens). */
export function DetailPanel({
  applicationId,
  onClose,
}: {
  applicationId: number
  onClose: () => void
}) {
  const toast = useToast()
  const { revision, changed } = useWorkspace()
  const app = useAsync(() => applications.get(applicationId), [applicationId, revision])
  const [confirming, setConfirming] = useState(false)
  const heading = useRef<HTMLHeadingElement>(null)

  // Opening moves focus to the panel; Escape closes it.
  useEffect(() => heading.current?.focus(), [applicationId, app.data?.id])
  useEffect(() => {
    function onKey(event: KeyboardEvent) {
      if (event.key === 'Escape' && !document.querySelector('dialog[open]')) onClose()
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [onClose])

  async function move(stage: Stage) {
    try {
      await applications.move(applicationId, stage)
      changed()
      toast(`Moved to ${stageLabel(stage)}`, {
        label: 'Undo',
        run: () =>
          void applications
            .undoMove(applicationId)
            .then(changed)
            .catch((e) => toast(messageOf(e))),
      })
    } catch (error) {
      toast(messageOf(error))
    }
  }

  async function remove() {
    const name = app.data?.company ?? 'Application'
    try {
      await applications.remove(applicationId)
      changed()
      onClose()
      toast(`Deleted ${name}`)
    } catch (error) {
      setConfirming(false)
      toast(messageOf(error))
    }
  }

  return (
    <aside className="detail" aria-labelledby="detail-title">
      <div className="detail-bar">
        <button
          type="button"
          className="btn btn-ghost btn-icon"
          onClick={onClose}
          aria-label="Close the details"
        >
          <X size={18} aria-hidden />
        </button>
        {app.data && (
          <button
            type="button"
            className="btn btn-ghost btn-icon"
            onClick={() => setConfirming(true)}
            aria-label="Delete this application"
            title="Delete"
          >
            <Trash2 size={16} aria-hidden />
          </button>
        )}
      </div>
      <ConfirmDelete
        open={confirming}
        title={`Delete ${app.data?.company ?? 'this application'}?`}
        onConfirm={remove}
        onClose={() => setConfirming(false)}
      >
        <p>The application, its notes, events and history will be deleted. This can’t be undone.</p>
      </ConfirmDelete>
      {app.error && <ErrorState message={app.error} retry={app.reload} />}
      {!app.data && !app.error && <Loading />}
      {app.data && (
        <div className="detail-body">
          <header>
            <h2 id="detail-title" ref={heading} tabIndex={-1}>
              {app.data.company}
            </h2>
            <p className="muted">{app.data.role}</p>
            {app.data.posting_url && (
              <a
                className="detail-link"
                href={app.data.posting_url}
                target="_blank"
                rel="noreferrer noopener"
              >
                Open the posting <ExternalLink size={14} aria-hidden />
              </a>
            )}
          </header>

          <div className="detail-stage">
            <StageTag stage={app.data.stage} />
            <select
              className="input"
              aria-label="Move to stage"
              value=""
              onChange={(e) => void move(e.target.value as Stage)}
            >
              <option value="" disabled>
                Move to…
              </option>
              {STAGES.filter((s) => s.id !== app.data?.stage).map((s) => (
                <option key={s.id} value={s.id}>
                  {s.label}
                </option>
              ))}
            </select>
          </div>

          <DetailsSection application={app.data} />
          <EventsSection applicationId={applicationId} />
          <NotesSection applicationId={applicationId} />
          <HistorySection applicationId={applicationId} />
        </div>
      )}
    </aside>
  )
}
