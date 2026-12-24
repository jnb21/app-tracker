import { useState } from 'react'
import { messageOf } from '../api/client'
import { applications, type ApplicationRow, type Stage } from '../api/endpoints'
import { ConfirmDelete } from '../components/ConfirmDelete'
import { StageTag } from '../components/StageTag'
import { Empty, Initial } from '../components/States'
import { useToast } from '../components/Toast'
import { formatDay } from '../lib/dates'
import { STAGES } from '../lib/stages'
import { useWorkspace } from './workspace'
import './ApplicationList.css'

type Props = {
  rows: ApplicationRow[]
  openId: number | null
  filtered: boolean
  onOpen: (id: number) => void
  onAdd: () => void
  hasMore: boolean
  loadingMore: boolean
  onLoadMore: () => void
}

export function ApplicationList({
  rows,
  openId,
  filtered,
  onOpen,
  onAdd,
  hasMore,
  loadingMore,
  onLoadMore,
}: Props) {
  const [picked, setSelected] = useState<Set<number>>(new Set())
  // Only rows still on screen count: another filter can hide some that were picked.
  const selected = new Set(rows.filter((r) => picked.has(r.id)).map((r) => r.id))

  if (rows.length === 0) {
    return filtered ? (
      <Empty title="Nothing matches">Try another stage or search.</Empty>
    ) : (
      <Empty title="No applications yet">
        <button type="button" className="btn btn-primary" onClick={onAdd}>
          Add your first application
        </button>
      </Empty>
    )
  }

  const allSelected = selected.size === rows.length
  function toggle(id: number) {
    setSelected((current) => {
      const next = new Set(current)
      if (next.has(id)) next.delete(id)
      else next.add(id)
      return next
    })
  }

  return (
    <div className="app-list">
      {selected.size > 0 && <BulkBar ids={[...selected]} onDone={() => setSelected(new Set())} />}
      <table className="app-table">
        <thead>
          <tr>
            <th className="col-check">
              <input
                type="checkbox"
                aria-label="Select all"
                checked={allSelected}
                ref={(box) => {
                  if (box) box.indeterminate = selected.size > 0 && !allSelected
                }}
                onChange={() =>
                  setSelected(allSelected ? new Set() : new Set(rows.map((r) => r.id)))
                }
              />
            </th>
            <th>Company and role</th>
            <th className="col-location">Location</th>
            <th>Stage</th>
            <th className="col-date">Applied</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr
              key={row.id}
              className={row.id === openId ? 'open' : undefined}
              onClick={() => onOpen(row.id)}
            >
              <td className="col-check" onClick={(e) => e.stopPropagation()}>
                <input
                  type="checkbox"
                  aria-label={`Select ${row.company}`}
                  checked={selected.has(row.id)}
                  onChange={() => toggle(row.id)}
                />
              </td>
              <td>
                <button
                  type="button"
                  className="row-open"
                  onClick={(e) => {
                    e.stopPropagation()
                    onOpen(row.id)
                  }}
                  aria-current={row.id === openId || undefined}
                >
                  <Initial name={row.company} />
                  <span className="row-names">
                    <span className="row-company">{row.company}</span>
                    <span className="row-role muted">{row.role}</span>
                  </span>
                </button>
              </td>
              <td className="col-location muted">{row.location || '—'}</td>
              <td>
                <StageTag stage={row.stage} />
              </td>
              <td className="col-date muted">{formatDay(row.applied_on)}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {hasMore && (
        <button
          type="button"
          className="btn btn-secondary load-more"
          onClick={onLoadMore}
          disabled={loadingMore}
        >
          {loadingMore ? 'Loading…' : 'Show more'}
        </button>
      )}
    </div>
  )
}

/** Move several at once, with an Undo, or delete them after a confirmation. */
function BulkBar({ ids, onDone }: { ids: number[]; onDone: () => void }) {
  const toast = useToast()
  const { changed } = useWorkspace()
  const [busy, setBusy] = useState(false)
  const [confirming, setConfirming] = useState(false)
  const count = `${ids.length} application${ids.length === 1 ? '' : 's'}`

  async function run(action: 'move' | 'delete', stage?: Stage) {
    setBusy(true)
    try {
      const { changed: n } = await applications.bulk({ ids, action, stage })
      changed()
      onDone()
      if (action === 'delete') toast(`Deleted ${count}`)
      else
        toast(`Moved ${n} to ${STAGES.find((s) => s.id === stage)?.label}`, {
          label: 'Undo',
          run: () =>
            void Promise.all(ids.map((id) => applications.undoMove(id).catch(() => null))).then(
              changed,
            ),
        })
    } catch (error) {
      toast(messageOf(error))
    } finally {
      setConfirming(false)
      setBusy(false)
    }
  }

  return (
    <div className="bulk-bar" role="region" aria-label="Selected applications">
      <span>{count} selected</span>
      <select
        className="input"
        aria-label="Move the selected applications to"
        value=""
        disabled={busy}
        onChange={(e) => void run('move', e.target.value as Stage)}
      >
        <option value="" disabled>
          Move to…
        </option>
        {STAGES.map((s) => (
          <option key={s.id} value={s.id}>
            {s.label}
          </option>
        ))}
      </select>
      <button
        type="button"
        className="btn btn-danger"
        disabled={busy}
        onClick={() => setConfirming(true)}
      >
        Delete
      </button>
      <button type="button" className="btn btn-ghost" onClick={onDone}>
        Clear
      </button>
      <ConfirmDelete
        open={confirming}
        title={`Delete ${count}?`}
        onConfirm={() => run('delete')}
        onClose={() => setConfirming(false)}
      >
        <p>Their notes, events and history will be deleted too. This can’t be undone.</p>
      </ConfirmDelete>
    </div>
  )
}
