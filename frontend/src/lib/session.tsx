import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useRef,
  useState,
  type ReactNode,
} from 'react'
import { ApiError, whenSignedOut } from '../api/client'
import { auth, type Me } from '../api/endpoints'

type SessionState = {
  /** undefined while the first /me is loading; null when signed out. */
  me: Me | null | undefined
  setMe: (me: Me | null) => void
  refresh: () => Promise<void>
  signOut: () => Promise<void>
}

const SessionContext = createContext<SessionState | null>(null)

/** Who is signed in. The cookie decides; this only mirrors what /api/me says. */
export function SessionProvider({ children }: { children: ReactNode }) {
  const [me, setMeState] = useState<Me | null | undefined>(undefined)
  // Bumped whenever the session is set from a sign-in or sign-out. A /me answer that started
  // before that is stale: e.g. opening a confirmation link sends /me (no cookie yet: 401) and the
  // confirmation at the same time, and the late 401 must not undo the new session.
  const version = useRef(0)

  const setMe = useCallback((value: Me | null) => {
    version.current += 1
    setMeState(value)
  }, [])

  const refresh = useCallback(async () => {
    const started = version.current
    try {
      const value = await auth.me()
      if (version.current === started) setMeState(value)
    } catch (error) {
      if (!(error instanceof ApiError && error.status === 401)) throw error
      if (version.current === started) setMeState(null)
    }
  }, [])

  useEffect(() => {
    whenSignedOut(() => setMe(null))
    const started = version.current
    auth
      .me()
      .then((value) => version.current === started && setMeState(value))
      .catch(() => version.current === started && setMeState(null)) // 401 or unreachable
  }, [setMe])

  const signOut = useCallback(async () => {
    await auth.logout().catch(() => {})
    setMe(null)
  }, [setMe])

  return (
    <SessionContext.Provider value={{ me, setMe, refresh, signOut }}>
      {children}
    </SessionContext.Provider>
  )
}

export function useSession(): SessionState {
  const value = useContext(SessionContext)
  if (!value) throw new Error('useSession needs a SessionProvider')
  return value
}

/** The signed-in user, for pages that are only shown when signed in. */
export function useMe(): Me {
  const { me } = useSession()
  if (!me) throw new Error('useMe outside a signed-in page')
  return me
}
