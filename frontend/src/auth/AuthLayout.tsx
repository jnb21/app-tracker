import type { ReactNode } from 'react'
import { Link } from 'react-router'
import { BrandMark } from '../components/BrandMark'
import './Auth.css'

/** The centred card used by every page before sign-in. */
export function AuthLayout({
  title,
  children,
  footer,
}: {
  title: string
  children: ReactNode
  footer?: ReactNode
}) {
  return (
    <main className="auth">
      <Link to="/" className="auth-brand">
        <BrandMark />
        App Tracker
      </Link>
      <section className="auth-card" aria-labelledby="auth-title">
        <h1 id="auth-title">{title}</h1>
        {children}
      </section>
      {footer && <p className="auth-footer muted">{footer}</p>}
    </main>
  )
}
