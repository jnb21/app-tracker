import { useEffect, useState } from 'react'
import { applications, type Application, type KeyPoints } from '../api/endpoints'

const POLL_MS = 700

const LISTS = [
  ['requirements', 'Requirements'],
  ['nice_to_have', 'Nice to have'],
  ['responsibilities', 'What you would do'],
] as const

/** The key points of the job description. The full text stays hidden until asked for. */
export function JobDescription({ application }: { application: Application }) {
  const { id, job_description: description } = application
  const [points, setPoints] = useState<KeyPoints | null>(null)
  const [showAll, setShowAll] = useState(false)

  // The first opening starts finding them; the API gives up on one that takes too long, so this
  // always ends. Without an answer, the full text is still there.
  useEffect(() => {
    let current = true
    let timer: number | undefined
    async function load() {
      try {
        const found = await applications.keyPoints(id)
        if (!current) return
        setPoints(found)
        if (found.status === 'pending') timer = window.setTimeout(() => void load(), POLL_MS)
      } catch {
        if (current) setPoints(NONE)
      }
    }
    if (description) void load()
    return () => {
      current = false
      window.clearTimeout(timer)
    }
  }, [id, description])

  if (!description) return null
  const lists = LISTS.filter(([key]) => points?.[key].length)
  const looking = !points || points.status === 'pending'

  return (
    <div className="stack">
      <div role="status" className="muted key-points-status">
        {looking && 'Finding the key points…'}
        {!looking && !lists.length && 'No key points for this description.'}
      </div>
      {lists.map(([key, title]) => (
        <div key={key} className="key-points">
          <h4>{title}</h4>
          <ul>
            {points?.[key].map((point) => (
              <li key={point}>{point}</li>
            ))}
          </ul>
        </div>
      ))}
      <button
        type="button"
        className="btn btn-secondary description-toggle"
        aria-expanded={showAll}
        aria-controls="full-description"
        onClick={() => setShowAll(!showAll)}
      >
        {showAll ? 'Hide full description' : 'Show full description'}
      </button>
      <div id="full-description" className="description" hidden={!showAll}>
        {description}
      </div>
    </div>
  )
}

const NONE: KeyPoints = {
  status: 'unavailable',
  requirements: [],
  nice_to_have: [],
  responsibilities: [],
}
