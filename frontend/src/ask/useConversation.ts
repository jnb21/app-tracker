import { useEffect, useState } from 'react'
import { messageOf } from '../api/client'
import { chat, type ChatQuestion } from '../api/endpoints'

const POLL_MS = 1000
const KEY = 'conversation'

/** The conversation of this tab. It survives a reload or a visit to another page; a new tab
 * starts a new one. */
export function useConversation() {
  const [id, setId] = useState(() => sessionStorage.getItem(KEY) ?? start())
  const [questions, setQuestions] = useState<ChatQuestion[] | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [round, setRound] = useState(0) // a new one reads the conversation again

  // Reads the conversation, and again while an answer is awaited. The API gives up on a question
  // that takes too long, so this always ends.
  useEffect(() => {
    let current = true
    let timer: number | undefined
    async function load() {
      try {
        const found = await chat.conversation(id)
        if (!current) return
        setQuestions(found)
        setError(null)
        if (found.at(-1)?.status === 'pending') {
          timer = window.setTimeout(() => void load(), POLL_MS)
        }
      } catch (failure) {
        if (current) setError(messageOf(failure))
      }
    }
    void load()
    return () => {
      current = false
      window.clearTimeout(timer)
    }
  }, [id, round])

  return {
    questions,
    error,
    waiting: questions?.at(-1)?.status === 'pending',
    reload: () => setRound((r) => r + 1),
    /** Rejects if the API refuses the question, e.g. past the daily limit. */
    ask: async (text: string) => {
      const question = await chat.ask(id, text)
      setQuestions((before) => [...(before ?? []), question])
      setRound((r) => r + 1)
    },
    restart: () => {
      setQuestions([])
      setError(null)
      setId(start())
    },
  }
}

function start(): string {
  const id = crypto.randomUUID()
  sessionStorage.setItem(KEY, id)
  return id
}
