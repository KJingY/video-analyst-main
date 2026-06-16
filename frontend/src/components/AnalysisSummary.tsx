import { useState } from 'react'
import type { AnalysisResults } from '@/types'
import { useUIStore } from '@/store/uiStore'
import { Icon } from './ui/icons'
import type { IconName } from './ui/icons'

interface Props {
  results: AnalysisResults
}

export function AnalysisSummary({ results }: Props) {
  const setInsightsTab = useUIStore((s) => s.setInsightsTab)
  const toggleInsights = useUIStore((s) => s.toggleInsights)
  const insightsOpen = useUIStore((s) => s.insightsOpen)
  const [expanded, setExpanded] = useState(false)

  const tx = results.results.transcription
  const vision = results.results.vision

  const summaryText = tx?.summary || ''
  const fullText = tx?.text || ''
  const lang = tx?.language?.toUpperCase() ?? ''
  const objectCount = vision?.detected_objects.length ?? 0
  const ocrCount = vision?.ocr_text_blocks.length ?? 0
  const graphCount = vision?.graph_detections.length ?? 0

  if (!tx && !vision) return null

  const openTab = (tab: Parameters<typeof setInsightsTab>[0]) => {
    if (!insightsOpen) toggleInsights()
    setInsightsTab(tab)
  }

  return (
    <div className="shrink-0 border-b border-navy-700 bg-navy-800/20 px-5 py-3 animate-fade-in">
      {/* Compact tiles */}
      <div className="flex items-center gap-2 flex-wrap">
        {/* Transcript tile */}
        <Tile
          icon="mic"
          label={fullText ? `Transcript${lang ? ` · ${lang}` : ''}` : 'No speech'}
          tone={fullText ? 'text-emerald-300' : 'text-navy-500'}
          active={!!fullText}
        />

        {/* Objects tile — clickable to open Objects tab */}
        {vision && (
          <button onClick={() => openTab('objects')}>
            <Tile
              icon="search"
              label={`${objectCount} Object${objectCount !== 1 ? 's' : ''}`}
              tone={objectCount > 0 ? 'text-sky-300' : 'text-navy-500'}
              active={objectCount > 0}
              clickable
            />
          </button>
        )}

        {/* OCR tile */}
        {vision && (
          <button onClick={() => openTab('ocr')}>
            <Tile
              icon="text"
              label={`${ocrCount} Text block${ocrCount !== 1 ? 's' : ''}`}
              tone={ocrCount > 0 ? 'text-amber-300' : 'text-navy-500'}
              active={ocrCount > 0}
              clickable
            />
          </button>
        )}

        {/* Graphs tile */}
        {vision && (
          <button onClick={() => openTab('graphs')}>
            <Tile
              icon="chart"
              label={`${graphCount} Graph${graphCount !== 1 ? 's' : ''}`}
              tone={graphCount > 0 ? 'text-violet-300' : 'text-navy-500'}
              active={graphCount > 0}
              clickable
            />
          </button>
        )}
      </div>

      {/* Collapsible summary */}
      {summaryText && (
        <div className="mt-2.5">
          <p className={`text-xs text-navy-300 leading-relaxed ${expanded ? '' : 'line-clamp-2'}`}>
            {summaryText}
          </p>
          <button
            onClick={() => setExpanded((v) => !v)}
            className="mt-1 text-[11px] text-accent hover:text-accent-hover transition-colors"
          >
            {expanded ? '↑ Show less' : '↓ Read more'}
          </button>
        </div>
      )}
    </div>
  )
}

function Tile({
  icon, label, tone, active, clickable,
}: {
  icon: IconName
  label: string
  tone: string
  active: boolean
  clickable?: boolean
}) {
  return (
    <span
      className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-[11px] font-medium border transition-colors ${
        active
          ? `bg-navy-700/60 border-navy-600 ${tone} ${clickable ? 'hover:border-navy-500 hover:bg-navy-700 cursor-pointer' : ''}`
          : 'bg-navy-800/40 border-navy-700/50 text-navy-600'
      }`}
    >
      <Icon name={icon} size={12} />
      {label}
    </span>
  )
}
