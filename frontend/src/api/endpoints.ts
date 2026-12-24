// One function per API route, typed with the schema generated from the backend
// (npm run api:types). If the API changes, regenerating the types makes TypeScript point at
// every call that no longer fits.
import { request } from './client'
import type { components } from './schema'

type S = components['schemas']
export type Me = S['MeResponse']
export type Search = S['SearchResponse']
export type Application = S['ApplicationResponse']
export type KeyPoints = Required<S['KeyPointsResponse']>
export type ApplicationRow = S['ApplicationSummaryResponse']
export type ApplicationPage = S['ApplicationPage']
export type Summary = S['SummaryResponse']
export type StageChange = S['StageChangeResponse']
export type Note = S['NoteResponse']
export type CalendarEvent = S['EventResponse']
export type UpcomingEvent = S['UpcomingEventResponse']
export type Posting = S['PostingResponse']
export type ChatQuestion = S['QuestionResponse']
export type Session = S['SessionResponse']
export type Stage = S['MoveStageRequest']['stage']
export type Sort = 'applied' | 'company' | 'activity'
export type NewApplication = S['CreateApplicationRequest']
export type ApplicationChanges = S['UpdateApplicationRequest']
export type NewEvent = S['CreateEventRequest']
export type EventChanges = S['UpdateEventRequest']
export type ProfileChanges = S['UpdateProfileRequest']

type Message = S['MessageResponse']

// accounts and sessions
export const auth = {
  me: () => request<Me>('GET', '/me'),
  register: (body: S['RegisterRequest']) => request<Message>('POST', '/auth/register', body),
  verifyEmail: (token: string) =>
    request<Me>('POST', '/auth/verify-email', { token, keep_signed_in: true }),
  resend: (email: string) => request<Message>('POST', '/auth/verify-email/resend', { email }),
  login: (body: S['LoginRequest']) => request<Me>('POST', '/auth/login', body),
  logout: () => request<void>('POST', '/auth/logout'),
  requestReset: (email: string) =>
    request<Message>('POST', '/auth/password-reset/request', { email }),
  reset: (token: string, password: string) =>
    request<Message>('POST', '/auth/password-reset/confirm', { token, password }),
  confirmEmailChange: (token: string) =>
    request<Message>('POST', '/auth/confirm-email-change', { token }),
}

// the profile
export const profile = {
  onboard: (body: S['OnboardingRequest']) =>
    request<S['OnboardingResponse']>('POST', '/me/onboarding', body),
  update: (body: ProfileChanges) => request<Me>('PATCH', '/me', body),
  changePassword: (current_password: string, new_password: string) =>
    request<Message>('POST', '/me/password', { current_password, new_password }),
  changeEmail: (new_email: string, password: string) =>
    request<Message>('POST', '/me/email', { new_email, password }),
  sessions: () => request<Session[]>('GET', '/me/sessions'),
  endSession: (id: number) => request<void>('DELETE', `/me/sessions/${id}`),
  endAllSessions: () => request<void>('POST', '/me/sessions/revoke-all'),
  deleteAccount: (password: string) =>
    request<S['DeletionResponse']>('DELETE', '/me', { password }),
  restore: () => request<Me>('POST', '/me/restore'),
}

// searches
export const searches = {
  list: (archived = false) =>
    request<Search[]>('GET', `/searches${archived ? '?archived=true' : ''}`),
  create: (body: S['CreateSearchRequest']) => request<Search>('POST', '/searches', body),
  update: (id: number, body: S['UpdateSearchRequest']) =>
    request<Search>('PATCH', `/searches/${id}`, body),
  remove: (id: number) => request<void>('DELETE', `/searches/${id}`),
  summary: (id: number) => request<Summary>('GET', `/searches/${id}/summary`),
  upcoming: (id: number, days = 7) =>
    request<UpcomingEvent[]>('GET', `/searches/${id}/events?days=${days}`),
}

export type ListQuery = { stages: Stage[]; q: string; sort: Sort; cursor?: string | null }

// applications
export const applications = {
  page: (searchId: number, query: ListQuery) => {
    const params = new URLSearchParams({ sort: query.sort, limit: '50' })
    for (const stage of query.stages) params.append('stage', stage)
    if (query.q.trim()) params.set('q', query.q.trim())
    if (query.cursor) params.set('cursor', query.cursor)
    return request<ApplicationPage>('GET', `/searches/${searchId}/applications?${params}`)
  },
  create: (searchId: number, body: NewApplication) =>
    request<Application>('POST', `/searches/${searchId}/applications`, body),
  get: (id: number) => request<Application>('GET', `/applications/${id}`),
  /** Starts finding them the first time; ask again while they're pending. */
  keyPoints: (id: number) => request<KeyPoints>('POST', `/applications/${id}/key-points`),
  /** The closest job descriptions by meaning: the best ones, not all of them. */
  searchDescriptions: (searchId: number, q: string) =>
    request<S['JobSearchResponse']>(
      'GET',
      `/job-descriptions/search?${new URLSearchParams({ q, search_id: String(searchId) })}`,
    ),
  update: (id: number, body: ApplicationChanges) =>
    request<Application>('PATCH', `/applications/${id}`, body),
  remove: (id: number) => request<void>('DELETE', `/applications/${id}`),
  move: (id: number, stage: Stage, happened_on?: string) =>
    request<Application>('POST', `/applications/${id}/stage`, { stage, happened_on }),
  undoMove: (id: number) => request<Application>('POST', `/applications/${id}/stage/undo`),
  history: (id: number) => request<StageChange[]>('GET', `/applications/${id}/history`),
  correctDate: (changeId: number, happened_on: string) =>
    request<StageChange>('PATCH', `/stage-changes/${changeId}`, { happened_on }),
  bulk: (body: S['BulkRequest']) => request<S['BulkResponse']>('POST', '/applications/bulk', body),
}

// imports of a posting link: start one, then ask for it until it's no longer pending
export const postings = {
  start: (url: string) => request<Posting>('POST', '/postings', { url }),
  get: (id: number) => request<Posting>('GET', `/postings/${id}`),
}

// questions about one's own applications: ask, then read the conversation until it's answered
export const chat = {
  ask: (conversation_id: string, question: string) =>
    request<ChatQuestion>('POST', '/chat/questions', { conversation_id, question }),
  conversation: (id: string) => request<ChatQuestion[]>('GET', `/chat/conversations/${id}`),
}

// notes and events
export const notes = {
  list: (applicationId: number) => request<Note[]>('GET', `/applications/${applicationId}/notes`),
  add: (applicationId: number, body: string) =>
    request<Note>('POST', `/applications/${applicationId}/notes`, { body }),
  edit: (id: number, body: string) => request<Note>('PATCH', `/notes/${id}`, { body }),
  remove: (id: number) => request<void>('DELETE', `/notes/${id}`),
}

export const events = {
  list: (applicationId: number) =>
    request<CalendarEvent[]>('GET', `/applications/${applicationId}/events`),
  add: (applicationId: number, body: NewEvent) =>
    request<CalendarEvent>('POST', `/applications/${applicationId}/events`, body),
  update: (id: number, body: EventChanges) =>
    request<CalendarEvent>('PATCH', `/events/${id}`, body),
  remove: (id: number) => request<void>('DELETE', `/events/${id}`),
}
