import { useState, type ReactNode } from 'react'
import { Dialog } from './Dialog'

type Props = {
  open: boolean
  title: string
  children: ReactNode
  /** Reports its own errors. The dialog can't be closed or confirmed twice while it runs. */
  onConfirm: () => Promise<void>
  onClose: () => void
}

/** Asks before something is deleted for good. */
export function ConfirmDelete({ open, title, children, onConfirm, onClose }: Props) {
  const [busy, setBusy] = useState(false)

  async function confirm() {
    setBusy(true)
    try {
      await onConfirm()
    } finally {
      setBusy(false)
    }
  }

  return (
    <Dialog
      open={open}
      title={title}
      onClose={onClose}
      footer={
        <>
          <button type="button" className="btn btn-secondary" onClick={onClose} disabled={busy}>
            Cancel
          </button>
          <button
            type="button"
            className="btn btn-danger"
            onClick={() => void confirm()}
            disabled={busy}
          >
            {busy ? 'Deleting…' : 'Delete for good'}
          </button>
        </>
      }
    >
      {children}
    </Dialog>
  )
}
