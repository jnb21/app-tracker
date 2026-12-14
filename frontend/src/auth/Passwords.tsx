import { useState, type FormEvent } from 'react'
import { Link, useSearchParams } from 'react-router'
import { ApiError, messageOf } from '../api/client'
import { auth } from '../api/endpoints'
import { Field } from '../components/Field'
import { AuthLayout } from './AuthLayout'

export function ForgotPassword() {
  const [email, setEmail] = useState('')
  const [sent, setSent] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  async function submit(event: FormEvent) {
    event.preventDefault()
    setBusy(true)
    setError(null)
    try {
      setSent((await auth.requestReset(email)).message)
    } catch (failure) {
      setError(messageOf(failure))
    } finally {
      setBusy(false)
    }
  }

  return (
    <AuthLayout title="Reset your password" footer={<Link to="/sign-in">Back to sign in</Link>}>
      {sent ? (
        <p className="alert alert-info" role="status">
          {sent}
        </p>
      ) : (
        <form onSubmit={submit} noValidate>
          <p className="lead">We'll email you a link to choose a new password.</p>
          {error && (
            <p className="alert alert-error" role="alert">
              {error}
            </p>
          )}
          <Field label="Email">
            {(props) => (
              <input
                {...props}
                className="input"
                type="email"
                autoComplete="email"
                required
                value={email}
                onChange={(e) => setEmail(e.target.value)}
              />
            )}
          </Field>
          <button className="btn btn-primary btn-block" disabled={busy}>
            {busy ? 'Sending…' : 'Send the link'}
          </button>
        </form>
      )}
    </AuthLayout>
  )
}

export function ResetPassword() {
  const [params] = useSearchParams()
  const token = params.get('token') ?? ''
  const [password, setPassword] = useState('')
  const [error, setError] = useState<ApiError | null>(null)
  const [done, setDone] = useState(false)
  const [busy, setBusy] = useState(false)

  async function submit(event: FormEvent) {
    event.preventDefault()
    setBusy(true)
    setError(null)
    try {
      await auth.reset(token, password)
      setDone(true)
    } catch (failure) {
      setError(
        failure instanceof ApiError ? failure : new ApiError(0, 'unknown', messageOf(failure)),
      )
    } finally {
      setBusy(false)
    }
  }

  const passwordProblem = error?.code.startsWith('password_') ? error.message : null
  return (
    <AuthLayout title="Choose a new password">
      {done ? (
        <>
          <p className="alert alert-info" role="status">
            Your password was changed, and every device was signed out.
          </p>
          <Link className="btn btn-primary" to="/sign-in">
            Sign in
          </Link>
        </>
      ) : (
        <form onSubmit={submit} noValidate>
          {error && !passwordProblem && (
            <div className="alert alert-error" role="alert">
              {error.message} <Link to="/forgot-password">Request a new link</Link>
            </div>
          )}
          <Field label="New password" error={passwordProblem} hint="At least 12 characters.">
            {(props) => (
              <input
                {...props}
                className="input"
                type="password"
                autoComplete="new-password"
                required
                value={password}
                onChange={(e) => setPassword(e.target.value)}
              />
            )}
          </Field>
          <button className="btn btn-primary btn-block" disabled={busy || !token}>
            {busy ? 'Saving…' : 'Save the new password'}
          </button>
        </form>
      )}
    </AuthLayout>
  )
}
