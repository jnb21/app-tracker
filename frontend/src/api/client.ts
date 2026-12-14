// The one place that talks to the API. Components call the functions in endpoints.ts, never
// fetch() directly. The session is an httpOnly cookie the browser sends by itself: no token is
// ever stored where a script could read it.

export type Method = 'GET' | 'POST' | 'PATCH' | 'DELETE'

/** A field the API refused, as {"field": "email", "problem": "..."}. */
export type FieldProblem = { field: string; problem: string }

/** Every error the API returns has this shape: {"error": {"code", "message", ...}} (errors.py). */
export class ApiError extends Error {
  status: number
  code: string
  fields: FieldProblem[]

  constructor(status: number, code: string, message: string, fields: FieldProblem[] = []) {
    super(message)
    this.status = status
    this.code = code
    this.fields = fields
  }
}

/** Called when a request finds the session gone, so the app can show the sign-in page. */
let onSignedOut: () => void = () => {}
export function whenSignedOut(callback: () => void): void {
  onSignedOut = callback
}

export async function request<T>(method: Method, path: string, body?: unknown): Promise<T> {
  let response: Response
  try {
    response = await fetch(`/api${path}`, {
      method,
      headers: body === undefined ? {} : { 'Content-Type': 'application/json' },
      body: body === undefined ? undefined : JSON.stringify(body),
    })
  } catch {
    throw new ApiError(0, 'network_error', "Can't reach App Tracker. Check your connection.")
  }

  if (response.status === 204) return undefined as T
  const data: unknown = await response.json().catch(() => null)
  if (response.ok) return data as T

  const error = (data as { error?: { code?: string; message?: string; fields?: FieldProblem[] } })
    ?.error
  const failure = new ApiError(
    response.status,
    error?.code ?? 'unknown_error',
    error?.message ?? 'Something went wrong. Try again.',
    error?.fields ?? [],
  )
  // A session that ended mid-use (expired, signed out elsewhere). The app's first "who am I?"
  // (GET /me) is left out: being signed out is its normal answer, handled by the session.
  if (failure.code === 'not_signed_in' && !(method === 'GET' && path === '/me')) onSignedOut()
  throw failure
}

/** The message to show for an error of any kind. */
export function messageOf(error: unknown): string {
  return error instanceof ApiError ? error.message : 'Something went wrong. Try again.'
}
