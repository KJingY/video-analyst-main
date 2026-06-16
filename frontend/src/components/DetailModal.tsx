import { useState } from 'react'
import { videos as videoApi } from '@/api/client'
import type { BBox } from '@/types'
import { fmtTimestamp } from '@/lib/format'
import { Icon } from './ui/icons'
import type { IconName } from './ui/icons'

export interface DetailItem {
  kind: 'frame' | 'object' | 'ocr' | 'visual' | 'graph'
  title: string
  subtitle?: string
  timestamp_s: number
  confidence?: number
  bbox?: BBox
  frameName?: string
}

interface Props {
  videoId: string
  frames: Array<{ name: string; timestamp_s: number }>
  item: DetailItem
  onClose: () => void
}

const KIND_META: Record<DetailItem['kind'], { label: string; icon: IconName; tone: string }> = {
  frame: { label: 'Keyframe', icon: 'layers', tone: 'text-sky-300' },
  object: { label: 'Detected object', icon: 'search', tone: 'text-emerald-300' },
  ocr: { label: 'Extracted text', icon: 'text', tone: 'text-amber-300' },
  visual: { label: 'Scene caption', icon: 'eye', tone: 'text-sky-300' },
  graph: { label: 'Detected graph', icon: 'chart', tone: 'text-violet-300' },
}

export function DetailModal({ videoId, frames, item, onClose }: Props) {
  const [nat, setNat] = useState<{ w: number; h: number } | null>(null)

  // Pick the exact frame (frames tab) or the nearest frame to the timestamp.
  const frame = item.frameName
    ? { name: item.frameName, timestamp_s: item.timestamp_s }
    : frames.reduce<{ name: string; timestamp_s: number } | null>((best, f) => {
        if (!best) return f
        return Math.abs(f.timestamp_s - item.timestamp_s) < Math.abs(best.timestamp_s - item.timestamp_s) ? f : best
      }, null)

  const meta = KIND_META[item.kind]

  // bbox as percentages of natural size → resolution-independent overlay.
  const box = item.bbox && nat
    ? {
        left: `${(item.bbox.x1 / nat.w) * 100}%`,
        top: `${(item.bbox.y1 / nat.h) * 100}%`,
        width: `${((item.bbox.x2 - item.bbox.x1) / nat.w) * 100}%`,
        height: `${((item.bbox.y2 - item.bbox.y1) / nat.h) * 100}%`,
      }
    : null

  return (
    <div className="fixed inset-0 z-40 grid place-items-center bg-navy-950/75 backdrop-blur-sm animate-fade-in p-6" onClick={onClose}>
      <div className="card w-[560px] max-w-[92vw] max-h-[90vh] flex flex-col shadow-raised overflow-hidden" onClick={(e) => e.stopPropagation()}>
        <div className="shrink-0 flex items-center justify-between px-4 h-12 border-b border-navy-700">
          <span className={`inline-flex items-center gap-2 text-sm font-semibold ${meta.tone}`}>
            <Icon name={meta.icon} size={16} /> {meta.label}
          </span>
          <button onClick={onClose} className="btn-subtle p-1"><Icon name="x" size={16} /></button>
        </div>

        {/* Full generated text shown prominently, above the (often tall) frame. */}
        <div className="shrink-0 px-4 pt-4">
          <p className="text-[15px] leading-relaxed text-white">{item.title}</p>
          {item.subtitle && <p className="mt-1 text-xs text-navy-300">{item.subtitle}</p>}
        </div>

        <div className="p-4 overflow-y-auto">
          <div className="relative rounded-lg overflow-hidden bg-navy-950 grid place-items-center min-h-[180px]">
            {frame ? (
              <>
                <img
                  src={videoApi.frameUrl(videoId, frame.name)}
                  alt={item.title}
                  className="w-full h-auto block"
                  onLoad={(e) => setNat({ w: e.currentTarget.naturalWidth, h: e.currentTarget.naturalHeight })}
                />
                {box && (
                  <div
                    className="absolute border-2 border-accent rounded-sm shadow-glow pointer-events-none"
                    style={box}
                  >
                    <span className="absolute -top-5 left-0 px-1.5 py-0.5 rounded bg-accent text-navy-950 text-[10px] font-semibold whitespace-nowrap">
                      {item.title}
                    </span>
                  </div>
                )}
              </>
            ) : (
              <div className="py-10 text-center text-navy-500 text-xs">
                <Icon name="alert" size={22} className="opacity-40 mx-auto mb-2" />
                Frame image unavailable. Re-analyse the video to regenerate keyframes.
              </div>
            )}
          </div>

          <div className="mt-4 space-y-2.5">
            <Row label="Timestamp"><span className="tabular-nums">{fmtTimestamp(item.timestamp_s)}</span></Row>
            {item.confidence != null && (
              <Row label="Confidence">
                <span className={`tabular-nums font-medium ${meta.tone}`}>{Math.round(item.confidence * 100)}%</span>
              </Row>
            )}
            {item.bbox && (
              <Row label="Region">
                <span className="font-mono text-[11px] text-navy-400">
                  {item.bbox.x1},{item.bbox.y1} → {item.bbox.x2},{item.bbox.y2}
                </span>
              </Row>
            )}
          </div>
        </div>
      </div>
    </div>
  )
}

function Row({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="flex items-start gap-3 text-sm">
      <span className="w-24 shrink-0 text-xs text-navy-400 pt-0.5">{label}</span>
      <span className="flex-1 text-navy-100 break-words">{children}</span>
    </div>
  )
}
