import { Menu } from 'lucide-react'
import { useCallback, useEffect, useState } from 'react'
import { Outlet } from 'react-router'
import { searches as searchesApi, type Search } from '../api/endpoints'
import { Sidebar } from './Sidebar'
import { WorkspaceContext } from './workspace'
import './Shell.css'

/** The signed-in layout: the sidebar of searches, and the page next to it. */
export function Shell() {
  const [searches, setSearches] = useState<Search[] | null>(null)
  const [revision, setRevision] = useState(0)
  const [menuOpen, setMenuOpen] = useState(false)

  const reloadSearches = useCallback(async () => {
    setSearches(await searchesApi.list(true))
  }, [])
  const changed = useCallback(() => setRevision((r) => r + 1), [])

  useEffect(() => {
    searchesApi
      .list(true)
      .then(setSearches)
      .catch(() => setSearches([]))
  }, [])

  return (
    <WorkspaceContext.Provider value={{ searches, reloadSearches, revision, changed }}>
      <div className={menuOpen ? 'shell menu-open' : 'shell'}>
        <Sidebar onClose={() => setMenuOpen(false)} />
        <div className="shell-scrim" onClick={() => setMenuOpen(false)} aria-hidden />
        <main className="shell-main">
          <button
            type="button"
            className="btn btn-ghost btn-icon menu-button"
            aria-label="Open the menu"
            aria-expanded={menuOpen}
            onClick={() => setMenuOpen(true)}
          >
            <Menu size={18} aria-hidden />
          </button>
          <Outlet />
        </main>
      </div>
    </WorkspaceContext.Provider>
  )
}
