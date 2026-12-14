import { useState } from 'react'
import { Link, useSearchParams } from 'react-router'
import { messageOf } from '../api/client'
import { auth } from '../api/endpoints'
import { AuthLayout } from './AuthLayout'

export function CheckInbox() {
  const [params] = useSearchParams()
  const email = params.get('email') ?? ''
  const [note, setNote] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  async function resend() {
    setBusy(true)
    try {
      setNote((await auth.resend(email)).message)
    } catch (error) {
      setNote(messageOf(error))
    } finally {
      setBusy(false)
    }
  }

  return (
    <AuthLayout title="Check your inbox" footer={<Link to="/sign-in">Back to sign in</Link>}>
      <p>
        We sent a confirmation link
        {email && (
          <>
            {' '}
            to <strong>{email}</strong>
          </>
        )}
        . Open it to finish creating your account. It works for 48 hours.
      </p>
      {note && (
        <p className="alert alert-info" role="status">
          {note}
        </p>
      )}
      {email && (
        <button type="button" className="btn btn-secondary" onClick={resend} disabled={busy}>
          {busy ? 'Sending…' : 'Send the link again'}
        </button>
      )}
    </AuthLayout>
  )
}
