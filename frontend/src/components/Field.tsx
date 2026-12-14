import { useId, type ReactNode } from 'react'

type Props = {
  label: string
  error?: string | null
  hint?: string
  children: (props: {
    id: string
    'aria-invalid'?: boolean
    'aria-describedby'?: string
  }) => ReactNode
}

/** A label, its control, and a hint or an error linked to the control (aria-describedby), so
 * screen readers read the problem with the field. */
export function Field({ label, error, hint, children }: Props) {
  const id = useId()
  const noteId = `${id}-note`
  const note = error || hint
  return (
    <div className="field">
      <label htmlFor={id}>{label}</label>
      {children({
        id,
        'aria-invalid': error ? true : undefined,
        'aria-describedby': note ? noteId : undefined,
      })}
      {note && (
        <p id={noteId} className={error ? 'error' : 'hint'}>
          {note}
        </p>
      )}
    </div>
  )
}

/** The API's per-field problems, keyed by field name. */
export function fieldErrors(fields: { field: string; problem: string }[]): Record<string, string> {
  return Object.fromEntries(fields.map((f) => [f.field, f.problem]))
}
