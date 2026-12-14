import { Navigate } from 'react-router'
import { Empty, Loading } from '../components/States'
import { useWorkspace } from './workspace'

/** "/" opens the newest term that isn't archived. */
export function Home() {
  const { searches } = useWorkspace()
  if (searches === null) return <Loading />
  const first = searches.find((s) => !s.archived) ?? searches[0]
  if (first) return <Navigate to={`/searches/${first.id}`} replace />
  return (
    <Empty title="No searches yet">Create one from the sidebar, for example “Summer 2027”.</Empty>
  )
}
