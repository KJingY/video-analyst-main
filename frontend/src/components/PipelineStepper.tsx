import type { AnalysisProgress } from '@/types'
import { Icon } from './ui/icons'

interface Props {
  progress: AnalysisProgress
}

const STAGES: { key: string; label: string }[] = [
  { key: 'probe', label: 'Read metadata' },
  { key: 'audio', label: 'Extract audio' },
  { key: 'transcribe', label: 'Generate transcript' },
  { key: 'frames', label: 'Sample keyframes' },
  { key: 'vision', label: 'Analyse frames' },
  { key: 'done', label: 'Build results' },
]

export function PipelineStepper({ progress }: Props) {
  const currentIdx = STAGES.findIndex((s) => s.key === progress.stage)
  const pct = Math.round(progress.progress * 100)

  return (
    <div className="card p-4 animate-fade-in">
      <div className="flex items-center justify-between mb-3">
        <div className="flex items-center gap-2">
          <span className="grid place-items-center w-7 h-7 rounded-lg bg-accent/15 text-accent">
            <Icon name="bolt" size={15} />
          </span>
          <p className="text-sm font-medium text-white">Analysing video…</p>
        </div>
        <span className="text-xs tabular-nums text-navy-300">{pct}%</span>
      </div>

      <div className="h-1.5 rounded-full bg-navy-700 overflow-hidden mb-4">
        <div className="h-full rounded-full bg-accent transition-all duration-500" style={{ width: `${pct}%` }} />
      </div>

      <ol className="space-y-2">
        {STAGES.map((stage, i) => {
          const done = currentIdx > i || progress.status === 'completed'
          const active = currentIdx === i && progress.status !== 'completed'
          return (
            <li key={stage.key} className="flex items-center gap-2.5 text-sm">
              <span className={`grid place-items-center w-5 h-5 rounded-full shrink-0 ${
                done ? 'bg-emerald-500/20 text-emerald-400'
                : active ? 'bg-accent/20 text-accent'
                : 'bg-navy-700 text-navy-500'
              }`}>
                {done ? <Icon name="check" size={12} />
                  : active ? <span className="w-1.5 h-1.5 rounded-full bg-accent animate-pulse" />
                  : <span className="w-1.5 h-1.5 rounded-full bg-navy-500" />}
              </span>
              <span className={done ? 'text-navy-300' : active ? 'text-white' : 'text-navy-500'}>
                {stage.label}
              </span>
            </li>
          )
        })}
      </ol>
    </div>
  )
}
