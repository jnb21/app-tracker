import { Check } from 'lucide-react'

/** The App Tracker mark: a check in the accent square (the favicon uses the same shape). */
export function BrandMark() {
  return (
    <span className="brand-mark" aria-hidden>
      <Check size={15} strokeWidth={3} />
    </span>
  )
}
