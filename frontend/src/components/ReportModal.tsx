import { useState } from 'react'
import { useUIStore } from '@/store/uiStore'
import { useVideoStore } from '@/store/videoStore'
import { useSessionStore } from '@/store/sessionStore'
import { useChatStore } from '@/store/chatStore'
import { Icon } from './ui/icons'

type Format = 'pdf' | 'pptx'

const SECTIONS = [
  { key: 'summary', label: 'Transcript Summary' },
  { key: 'visual', label: 'Visual Analysis' },
  { key: 'ocr', label: 'OCR Results' },
  { key: 'graph', label: 'Graph Analysis' },
] as const

export function ReportModal() {
  const { open, videoId } = useUIStore((s) => s.reportModal)
  const close = useUIStore((s) => s.closeReportModal)
  const pushToast = useUIStore((s) => s.pushToast)

  const video = useVideoStore((s) => s.videos.find((v) => v.id === videoId))
  const activeSessionId = useSessionStore((s) => s.activeSessionId)
  const createSession = useSessionStore((s) => s.createSession)
  const sendMessage = useChatStore((s) => s.sendMessage)

  const [format, setFormat] = useState<Format>('pdf')
  const [selected, setSelected] = useState<Record<string, boolean>>({ summary: true, visual: true, ocr: true, graph: true })
  const [submitting, setSubmitting] = useState(false)

  if (!open || !video) return null

  const toggle = (k: string) => setSelected((s) => ({ ...s, [k]: !s[k] }))

  const generate = async () => {
    setSubmitting(true)
    try {
      let sid = activeSessionId
      if (!sid) sid = (await createSession(`Chat – ${video.filename}`, video.id)).id

      const parts = SECTIONS.filter((s) => selected[s.key]).map((s) => s.label.toLowerCase())
      const prompt = `Generate a ${format.toUpperCase()} report for this video including: ${parts.join(', ')}.`
      close()
      pushToast('info', `Generating ${format.toUpperCase()} report…`)
      await sendMessage(sid, prompt, video.id)
      pushToast('success', `${format.toUpperCase()} report ready — see Reports in the workspace.`)
    } catch {
      pushToast('error', 'Report generation failed.')
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <div className="fixed inset-0 z-40 grid place-items-center bg-navy-950/70 backdrop-blur-sm animate-fade-in" onClick={close}>
      <div className="card w-[440px] max-w-[92vw] shadow-raised p-5" onClick={(e) => e.stopPropagation()}>
        <div className="flex items-center justify-between mb-4">
          <h2 className="text-base font-semibold text-white flex items-center gap-2">
            <Icon name="document" size={18} className="text-accent" /> Generate Report
          </h2>
          <button onClick={close} className="btn-subtle p-1"><Icon name="x" size={16} /></button>
        </div>

        <p className="text-xs text-navy-400 mb-1">Report title</p>
        <div className="rounded-lg bg-navy-700/60 border border-navy-700 px-3 py-2 text-sm text-navy-100 mb-4 truncate">
          {video.filename.replace(/\.[^.]+$/, '')} — Analysis Report
        </div>

        {/* Format toggle */}
        <div className="flex gap-2 mb-4">
          {(['pdf', 'pptx'] as Format[]).map((f) => (
            <button
              key={f}
              onClick={() => setFormat(f)}
              className={`flex-1 btn py-2 border ${format === f ? 'border-accent/50 bg-accent-dim text-accent' : 'border-navy-600 text-navy-300 hover:text-white'}`}
            >
              <Icon name={f === 'pdf' ? 'document' : 'presentation'} size={15} />
              {f.toUpperCase()}
            </button>
          ))}
        </div>

        <p className="text-xs text-navy-400 mb-2">Included sections</p>
        <div className="space-y-1.5 mb-5">
          {SECTIONS.map((s) => (
            <button
              key={s.key}
              onClick={() => toggle(s.key)}
              className="w-full flex items-center gap-2.5 rounded-lg px-3 py-2 text-sm text-navy-100 hover:bg-navy-700 transition-colors"
            >
              <span className={`grid place-items-center w-4 h-4 rounded border ${selected[s.key] ? 'bg-accent border-accent text-navy-950' : 'border-navy-500'}`}>
                {selected[s.key] && <Icon name="check" size={11} />}
              </span>
              {s.label}
            </button>
          ))}
        </div>

        <div className="flex justify-end gap-2">
          <button onClick={close} className="btn-ghost">Cancel</button>
          <button onClick={generate} disabled={submitting} className="btn-accent">
            <Icon name="sparkles" size={15} /> {submitting ? 'Generating…' : 'Generate'}
          </button>
        </div>
      </div>
    </div>
  )
}
