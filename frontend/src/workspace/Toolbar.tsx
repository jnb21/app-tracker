import { Plus, Search as SearchIcon } from 'lucide-react'
import { useEffect, useState } from 'react'
import type { Sort } from '../api/endpoints'
import './Toolbar.css'

type Props = {
  q: string
  sort: Sort
  onSearch: (q: string) => void
  onSort: (sort: Sort) => void
  onAdd: () => void
}

export function Toolbar({ q, sort, onSearch, onSort, onAdd }: Props) {
  const [text, setText] = useState(q)

  // Search 250 ms after the last key, not on every key.
  useEffect(() => {
    if (text === q) return
    const timer = window.setTimeout(() => onSearch(text), 250)
    return () => window.clearTimeout(timer)
  }, [text, q, onSearch])

  return (
    <div className="toolbar">
      <label className="toolbar-search">
        <SearchIcon size={16} aria-hidden />
        <span className="visually-hidden">Search applications</span>
        <input
          className="input"
          type="search"
          placeholder="Search company, role, location or notes"
          value={text}
          onChange={(e) => setText(e.target.value)}
          maxLength={100}
        />
      </label>
      <select
        className="input toolbar-sort"
        aria-label="Sort by"
        value={sort}
        onChange={(e) => onSort(e.target.value as Sort)}
      >
        <option value="applied">Newest applied</option>
        <option value="activity">Latest activity</option>
        <option value="company">Company A–Z</option>
      </select>
      <button type="button" className="btn btn-primary" onClick={onAdd}>
        <Plus size={16} aria-hidden /> Add application
      </button>
    </div>
  )
}
