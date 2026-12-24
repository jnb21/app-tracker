import { postings, type Posting } from '../api/endpoints'

const POLL_MS = 700

/** Import a posting link and wait for the result. The API gives up on an import that takes too
 * long, so this always ends. Stops asking (and returns null) once `isCurrent` says no. */
export async function importPosting(
  url: string,
  isCurrent: () => boolean,
): Promise<Posting | null> {
  let posting = await postings.start(url)
  while (posting.status === 'pending') {
    await new Promise((resolve) => setTimeout(resolve, POLL_MS))
    if (!isCurrent()) return null
    posting = await postings.get(posting.id)
  }
  return isCurrent() ? posting : null
}

const EXPECTED = ['company', 'role', 'location'] as const

/** What to tell the user under the link: what they still have to fill in. Work mode is left out
 * (most postings don't say), and the description has its own warning. */
export function importNote(posting: Posting): string {
  if (posting.failure === 'not_a_posting')
    return "That link doesn't lead to a single job posting. Open the job itself and paste its link."
  if (posting.status === 'failed')
    return "We couldn't read that page. Fill in the details yourself."
  const missing = EXPECTED.filter((name) => posting.missing.includes(name))
  if (missing.length === EXPECTED.length)
    return "That page didn't say much: fill in the details yourself."
  if (missing.length)
    return `Some details were found. Still missing: ${missing.join(', ')}. Check the rest before saving.`
  return 'Filled from the posting. Check the details before saving.'
}

/** A warning when the job description isn't the whole posting, or null when it is. */
export function descriptionWarning(posting: Posting): string | null {
  if (posting.failure === 'not_a_posting') return null // the note says to use another link
  if (posting.status === 'failed' || posting.description_quality === 'missing')
    return "We couldn't find the job description. Copy it from the posting and paste it here."
  if (posting.description_quality === 'summary_only')
    return 'This looks like a short summary, not the full job description. Copy it from the posting and paste it here.'
  return null
}
