import { useState, type FormEvent } from 'react'
import { Link, useNavigate } from 'react-router'
import { ApiError, messageOf } from '../api/client'
import { auth } from '../api/endpoints'
import { Field } from '../components/Field'
import { useSession } from '../lib/session'
import { AuthLayout } from './AuthLayout'

export function SignIn() {
  const navigate = useNavigate()
  const { setMe } = useSession()
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [keep, setKeep] = useState(true)
  const [error, setError] = useState<ApiError | null>(null)
  const [busy, setBusy] = useState(false)

  async function submit(event: FormEvent) {
    event.preventDefault()
    setBusy(true)
    setError(null)
    try {
      setMe(await auth.login({ email, password, keep_signed_in: keep }))
      navigate('/')
    } catch (failure) {
      setError(
        failure instanceof ApiError ? failure : new ApiError(0, 'unknown', messageOf(failure)),
      )
    } finally {
      setBusy(false)
    }
  }

  return (
    <AuthLayout
      title="Sign in"
      footer={
        <>
          New here? <Link to="/sign-up">Create an account</Link>
        </>
      }
    >
      <form onSubmit={submit} noValidate>
        {error && (
          <div className="alert alert-error" role="alert">
            {error.message}{' '}
            {error.code === 'email_not_confirmed' && (
              <Link to={`/check-inbox?email=${encodeURIComponent(email.trim())}`}>
                Get a new link
              </Link>
            )}
          </div>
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
        <Field label="Password">
          {(props) => (
            <input
              {...props}
              className="input"
              type="password"
              autoComplete="current-password"
              required
              value={password}
              onChange={(e) => setPassword(e.target.value)}
            />
          )}
        </Field>
        <div className="row-between">
          <label className="checkbox">
            <input type="checkbox" checked={keep} onChange={(e) => setKeep(e.target.checked)} />
            Keep me signed in
          </label>
          <Link to="/forgot-password">Forgot password?</Link>
        </div>
        <button className="btn btn-primary btn-block" disabled={busy}>
          {busy ? 'Signing in…' : 'Sign in'}
        </button>
      </form>
    </AuthLayout>
  )
}
