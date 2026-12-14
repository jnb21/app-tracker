import { useState, type FormEvent } from 'react'
import { useNavigate } from 'react-router'
import { messageOf } from '../api/client'
import { searches } from '../api/endpoints'
import { Dialog } from '../components/Dialog'
import { Field } from '../components/Field'
import { SEASONS, nextTerm, type Season } from '../lib/terms'
import { useWorkspace } from './workspace'

export function NewSearchDialog({ open, onClose }: { open: boolean; onClose: () => void }) {
  const navigate = useNavigate()
  const { reloadSearches } = useWorkspace()
  const suggested = nextTerm()
  const [season, setSeason] = useState<Season>(suggested.season)
  const [year, setYear] = useState(suggested.year)
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  async function submit(event: FormEvent) {
    event.preventDefault()
    setBusy(true)
    setError(null)
    try {
      const search = await searches.create({ term_season: season, term_year: year })
      await reloadSearches()
      onClose()
      navigate(`/searches/${search.id}`)
    } catch (failure) {
      setError(messageOf(failure))
    } finally {
      setBusy(false)
    }
  }

  return (
    <Dialog
      open={open}
      title="New search"
      onClose={onClose}
      footer={
        <>
          <button type="button" className="btn btn-secondary" onClick={onClose}>
            Cancel
          </button>
          <button type="submit" form="new-search" className="btn btn-primary" disabled={busy}>
            Create
          </button>
        </>
      }
    >
      <form id="new-search" onSubmit={submit} className="form-grid-2">
        {error && (
          <p className="alert alert-error span-2" role="alert">
            {error}
          </p>
        )}
        <Field label="Term">
          {(props) => (
            <select
              {...props}
              className="input"
              value={season}
              onChange={(e) => setSeason(e.target.value as Season)}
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
      </form>
    </Dialog>
  )
}
