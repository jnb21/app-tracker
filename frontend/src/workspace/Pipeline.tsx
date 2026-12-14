import type { Stage, Summary } from '../api/endpoints'
import { STAGES, stageStyle } from '../lib/stages'
import './Pipeline.css'

type Props = { summary: Summary | null; selected: Stage[]; onToggle: (stage: Stage | null) => void }

/** A card per stage with its count. Clicking one filters the list; "All" clears the filter. */
export function Pipeline({ summary, selected, onToggle }: Props) {
  return (
    <div className="pipeline" role="group" aria-label="Filter by stage">
      <button
        type="button"
        className="pipeline-card pipeline-all"
        aria-label={`All: ${summary?.total ?? 0}`}
        aria-pressed={selected.length === 0}
        onClick={() => onToggle(null)}
      >
        <span className="pipeline-count">{summary?.total ?? '–'}</span>
        <span className="pipeline-name">All</span>
      </button>
      {STAGES.map((stage) => {
        const count = summary?.counts[stage.id] ?? 0
        return (
          <button
            key={stage.id}
            type="button"
            className="pipeline-card"
            style={count > 0 ? stageStyle(stage.id) : undefined}
            aria-label={`${stage.label}: ${count}`}
            aria-pressed={selected.includes(stage.id)}
            data-empty={count === 0 || undefined}
            onClick={() => onToggle(stage.id)}
          >
            <span className="pipeline-count">{summary ? count : '–'}</span>
            <span className="pipeline-name">{stage.short}</span>
          </button>
        )
      })}
    </div>
  )
}
