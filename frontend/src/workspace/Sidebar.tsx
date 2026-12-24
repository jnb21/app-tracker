import { Archive, LogOut, MessageCircleQuestion, Plus, Settings, X } from 'lucide-react'
import { useState } from 'react'
import { NavLink } from 'react-router'
import { useMe, useSession } from '../lib/session'
import { NewSearchDialog } from './NewSearchDialog'
import { useWorkspace } from './workspace'
import { BrandMark } from '../components/BrandMark'
import './Sidebar.css'

export function Sidebar({ onClose }: { onClose: () => void }) {
  const me = useMe()
  const { signOut } = useSession()
  const { searches } = useWorkspace()
  const [showArchived, setShowArchived] = useState(false)
  const [creating, setCreating] = useState(false)

  const active = searches?.filter((s) => !s.archived) ?? []
  const archived = searches?.filter((s) => s.archived) ?? []

  return (
    // On small screens the sidebar is a menu: choosing a page closes it.
    <nav
      className="sidebar"
      aria-label="Searches"
      onClick={(e) => {
        if ((e.target as HTMLElement).closest('a')) onClose()
      }}
    >
      <div className="sidebar-top">
        <span className="sidebar-brand">
          <BrandMark />
          App Tracker
        </span>
        <button
          type="button"
          className="btn btn-ghost btn-icon sidebar-close"
          onClick={onClose}
          aria-label="Close the menu"
        >
          <X size={18} aria-hidden />
        </button>
      </div>

      <p className="sidebar-label">Searches</p>
      <ul className="sidebar-list">
        {active.map((s) => (
          <li key={s.id}>
            <NavLink to={`/searches/${s.id}`} className="sidebar-item">
              {s.name}
            </NavLink>
          </li>
        ))}
        <li>
          <button
            type="button"
            className="sidebar-item sidebar-action"
            onClick={() => setCreating(true)}
          >
            <Plus size={16} aria-hidden /> New search
          </button>
        </li>
      </ul>

      {archived.length > 0 && (
        <>
          <button
            type="button"
            className="sidebar-item sidebar-action"
            aria-expanded={showArchived}
            onClick={() => setShowArchived((v) => !v)}
          >
            <Archive size={16} aria-hidden /> Archived ({archived.length})
          </button>
          {showArchived && (
            <ul className="sidebar-list">
              {archived.map((s) => (
                <li key={s.id}>
                  <NavLink to={`/searches/${s.id}`} className="sidebar-item muted">
                    {s.name}
                  </NavLink>
                </li>
              ))}
            </ul>
          )}
        </>
      )}

      <div className="sidebar-bottom">
        <NavLink to="/ask" className="sidebar-item">
          <MessageCircleQuestion size={16} aria-hidden /> Ask
        </NavLink>
        <NavLink to="/settings" className="sidebar-item">
          <Settings size={16} aria-hidden /> Settings
        </NavLink>
        <button type="button" className="sidebar-item sidebar-action" onClick={signOut}>
          <LogOut size={16} aria-hidden /> Sign out
        </button>
        <p className="sidebar-user muted" title={me.email}>
          {me.display_name || me.email}
        </p>
      </div>

      <NewSearchDialog open={creating} onClose={() => setCreating(false)} />
    </nav>
  )
}
