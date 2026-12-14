import { Archive, ArchiveRestore, Pencil, Trash2 } from 'lucide-react'
import { useState, type FormEvent } from 'react'
import { useNavigate } from 'react-router'
import { messageOf } from '../api/client'
import { searches, type Search } from '../api/endpoints'
import { Dialog } from '../components/Dialog'
import { Field } from '../components/Field'
import { useToast } from '../components/Toast'
import { useWorkspace } from './workspace'

export function SearchHeader({ search, total }: { search: Search; total?: number }) {
  const navigate = useNavigate()
  const toast = useToast()
  const { reloadSearches } = useWorkspace()
  const [renaming, setRenaming] = useState(false)
  const [name, setName] = useState(search.name)
  const [error, setError] = useState<string | null>(null)

  async function rename(event: FormEvent) {
    event.preventDefault()
    try {
      await searches.update(search.id, { name })
      await reloadSearches()
      setRenaming(false)
    } catch (failure) {
      setError(messageOf(failure))
    }
  }

  async function setArchived(archived: boolean) {
    await searches.update(search.id, { archived })
    await reloadSearches()
    toast(archived ? `Archived ${search.name}` : `Restored ${search.name}`, {
      label: 'Undo',
      run: () => void searches.update(search.id, { archived: !archived }).then(reloadSearches),
    })
  }

  async function remove() {
    try {
      await searches.remove(search.id)
      await reloadSearches()
      navigate('/')
      toast(`Deleted ${search.name}`)
    } catch (failure) {
      toast(messageOf(failure))
    }
  }

  return (
    <header className="search-header">
      <div>
        <h1>{search.name}</h1>
        <p className="muted">
          {total === undefined ? ' ' : `${total} application${total === 1 ? '' : 's'}`}
          {search.archived && ' · archived'}
        </p>
      </div>
      <div className="search-actions">
        <button
          type="button"
          className="btn btn-ghost btn-icon"
          aria-label="Rename"
          title="Rename"
          onClick={() => {
            setName(search.name)
            setError(null)
            setRenaming(true)
          }}
        >
          <Pencil size={16} aria-hidden />
        </button>
        <button
          type="button"
          className="btn btn-ghost btn-icon"
          aria-label={search.archived ? 'Restore' : 'Archive'}
          title={search.archived ? 'Restore' : 'Archive'}
          onClick={() => void setArchived(!search.archived)}
        >
          {search.archived ? (
            <ArchiveRestore size={16} aria-hidden />
          ) : (
            <Archive size={16} aria-hidden />
          )}
        </button>
        {total === 0 && (
          <button
            type="button"
            className="btn btn-ghost btn-icon"
            aria-label="Delete this empty search"
            title="Delete this empty search"
            onClick={() => void remove()}
          >
            <Trash2 size={16} aria-hidden />
          </button>
        )}
      </div>
      <Dialog
        open={renaming}
        title="Rename search"
        onClose={() => setRenaming(false)}
        footer={
          <>
            <button type="button" className="btn btn-secondary" onClick={() => setRenaming(false)}>
              Cancel
            </button>
            <button type="submit" form="rename-search" className="btn btn-primary">
              Save
            </button>
          </>
        }
      >
        <form id="rename-search" onSubmit={rename}>
          <Field label="Name" error={error}>
            {(props) => (
              <input
                {...props}
                className="input"
                maxLength={80}
                value={name}
                onChange={(e) => setName(e.target.value)}
              />
            )}
          </Field>
        </form>
      </Dialog>
    </header>
  )
}
