import { useState } from 'react'
import { messageOf } from '../api/client'
import { applications } from '../api/endpoints'
import { StageTag } from '../components/StageTag'
import { useToast } from '../components/Toast'
import { formatDay, todayIso } from '../lib/dates'
import { useAsync } from './useAsync'
import { useWorkspace } from './workspace'

/** The dated stage history, oldest first. A date can be corrected when a move was logged late. */
export function HistorySection({ applicationId }: { applicationId: number }) {
  const toast = useToast()
  const { revision, changed } = useWorkspace()
  const history = useAsync(() => applications.history(applicationId), [applicationId, revision])
  const [editing, setEditing] = useState<number | null>(null)

  async function correct(changeId: number, day: string) {
    setEditing(null)
    try {
      await applications.correctDate(changeId, day)
      changed()
    } catch (error) {
      toast(messageOf(error))
    }
  }

  return (
    <section className="section" aria-labelledby="history-title">
      <h3 id="history-title" className="section-title">
        History
      </h3>
      <ol className="timeline">
        {history.data?.map((c) => (
          <li key={c.id}>
            {editing === c.id ? (
              <input
                className="input"
                type="date"
                defaultValue={c.happened_on}
                max={todayIso()}
                autoFocus
                aria-label="When it happened"
                style={{ width: 'auto' }}
                onBlur={(e) =>
                  e.target.value && e.target.value !== c.happened_on
                    ? void correct(c.id, e.target.value)
                    : setEditing(null)
                }
                onKeyDown={(e) => {
                  if (e.key === 'Escape') setEditing(null)
                }}
              />
            ) : (
              <button
                type="button"
                className="date-button"
                onClick={() => setEditing(c.id)}
                title="Correct the date"
              >
                {formatDay(c.happened_on, true)}
              </button>
            )}
            {c.from_stage ? (
              <>
                Moved to <StageTag stage={c.to_stage} />
              </>
            ) : (
              <>
                Added as <StageTag stage={c.to_stage} />
              </>
            )}
          </li>
        ))}
      </ol>
    </section>
  )
}
