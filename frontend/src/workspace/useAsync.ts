import { useEffect, useState } from 'react'
import { messageOf } from '../api/client'

export type Async<T> = { data: T | null; error: string | null; loading: boolean }

type Result<T> = { key: string; data: T | null; error: string | null }

/** Run `load` whenever `deps` change and keep its latest result. An answer that arrives after a
 * newer request started is ignored, so a slow old response never overwrites a fresh one.
 * `loading` is true while the result shown belongs to older inputs (the old data stays visible
 * meanwhile, so nothing jumps). */
export function useAsync<T>(
  load: () => Promise<T>,
  deps: unknown[],
): Async<T> & { reload: () => void } {
  const [nonce, setNonce] = useState(0)
  const key = JSON.stringify([...deps, nonce])
  const [result, setResult] = useState<Result<T>>({ key: '', data: null, error: null })

  useEffect(() => {
    let current = true
    load()
      .then((data) => current && setResult({ key, data, error: null }))
      .catch((error) => current && setResult({ key, data: null, error: messageOf(error) }))
    return () => {
      current = false
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps -- `key` stands for the caller's deps
  }, [key])

  return {
    data: result.data,
    error: result.key === key ? result.error : null,
    loading: result.key !== key,
    reload: () => setNonce((n) => n + 1),
  }
}
