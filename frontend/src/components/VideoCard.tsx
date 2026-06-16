import { useState } from 'react'
import type { Video } from '@/types'
import { fmtDuration, statusMeta } from '@/lib/format'
import { Icon } from './ui/icons'

interface Props {
  video: Video
  active: boolean
  messageCount?: number
  onSelect: () => void
  onDelete: () => void
}

function gradientFor(id: string): string {
  const palettes = [
    'from-sky-500/30 to-violet-500/30',
    'from-emerald-500/30 to-teal-500/30',
    'from-amber-500/30 to-rose-500/30',
    'from-fuchsia-500/30 to-indigo-500/30',
  ]
  let h = 0
  for (const ch of id) h = (h * 31 + ch.charCodeAt(0)) >>> 0
  return palettes[h % palettes.length]
}

export function VideoCard({ video, active, messageCount = 0, onSelect, onDelete }: Props) {
  const st = statusMeta(video.analysis_status)
  const [confirming, setConfirming] = useState(false)

  return (
    <div
      className={`group relative w-full rounded-xl border p-2 flex gap-2.5 transition-all ${
        active
          ? 'border-accent/50 bg-accent-dim shadow-glow'
          : 'border-transparent hover:border-navy-600 hover:bg-navy-700/60'
      }`}
    >
      <button onClick={onSelect} className="flex gap-2.5 flex-1 min-w-0 text-left">
        {/* Thumbnail */}
        <div
          className={`relative shrink-0 w-14 h-14 rounded-lg bg-gradient-to-br ${gradientFor(video.id)} grid place-items-center overflow-hidden`}
        >
          <Icon name="video" size={20} className="text-white/60" />
          {video.duration_seconds ? (
            <span className="absolute bottom-0.5 right-0.5 px-1 rounded bg-navy-950/80 text-[9px] text-white tabular-nums">
              {fmtDuration(video.duration_seconds)}
            </span>
          ) : null}
        </div>

        {/* Info */}
        <div className="min-w-0 flex-1 flex flex-col justify-center gap-1.5">
          <p
            className={`truncate text-[13px] font-medium leading-snug ${active ? 'text-white' : 'text-navy-100'}`}
            title={video.filename}
          >
            {video.filename}
          </p>
          <div className="flex items-center gap-1.5 flex-wrap">
            <span className={`chip self-start ${st.chip} !px-1.5 !py-0.5 !text-[10px]`}>
              <span className={`w-1.5 h-1.5 rounded-full ${st.dot}`} />
              {st.label}
            </span>
            {messageCount > 0 && (
              <span className="text-[10px] text-navy-500 tabular-nums">
                {messageCount} msg{messageCount !== 1 ? 's' : ''}
              </span>
            )}
          </div>
        </div>
      </button>

      {/* Delete button */}
      {!confirming && (
        <button
          onClick={(e) => { e.stopPropagation(); setConfirming(true) }}
          className="hidden group-hover:grid place-items-center absolute top-1.5 right-1.5 w-6 h-6 rounded-md bg-navy-950/70 text-navy-400 hover:text-rose-400 transition-colors"
          title="Delete video"
        >
          <Icon name="trash" size={13} />
        </button>
      )}

      {/* Delete confirmation */}
      {confirming && (
        <div
          className="absolute inset-0 rounded-xl bg-navy-950/95 flex items-center justify-center gap-2 px-2 animate-fade-in"
          onClick={(e) => e.stopPropagation()}
        >
          <span className="text-xs text-navy-200">Delete?</span>
          <button
            onClick={() => { setConfirming(false); onDelete() }}
            className="chip bg-rose-500/15 text-rose-300 hover:bg-rose-500/25 transition-colors"
          >
            <Icon name="trash" size={12} /> Delete
          </button>
          <button
            onClick={() => setConfirming(false)}
            className="chip bg-navy-700 text-navy-300 hover:text-white transition-colors"
          >
            Cancel
          </button>
        </div>
      )}
    </div>
  )
}
