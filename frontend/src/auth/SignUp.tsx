import { useState, type FormEvent } from 'react'
import { Link, useNavigate } from 'react-router'
import { ApiError, messageOf } from '../api/client'
import { auth } from '../api/endpoints'
import { Field, fieldErrors } from '../components/Field'
import { browserTimeZone } from '../lib/dates'
import { AuthLayout } from './AuthLayout'

export function SignUp() {
  const navigate = useNavigate()
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [errors, setErrors] = useState<Record<string, string>>({})
  const [busy, setBusy] = useState(false)

  async function submit(event: FormEvent) {
    event.preventDefault()
    setBusy(true)
    setErrors({})
    try {
      await auth.register({ email, password, time_zone: browserTimeZone() })
      navigate(`/check-inbox?email=${encodeURIComponent(email.trim())}`)
    } catch (error) {
      if (error instanceof ApiError && error.code.startsWith('password_')) {
        setErrors({ password: error.message })
      } else if (error instanceof ApiError && error.code === 'invalid_email') {
        setErrors({ email: error.message })
      } else if (error instanceof ApiError && error.fields.length) {
        setErrors(fieldErrors(error.fields))
      } else {
        setErrors({ form: messageOf(error) })
      }
    } finally {
      setBusy(false)
    }
  }

  return (
    <AuthLayout
      title="Create your account"
      footer={
        <>
          Already have one? <Link to="/sign-in">Sign in</Link>
        </>
      }
    >
      <p className="lead">Track every internship application, from saved to signed.</p>
      <form onSubmit={submit} noValidate>
        {errors.form && (
          <p className="alert alert-error" role="alert">
            {errors.form}
          </p>
        )}
        <Field label="Email" error={errors.email}>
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
        <Field
          label="Password"
          error={errors.password}
          hint="At least 12 characters. A short sentence works well."
        >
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
        <button className="btn btn-primary btn-block" disabled={busy}>
          {busy ? 'Creating…' : 'Create account'}
        </button>
      </form>
    </AuthLayout>
  )
}
