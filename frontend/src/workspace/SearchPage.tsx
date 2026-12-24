import { useEffect, useMemo, useState } from 'react'
import { useParams, useSearchParams } from 'react-router'
import { messageOf } from '../api/client'
import {
  applications,
  searches as searchesApi,
  type ApplicationRow,
  type Sort,
  type Stage,
} from '../api/endpoints'
import { ErrorState, Loading } from '../components/States'
import { STAGES } from '../lib/stages'
import { AddApplicationDialog } from './AddApplicationDialog'
import { ApplicationList } from './ApplicationList'
import { Attention } from './Attention'
import { DescriptionSearch } from './DescriptionSearch'
import { DetailPanel } from './DetailPanel'
import { Pipeline } from './Pipeline'
import { SearchHeader } from './SearchHeader'
import { Toolbar } from './Toolbar'
import { useAsync } from './useAsync'
import { useWorkspace } from './workspace'
import './SearchPage.css'

const SORTS: Sort[] = ['applied', 'company', 'activity']

/** One search: its pipeline, what needs attention, and its applications. The filters live in
 * the URL (?stage=…&q=…&sort=…&app=…), so Back, reload and links keep them. */
export function SearchPage() {
  const searchId = Number(useParams().searchId)
  const [params, setParams] = useSearchParams()
  const { searches, revision } = useWorkspace()
  const search = searches?.find((s) => s.id === searchId)

  const stages = params.getAll('stage').filter((s): s is Stage => STAGES.some((x) => x.id === s))
  const q = params.get('q') ?? ''
  const sortParam = params.get('sort') as Sort | null
  const sort: Sort = sortParam && SORTS.includes(sortParam) ? sortParam : 'applied'
  const openId = Number(params.get('app')) || null
  const [adding, setAdding] = useState(false)

  function update(changes: Record<string, string | string[] | null>) {
    setParams(
      (current) => {
        const next = new URLSearchParams(current)
        for (const [key, value] of Object.entries(changes)) {
          next.delete(key)
          for (const v of Array.isArray(value) ? value : value ? [value] : []) next.append(key, v)
        }
        return next
      },
      { replace: true },
    )
  }

  const summary = useAsync(() => searchesApi.summary(searchId), [searchId, revision])
  const upcoming = useAsync(() => searchesApi.upcoming(searchId), [searchId, revision])

  // The list: the first page when the filters change, more pages on demand.
  const [rows, setRows] = useState<ApplicationRow[] | null>(null)
  const [cursor, setCursor] = useState<string | null>(null)
  const [listError, setListError] = useState<string | null>(null)
  const [loadingMore, setLoadingMore] = useState(false)
  const stagesKey = stages.join(',')
  const query = useMemo(
    () => ({ stages: stagesKey ? (stagesKey.split(',') as Stage[]) : [], q, sort }),
    [stagesKey, q, sort],
  )

  useEffect(() => {
    let current = true
    applications
      .page(searchId, query)
      .then((page) => {
        if (!current) return
        setListError(null)
        setRows(page.applications)
        setCursor(page.next_cursor)
      })
      .catch((error) => current && setListError(messageOf(error)))
    return () => {
      current = false
    }
  }, [searchId, query, revision])

  async function loadMore() {
    if (!cursor) return
    setLoadingMore(true)
    try {
      const page = await applications.page(searchId, { ...query, cursor })
      setRows((existing) => [...(existing ?? []), ...page.applications])
      setCursor(page.next_cursor)
    } catch (error) {
      setListError(messageOf(error))
    } finally {
      setLoadingMore(false)
    }
  }

  if (searches === null) return <Loading />
  if (!search) return <ErrorState message="This search doesn't exist." />

  return (
    <div className={openId ? 'search-page with-panel' : 'search-page'}>
      <div className="search-main">
        <SearchHeader search={search} total={summary.data?.total} />
        <Pipeline
          summary={summary.data}
          selected={stages}
          onToggle={(stage) =>
            update({
              stage:
                stage === null
                  ? null
                  : stages.includes(stage)
                    ? stages.filter((s) => s !== stage)
                    : [...stages, stage],
            })
          }
        />
        <Attention
          summary={summary.data}
          upcoming={upcoming.data}
          onOpen={(id) => update({ app: String(id) })}
        />
        <Toolbar
          q={q}
          sort={sort}
          onSearch={(value) => update({ q: value || null })}
          onSort={(value) => update({ sort: value === 'applied' ? null : value })}
          onAdd={() => setAdding(true)}
        />
        {q.trim().length >= 2 && (
          <DescriptionSearch
            key={`${searchId} ${q.trim()}`}
            searchId={searchId}
            q={q.trim()}
            onOpen={(id) => update({ app: String(id) })}
          />
        )}
        {listError ? (
          <ErrorState message={listError} retry={() => update({})} />
        ) : rows === null ? (
          <Loading />
        ) : (
          <ApplicationList
            rows={rows}
            openId={openId}
            filtered={stages.length > 0 || q !== ''}
            onOpen={(id) => update({ app: String(id) })}
            onAdd={() => setAdding(true)}
            hasMore={cursor !== null}
            loadingMore={loadingMore}
            onLoadMore={loadMore}
          />
        )}
      </div>
      {openId && <DetailPanel applicationId={openId} onClose={() => update({ app: null })} />}
      <AddApplicationDialog
        open={adding}
        searchId={searchId}
        onClose={() => setAdding(false)}
        onCreated={(id) => update({ app: String(id) })}
      />
    </div>
  )
}
