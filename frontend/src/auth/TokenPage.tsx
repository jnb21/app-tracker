import { useEffect, useRef, useState, type ReactNode } from 'react'
import { useSearchParams } from 'react-router'
import { messageOf } from '../api/client'
import { Loading } from '../components/States'
import { AuthLayout } from './AuthLayout'

type Props = {
  title: string
  /** Use the link's token; resolves with what to show on success. */
  run: (token: string) => Promise<ReactNode>
}

/** A page opened from an emailed link: it uses the token once, then shows the result. */
export function TokenPage({ title, run }: Props) {
  const [params] = useSearchParams()
  const token = params.get('token') ?? ''
  const [result, setResult] = useState<{ ok: boolean; content: ReactNode } | null>(null)
  const started = useRef(false) // a link works once: never send it twice (React dev renders twice)

  useEffect(() => {
    if (started.current || !token) return
    started.current = true
    run(token)
      .then((content) => setResult({ ok: true, content }))
      .catch((error) => setResult({ ok: false, content: messageOf(error) }))
  }, [run, token])

  return (
    <AuthLayout title={title}>
      {!token && (
        <p className="alert alert-error" role="alert">
          This link is incomplete. Open it again from the email.
        </p>
      )}
      {token && !result && <Loading label="Checking the link…" />}
      {result &&
        (result.ok ? (
          result.content
        ) : (
          <p className="alert alert-error" role="alert">
            {result.content}
          </p>
        ))}
    </AuthLayout>
  )
}
