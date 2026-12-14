import { useState, type FormEvent } from 'react'
import { Link, useNavigate } from 'react-router'
import { ApiError, messageOf } from '../api/client'
import { auth } from '../api/endpoints'
import { Field } from '../components/Field'
import { DEMO } from '../lib/demo'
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

  function submit(event: FormEvent) {
    event.preventDefault()
    void signIn(email, password, keep)
  }

  async function signIn(address: string, secret: string, remember: boolean) {
    setBusy(true)
    setError(null)
    try {
      setMe(await auth.login({ email: address, password: secret, keep_signed_in: remember }))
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
      <div className="auth-demo">
        <button
          type="button"
          className="btn btn-secondary btn-block"
          disabled={busy}
          onClick={() => void signIn(DEMO.email, DEMO.password, false)}
        >
          Try the demo account
        </button>
        <p className="muted">
          No sign-up needed: a shared account with sample applications. The server sleeps when
          nobody uses it, so the first sign-in can take up to a minute.
        </p>
      </div>
    </AuthLayout>
  )
}
