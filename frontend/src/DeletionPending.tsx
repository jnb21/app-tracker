import { useState } from 'react'
import { messageOf } from './api/client'
import { profile } from './api/endpoints'
import { AuthLayout } from './auth/AuthLayout'
import { useMe, useSession } from './lib/session'

/** During the 7-day grace period, the only choices are restore or sign out. */
export function DeletionPending() {
  const me = useMe()
  const { setMe, signOut } = useSession()
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const due = me.deletion_due_at ? new Date(me.deletion_due_at) : null

  async function restore() {
    setBusy(true)
    try {
      setMe(await profile.restore())
    } catch (failure) {
      setError(messageOf(failure))
      setBusy(false)
    }
  }

  return (
    <AuthLayout title="Your account is being deleted">
      <p>
        {me.email} and everything in it will be deleted for good
        {due && (
          <>
            {' '}
            on{' '}
            <strong>
              {due.toLocaleDateString(undefined, {
                weekday: 'long',
                month: 'long',
                day: 'numeric',
              })}
            </strong>
          </>
        )}
        .
      </p>
      {error && (
        <p className="alert alert-error" role="alert">
          {error}
        </p>
      )}
      <button type="button" className="btn btn-primary" onClick={restore} disabled={busy}>
        {busy ? 'Restoring…' : 'Restore my account'}
      </button>
      <button type="button" className="btn btn-ghost" onClick={signOut}>
        Sign out
      </button>
    </AuthLayout>
  )
}
