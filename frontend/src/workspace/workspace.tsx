import { createContext, useContext } from 'react'
import type { Search } from '../api/endpoints'

export type Workspace = {
  searches: Search[] | null
  reloadSearches: () => Promise<void>
  /** Bumped after any change, so the list, the summary and the panel fetch again. */
  revision: number
  changed: () => void
}

export const WorkspaceContext = createContext<Workspace | null>(null)

export function useWorkspace(): Workspace {
  const value = useContext(WorkspaceContext)
  if (!value) throw new Error('useWorkspace needs the Shell')
  return value
}
