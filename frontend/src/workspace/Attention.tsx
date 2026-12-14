import { CalendarClock, Hourglass } from 'lucide-react'
import type { Summary, UpcomingEvent } from '../api/endpoints'
import { formatMoment, formatWeekday } from '../lib/dates'
import { eventKindLabel } from '../lib/stages'
import './Attention.css'

type Props = {
  summary: Summary | null
  upcoming: UpcomingEvent[] | null
  onOpen: (id: number) => void
}

/** What needs attention: the next 7 days, and applications with no response in 30 days. Hidden
 * when there's nothing to show. */
export function Attention({ summary, upcoming, onOpen }: Props) {
  const stalled = summary?.no_response ?? []
  const soon = upcoming ?? []
  if (!stalled.length && !soon.length) return null

  return (
    <div className="attention">
      {soon.length > 0 && (
        <section className="attention-block" aria-labelledby="upcoming-title">
          <h2 id="upcoming-title" className="attention-title">
            <CalendarClock size={16} aria-hidden /> Next 7 days
          </h2>
          <ul>
            {soon.slice(0, 5).map((e) => (
              <li key={e.id}>
                <button type="button" onClick={() => onOpen(e.application_id)}>
                  <span className="attention-when">
                    {e.starts_at ? formatMoment(e.starts_at) : formatWeekday(e.due_on ?? '')}
                  </span>
                  <span>
                    {e.title || eventKindLabel(e.kind)} · <strong>{e.company}</strong>
                  </span>
                </button>
              </li>
            ))}
          </ul>
        </section>
      )}
      {stalled.length > 0 && (
        <section className="attention-block" aria-labelledby="stalled-title">
          <h2 id="stalled-title" className="attention-title">
            <Hourglass size={16} aria-hidden /> No response in 30 days
          </h2>
          <ul>
            {stalled.slice(0, 5).map((a) => (
              <li key={a.id}>
                <button type="button" onClick={() => onOpen(a.id)}>
                  <strong>{a.company}</strong> <span className="muted">{a.role}</span>
                </button>
              </li>
            ))}
          </ul>
          {stalled.length > 5 && (
            <p className="muted attention-more">and {stalled.length - 5} more</p>
          )}
        </section>
      )}
    </div>
  )
}
