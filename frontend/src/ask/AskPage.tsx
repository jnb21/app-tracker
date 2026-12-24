import { ArrowUp, SquarePen } from 'lucide-react'
import { useEffect, useRef, useState, type FormEvent } from 'react'
import { Link } from 'react-router'
import { messageOf } from '../api/client'
import type { ChatQuestion } from '../api/endpoints'
import { ErrorState, Loading } from '../components/States'
import { useConversation } from './useConversation'
import './AskPage.css'

const EXAMPLES = [
  'Which applications have had no answer for over a month?',
  'What do I have next week?',
  'Which of my jobs mention Python?',
  'Which postings would suit someone who likes working with people?',
]

/** Questions about the user's own applications, answered by an assistant that can only read. */
export function AskPage() {
  const { questions, error, waiting, reload, ask, restart } = useConversation()
  const [text, setText] = useState('')
  const [sending, setSending] = useState(false)
  const [refusal, setRefusal] = useState<string | null>(null)
  const input = useRef<HTMLTextAreaElement>(null)
  const end = useRef<HTMLDivElement>(null)

  const last = questions?.at(-1)
  useEffect(() => {
    if (last) end.current?.scrollIntoView({ block: 'end' })
  }, [last?.id, last?.status]) // eslint-disable-line react-hooks/exhaustive-deps -- not on every poll

  const busy = sending || waiting
  async function send(question: string) {
    if (busy || !question.trim()) return
    setSending(true)
    setRefusal(null)
    try {
      await ask(question.trim())
      setText('')
    } catch (failure) {
      setText(question) // nothing typed is lost
      setRefusal(messageOf(failure))
    } finally {
      setSending(false)
      input.current?.focus()
    }
  }

  return (
    <div className="ask">
      <header className="ask-header">
        <h1>Ask about your applications</h1>
        {!!questions?.length && (
          <button
            type="button"
            className="btn btn-secondary"
            onClick={() => {
              restart()
              setRefusal(null)
              input.current?.focus()
            }}
          >
            <SquarePen size={16} aria-hidden /> New conversation
          </button>
        )}
      </header>

      <div className="ask-log" role="log" aria-label="Conversation">
        {error ? (
          <ErrorState message={error} retry={reload} />
        ) : !questions ? (
          <Loading />
        ) : questions.length ? (
          questions.map((q) => <Exchange key={q.id} question={q} />)
        ) : (
          <div className="ask-examples">
            <p className="muted">
              Ask about stages, dates, interviews, or what the job descriptions say. For example:
            </p>
            {EXAMPLES.map((example) => (
              <button
                key={example}
                type="button"
                className="btn btn-secondary"
                disabled={busy}
                onClick={() => void send(example)}
              >
                {example}
              </button>
            ))}
          </div>
        )}
        <div ref={end} className="ask-end" />
      </div>

      <form
        className="ask-form"
        onSubmit={(e: FormEvent) => {
          e.preventDefault()
          void send(text)
        }}
      >
        {refusal && (
          <p className="alert alert-error" role="alert">
            {refusal}
          </p>
        )}
        <div className="ask-row">
          <textarea
            ref={input}
            className="input"
            aria-label="Your question"
            aria-describedby="ask-note"
            placeholder="Ask a question"
            rows={2}
            maxLength={1000}
            value={text}
            onChange={(e) => setText(e.target.value)}
            onKeyDown={(e) => {
              // Enter sends, Shift+Enter starts a line. Not while an accent or a Chinese or
              // Japanese word is being composed: Enter then only confirms it.
              if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
                e.preventDefault()
                void send(text)
              }
            }}
          />
          <button
            type="submit"
            className="btn btn-primary btn-icon"
            aria-label="Send"
            disabled={busy || !text.trim()}
          >
            <ArrowUp size={18} aria-hidden />
          </button>
        </div>
        <p id="ask-note" className="ask-note muted">
          Answered by an AI, which can be wrong. It reads your applications and can’t change them.
          Your personal notes are never used.
        </p>
      </form>
    </div>
  )
}

function Exchange({ question: q }: { question: ChatQuestion }) {
  return (
    <article className="exchange">
      <p className="exchange-question">
        <span className="visually-hidden">You asked: </span>
        {q.question}
      </p>
      {q.status === 'pending' ? (
        <p className="exchange-waiting muted">
          <span className="spinner" aria-hidden /> Looking through your applications…
        </p>
      ) : q.status === 'failed' ? (
        <p className="exchange-answer muted">
          This question couldn’t be answered. Try asking it again, or in other words.
        </p>
      ) : (
        // Plain text on purpose: an answer can quote a posting, so nothing in it becomes a link.
        <p className="exchange-answer">{q.answer}</p>
      )}
      {q.sources.length > 0 && (
        <ul className="exchange-sources" aria-label="Applications in this answer">
          {q.sources.map((s) => (
            <li key={s.application_id}>
              <Link to={`/searches/${s.search_id}?app=${s.application_id}`}>
                <strong>{s.company}</strong> <span className="muted">{s.role}</span>
              </Link>
            </li>
          ))}
        </ul>
      )}
    </article>
  )
}
