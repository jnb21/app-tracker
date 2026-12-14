import { stageLabel, stageStyle } from '../lib/stages'

export function StageTag({ stage }: { stage: string }) {
  return (
    <span className="tag" style={stageStyle(stage)}>
      {stageLabel(stage)}
    </span>
  )
}
