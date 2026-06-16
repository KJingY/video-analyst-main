import { useState } from 'react'
import type { Video } from '@/types'
import { useVideoStore } from '@/store/videoStore'
import { useUIStore } from '@/store/uiStore'
import { fmtBytes, fmtDuration, statusMeta } from '@/lib/format'
import { Icon } from './ui/icons'

interface Props {
  video: Video
}

export function VideoHeaderCard({ video }: Props) {
  const startAnalysis = useVideoStore((s) => s.startAnalysis)
  const results = useVideoStore((s) => s.results[video.id])
  const openReportModal = useUIStore((s) => s.openReportModal)
  const toggleInsights = useUIStore((s) => s.toggleInsights)
  const insightsOpen = useUIStore((s) => s.insightsOpen)
  const pushToast = useUIStore((s) => s.pushToast)
  const [starting, setStarting] = useState(false)

  const st = statusMeta(video.analysis_status)
  const busy = video.analysis_status === 'in_progress'
  const done = video.analysis_status === 'completed'
  const hasTranscript = !!results?.results.transcription?.text

  const handleReanalyse = async () => {
    setStarting(true)
    try {
      await startAnalysis(video.id, true)
      pushToast('info', 'Analysis started')
    } finally {
      setStarting(false)
    }
  }

  const exportTranscript = () => {
    const tx = results?.results.transcription
    if (!tx?.text) return
    const lines = [
      `Transcript — ${video.filename}`,
      `Language: ${tx.language?.toUpperCase() ?? '—'}`,
      '',
      ...(tx.segments?.length
        ? tx.segments.map((s) => `[${fmtDuration(s.start)}] ${s.text}`)
        : [tx.text]),
    ]
    const blob = new Blob([lines.join('\n')], { type: 'text/plain' })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = `${video.filename.replace(/\.[^.]+$/, '')}-transcript.txt`
    a.click()
    URL.revokeObjectURL(url)
    pushToast('success', 'Transcript exported')
  }

  return (
    <div className="shrink-0 border-b border-navy-700 bg-navy-800/30 px-5 py-3 animate-fade-in">
      {/* Top row: icon + filename + status + actions */}
      <div className="flex items-center gap-2.5 min-w-0">
        <Icon name="video" size={14} className="text-navy-500 shrink-0" />
        <h1
          className="flex-1 min-w-0 truncate text-[15px] font-semibold text-white leading-snug"
          title={video.filename}
        >
          {video.filename}
        </h1>

        {/* Status badge */}
        <span className={`chip shrink-0 ${st.chip} !py-0.5`}>
          <span className={`w-1.5 h-1.5 rounded-full ${st.dot}`} />
          {st.label}
        </span>

        {/* Action toolbar */}
        <div className="flex items-center gap-1 shrink-0 ml-1">
          <button
            onClick={handleReanalyse}
            disabled={busy || starting}
            className="btn-accent !py-1 !px-2.5 !text-xs gap-1.5"
            title={done ? 'Re-analyse' : 'Run analysis'}
          >
            <Icon name="refresh" size={13} />
            {busy ? 'Analysing…' : done ? 'Re-analyse' : 'Analyse'}
          </button>

          <div className="w-px h-5 bg-navy-700 mx-0.5" />

          <button
            onClick={() => openReportModal(video.id)}
            disabled={!hasTranscript}
            className="btn-ghost !py-1 !px-2 !text-xs gap-1.5"
            title="Generate PDF"
          >
            <Icon name="document" size={13} /> PDF
          </button>
          <button
            onClick={() => openReportModal(video.id)}
            disabled={!hasTranscript}
            className="btn-ghost !py-1 !px-2 !text-xs gap-1.5"
            title="Generate PowerPoint"
          >
            <Icon name="presentation" size={13} /> PPT
          </button>
          <button
            onClick={exportTranscript}
            disabled={!hasTranscript}
            className="btn-ghost !py-1 !px-2 !text-xs gap-1.5"
            title="Export transcript as .txt"
          >
            <Icon name="download" size={13} /> Transcript
          </button>

          <div className="w-px h-5 bg-navy-700 mx-0.5" />

          <button
            onClick={toggleInsights}
            className={`btn-ghost !py-1 !px-2 !text-xs gap-1.5 ${insightsOpen ? '!text-accent !bg-accent-dim' : ''}`}
            title="Toggle insights panel"
          >
            <Icon name="panel" size={13} />
            Insights
          </button>
        </div>
      </div>

      {/* Second row: metadata pills */}
      <div className="flex items-center gap-3.5 mt-1.5 pl-5 text-xs text-navy-400 flex-wrap">
        {video.duration_seconds ? (
          <span className="flex items-center gap-1">
            <Icon name="clock" size={11} className="text-navy-600" />
            {fmtDuration(video.duration_seconds)}
          </span>
        ) : null}
        {video.width && video.height && (
          <span className="flex items-center gap-1">
            <Icon name="panel" size={11} className="text-navy-600" />
            {video.width}×{video.height}
          </span>
        )}
        {video.fps && (
          <span className="flex items-center gap-1">
            <Icon name="bolt" size={11} className="text-navy-600" />
            {video.fps.toFixed(0)} fps
          </span>
        )}
        {video.file_size_bytes ? (
          <span className="flex items-center gap-1">
            <Icon name="layers" size={11} className="text-navy-600" />
            {fmtBytes(video.file_size_bytes)}
          </span>
        ) : null}
      </div>
    </div>
  )
}
