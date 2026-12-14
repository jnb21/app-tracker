import type { Stage } from '../api/endpoints'

/** The backend's 8 stages, in pipeline order, with their labels. */
export const STAGES: { id: Stage; label: string; short: string }[] = [
  { id: 'saved', label: 'Saved', short: 'Saved' },
  { id: 'applied', label: 'Applied', short: 'Applied' },
  { id: 'online_assessment', label: 'Online assessment', short: 'Assessment' },
  { id: 'interviewing', label: 'Interviewing', short: 'Interviewing' },
  { id: 'offer', label: 'Offer', short: 'Offer' },
  { id: 'accepted', label: 'Accepted', short: 'Accepted' },
  { id: 'rejected', label: 'Rejected', short: 'Rejected' },
  { id: 'withdrawn', label: 'Withdrawn', short: 'Withdrawn' },
]

export function stageLabel(stage: string): string {
  return STAGES.find((s) => s.id === stage)?.label ?? stage
}

/** The tag colours for a stage (tokens.css: --<stage>-fg / --<stage>-bg). */
export function stageStyle(stage: string): React.CSSProperties {
  return { color: `var(--${stage}-fg)`, background: `var(--${stage}-bg)` }
}

export const EVENT_KINDS = [
  { id: 'interview', label: 'Interview' },
  { id: 'online_assessment', label: 'Online assessment' },
  { id: 'offer_deadline', label: 'Offer deadline' },
  { id: 'application_deadline', label: 'Application deadline' },
  { id: 'other', label: 'Other' },
] as const

export function eventKindLabel(kind: string): string {
  return EVENT_KINDS.find((k) => k.id === kind)?.label ?? kind
}

export const REMINDER_STATUS: Record<string, string> = {
  pending: 'Planned',
  queued: 'Sent',
  cancelled: 'Cancelled',
  missed: 'Missed',
  skipped: 'Not sent',
}
