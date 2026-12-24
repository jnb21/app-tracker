import { useState } from 'react'
import { applications } from '../api/endpoints'
import { Empty, ErrorState, Initial, Loading } from '../components/States'
import { useAsync } from './useAsync'
import './DescriptionSearch.css'

const SHOWN = 5 // after that, they're rarely about the same thing

type Props = { searchId: number; q: string; onOpen: (id: number) => void }

/** Offers to look for the typed text inside the job descriptions, by meaning. Only when asked:
 * the list above already filters by company, role, location and notes on every key.
 * Give it a `key` with the text, so another text starts closed. */
export function DescriptionSearch({ searchId, q, onOpen }: Props) {
  const [asked, setAsked] = useState(false)
  if (!asked) {
    return (
      <button
        type="button"
        className="btn btn-secondary description-search-ask"
        onClick={() => setAsked(true)}
      >
        Search job descriptions for “{q}”
      </button>
    )
  }
  return <Matches searchId={searchId} q={q} onOpen={onOpen} />
}

function Matches({ searchId, q, onOpen }: Props) {
  const { data, error, loading, reload } = useAsync(
    () => applications.searchDescriptions(searchId, q),
    [searchId, q],
  )
  return (
    <section className="description-search" aria-labelledby="description-search-title">
      <h2 id="description-search-title">Closest job descriptions</h2>
      {loading ? (
        <Loading label="Reading your job descriptions…" />
      ) : error ? (
        <ErrorState message={error} retry={reload} />
      ) : !data?.matches.length ? (
        <Empty title="No matches in your job descriptions">
          Only applications with a saved description can be found.
        </Empty>
      ) : (
        <>
          <p className="muted">
            {data.by_meaning
              ? 'The closest ones, best first. Some may be about something else.'
              : 'Searching by meaning isn’t available right now, so these only share words with your search.'}
          </p>
          <ul>
            {data.matches.slice(0, SHOWN).map((match) => (
              <li key={match.application_id}>
                <button type="button" onClick={() => onOpen(match.application_id)}>
                  <Initial name={match.company} />
                  <span>
                    <strong>{match.company}</strong> <span className="muted">{match.role}</span>
                    {match.passages.map((passage) => (
                      <span key={passage} className="description-search-passage">
                        {passage}
                      </span>
                    ))}
                  </span>
                </button>
              </li>
            ))}
          </ul>
        </>
      )}
    </section>
  )
}
