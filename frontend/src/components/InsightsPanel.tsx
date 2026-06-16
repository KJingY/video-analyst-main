import { useMemo, useState } from 'react'
import type { AnalysisResults } from '@/types'
import { videos as videoApi } from '@/api/client'
import { useUIStore, type InsightsTab } from '@/store/uiStore'
import { fmtTimestamp } from '@/lib/format'
import { Icon } from './ui/icons'
import type { IconName } from './ui/icons'
import { DetailModal, type DetailItem } from './DetailModal'

interface Props {
  results: AnalysisResults | null | undefined
  status: string
}

const TABS: { key: InsightsTab; label: string; icon: IconName }[] = [
  { key: 'frames', label: 'Frames', icon: 'layers' },
  { key: 'objects', label: 'Objects', icon: 'search' },
  { key: 'ocr', label: 'OCR', icon: 'text' },
  { key: 'visual', label: 'Visual', icon: 'eye' },
  { key: 'graphs', label: 'Graphs', icon: 'chart' },
  { key: 'timeline', label: 'Timeline', icon: 'clock' },
]

// Graph detections store the box as [x, y, w, h]; the modal overlay wants
// {x1, y1, x2, y2}. Returns undefined when no/invalid box is present.
function graphBBox(b?: number[]) {
  if (!b || b.length < 4) return undefined
  const [x, y, w, h] = b
  return { x1: x, y1: y, x2: x + w, y2: y + h }
}

interface Row { main: string; ts: number; conf?: number; onClick: () => void }

export function InsightsPanel({ results, status }: Props) {
  const tab = useUIStore((s) => s.insightsTab)
  const setTab = useUIStore((s) => s.setInsightsTab)
  const vision = results?.results.vision
  const videoId = results?.video_id ?? ''
  const frames = vision?.frames ?? []
  const [detail, setDetail] = useState<DetailItem | null>(null)

  const timeline = useMemo<DetailItem[]>(() => {
    if (!vision) return []
    const ev: DetailItem[] = []
    for (const o of vision.detected_objects) ev.push({ kind: 'object', title: o.label, timestamp_s: o.timestamp_s, confidence: o.confidence, bbox: o.bbox })
    for (const c of vision.frame_captions) ev.push({ kind: 'visual', title: c.caption, timestamp_s: c.timestamp_s })
    for (const t of vision.ocr_text_blocks) ev.push({ kind: 'ocr', title: t.text, timestamp_s: t.timestamp_s, confidence: t.confidence, bbox: t.bbox })
    for (const g of vision.graph_detections) ev.push({ kind: 'graph', title: g.description || `${g.chart_type} chart`, subtitle: `Chart type: ${g.chart_type}`, timestamp_s: g.timestamp_s, confidence: g.confidence, bbox: graphBBox(g.bounding_box) })
    return ev.sort((a, b) => a.timestamp_s - b.timestamp_s)
  }, [vision])

  return (
    <div className="flex flex-col h-full">
      <div className="h-14 flex items-center px-4 border-b border-navy-700 shrink-0">
        <Icon name="layers" size={16} className="text-accent" />
        <span className="ml-2 text-sm font-semibold text-white">Insights</span>
      </div>

      <div className="flex gap-0.5 p-2 border-b border-navy-700 shrink-0">
        {TABS.map((t) => (
          <button
            key={t.key}
            onClick={() => setTab(t.key)}
            className={`flex-1 flex flex-col items-center gap-1 py-2 rounded-lg text-[10px] font-medium transition-colors ${
              tab === t.key ? 'bg-accent-dim text-accent' : 'text-navy-400 hover:text-white hover:bg-navy-700'
            }`}
          >
            <Icon name={t.icon} size={15} />
            {t.label}
          </button>
        ))}
      </div>

      <div className="flex-1 overflow-y-auto p-3">
        {status !== 'completed' ? (
          <Empty icon="bolt" text="Run analysis to populate insights." />
        ) : tab === 'frames' ? (
          frames.length > 0 ? (
            <div className="grid grid-cols-2 gap-2">
              {frames.map((f, i) => (
                <button
                  key={f.name}
                  onClick={() => setDetail({ kind: 'frame', frameName: f.name, title: `Frame ${i + 1}`, timestamp_s: f.timestamp_s })}
                  className="group relative rounded-lg overflow-hidden border border-navy-700 hover:border-accent/60 transition-colors"
                >
                  <img src={videoApi.frameUrl(videoId, f.name)} alt={`Frame ${i + 1}`} loading="lazy" className="w-full h-24 object-cover" />
                  <span className="absolute bottom-1 right-1 px-1 rounded bg-navy-950/80 text-[9px] text-white tabular-nums">
                    {fmtTimestamp(f.timestamp_s)}
                  </span>
                </button>
              ))}
            </div>
          ) : <Empty icon="layers" text="No keyframes saved. Re-analyse the video to generate frame thumbnails." />
        ) : tab === 'objects' ? (
          vision && vision.detected_objects.length > 0 ? (
            <RowList icon="search" tone="text-emerald-300" rows={vision.detected_objects.map((o) => ({
              main: o.label, ts: o.timestamp_s, conf: o.confidence,
              onClick: () => setDetail({ kind: 'object', title: o.label, timestamp_s: o.timestamp_s, confidence: o.confidence, bbox: o.bbox }),
            }))} />
          ) : <Empty icon="search" text="No objects detected. Object detection needs the ultralytics package." />
        ) : tab === 'ocr' ? (
          vision && vision.ocr_text_blocks.length > 0 ? (
            <RowList icon="text" tone="text-amber-300" rows={vision.ocr_text_blocks.map((o) => ({
              main: o.text, ts: o.timestamp_s, conf: o.confidence,
              onClick: () => setDetail({ kind: 'ocr', title: o.text, timestamp_s: o.timestamp_s, confidence: o.confidence, bbox: o.bbox }),
            }))} />
          ) : <Empty icon="text" text="No on-screen text found. OCR needs the easyocr package." />
        ) : tab === 'visual' ? (
          vision && vision.frame_captions.length > 0 ? (
            <RowList icon="eye" tone="text-sky-300" rows={vision.frame_captions.map((c) => ({
              main: c.caption, ts: c.timestamp_s,
              onClick: () => setDetail({ kind: 'visual', title: c.caption, timestamp_s: c.timestamp_s }),
            }))} />
          ) : <Empty icon="eye" text="No scene captions. Captioning needs the transformers package." />
        ) : tab === 'graphs' ? (
          vision && vision.graph_detections.length > 0 ? (
            <RowList icon="chart" tone="text-violet-300" rows={vision.graph_detections.map((g) => ({
              main: g.description || `${g.chart_type} chart`, ts: g.timestamp_s, conf: g.confidence,
              onClick: () => setDetail({
                kind: 'graph',
                title: g.description || `${g.chart_type} chart`,
                subtitle: `Chart type: ${g.chart_type}`,
                timestamp_s: g.timestamp_s,
                confidence: g.confidence,
                bbox: graphBBox(g.bounding_box),
              }),
            }))} />
          ) : <Empty icon="chart" text="No charts or graphs detected in any frame." />
        ) : (
          timeline.length > 0 ? <Timeline events={timeline} onSelect={setDetail} /> : <Empty icon="clock" text="No timeline events yet." />
        )}
      </div>

      {detail && videoId && (
        <DetailModal videoId={videoId} frames={frames} item={detail} onClose={() => setDetail(null)} />
      )}
    </div>
  )
}

function RowList({ rows, icon, tone }: { rows: Row[]; icon: IconName; tone: string }) {
  return (
    <div className="space-y-1.5">
      {rows.map((r, i) => (
        <button
          key={i}
          onClick={r.onClick}
          className="w-full flex items-center gap-2.5 rounded-lg bg-navy-700/50 border border-navy-700 px-2.5 py-2 text-left hover:border-accent/50 hover:bg-navy-700 transition-colors"
        >
          <Icon name={icon} size={14} className={tone} />
          <span className="flex-1 min-w-0 truncate text-sm text-navy-100" title={r.main}>{r.main}</span>
          <span className="text-[10px] tabular-nums text-navy-500">{fmtTimestamp(r.ts)}</span>
          {r.conf != null && <span className={`text-[10px] tabular-nums font-medium ${tone}`}>{Math.round(r.conf * 100)}%</span>}
          <Icon name="chevronRight" size={13} className="text-navy-500" />
        </button>
      ))}
    </div>
  )
}

const KIND_ICON: Record<DetailItem['kind'], { icon: IconName; tone: string }> = {
  frame: { icon: 'layers', tone: 'text-sky-300' },
  object: { icon: 'search', tone: 'text-emerald-300' },
  ocr: { icon: 'text', tone: 'text-amber-300' },
  visual: { icon: 'eye', tone: 'text-sky-300' },
  graph: { icon: 'chart', tone: 'text-violet-300' },
}

function Timeline({ events, onSelect }: { events: DetailItem[]; onSelect: (d: DetailItem) => void }) {
  return (
    <ol className="relative pl-4">
      <span className="absolute left-[7px] top-1 bottom-1 w-px bg-navy-700" />
      {events.map((e, i) => {
        const m = KIND_ICON[e.kind]
        return (
          <li key={i} className="relative mb-2">
            <span className={`absolute -left-4 top-2 grid place-items-center w-3.5 h-3.5 rounded-full bg-navy-800 ring-2 ring-navy-700 ${m.tone}`}>
              <span className="w-1.5 h-1.5 rounded-full bg-current" />
            </span>
            <button
              onClick={() => onSelect(e)}
              className="w-full text-left flex items-baseline gap-2 rounded-lg px-2 py-1.5 hover:bg-navy-700 transition-colors"
            >
              <span className="text-[11px] tabular-nums text-navy-400 shrink-0">{fmtTimestamp(e.timestamp_s)}</span>
              <span className="text-sm text-navy-100 line-clamp-2">{e.title}</span>
            </button>
          </li>
        )
      })}
    </ol>
  )
}

function Empty({ icon, text }: { icon: IconName; text: string }) {
  return (
    <div className="h-full flex flex-col items-center justify-center text-center gap-2 px-4 text-navy-500">
      <Icon name={icon} size={26} className="opacity-40" />
      <p className="text-xs leading-relaxed">{text}</p>
    </div>
  )
}
