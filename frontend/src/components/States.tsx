import type { ReactNode } from 'react'
import './States.css'

/** Loading that keeps its place: no layout jump when the content arrives. */
export function Loading({ label = 'Loading…' }: { label?: string }) {
  return (
    <div className="state" aria-busy="true">
      <span className="spinner" aria-hidden />
      <span className="muted">{label}</span>
    </div>
  )
}

/** An empty list always says what to do next. */
export function Empty({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className="state state-empty">
      <p className="state-title">{title}</p>
      {children && <div className="muted">{children}</div>}
    </div>
  )
}

export function ErrorState({ message, retry }: { message: string; retry?: () => void }) {
  return (
    <div className="state" role="alert">
      <p>{message}</p>
      {retry && (
        <button type="button" className="btn btn-secondary" onClick={retry}>
          Try again
        </button>
      )}
    </div>
  )
}

/** A company's first letter in a tinted square, until logos exist. */
export function Initial({ name }: { name: string }) {
  return (
    <span className="initial" aria-hidden>
      {name.trim().charAt(0).toUpperCase() || '?'}
    </span>
  )
}
