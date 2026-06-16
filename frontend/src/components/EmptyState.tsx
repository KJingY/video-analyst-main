import { UploadDropzone } from './UploadDropzone'
import { Icon } from './ui/icons'
import type { IconName } from './ui/icons'

const CAPABILITIES: { icon: IconName; label: string; desc: string }[] = [
  { icon: 'mic', label: 'Transcript', desc: 'Speech-to-text with speaker detection' },
  { icon: 'eye', label: 'Visual AI', desc: 'Object detection & scene captioning' },
  { icon: 'text', label: 'OCR', desc: 'Extract on-screen text from every frame' },
  { icon: 'chart', label: 'Graphs', desc: 'Detect charts, tables, and diagrams' },
  { icon: 'document', label: 'PDF Report', desc: 'AI-written summary exported as PDF' },
  { icon: 'presentation', label: 'PowerPoint', desc: 'Auto-generated slide deck' },
]

export function EmptyState() {
  return (
    <div className="flex-1 h-full flex flex-col items-center justify-center p-8 animate-slide-up">
      <div className="max-w-lg w-full text-center">
        {/* Icon */}
        <span className="inline-grid place-items-center w-20 h-20 rounded-3xl bg-accent/10 text-accent mb-6 ring-1 ring-accent/20">
          <Icon name="video" size={36} />
        </span>

        {/* Headline */}
        <h1 className="text-2xl font-semibold text-white tracking-tight">
          Upload a video to begin
        </h1>
        <p className="text-sm text-navy-400 mt-2 leading-relaxed max-w-sm mx-auto">
          A fully local AI pipeline — your footage never leaves your machine.
        </p>

        {/* Drop zone */}
        <div className="mt-8 max-w-sm mx-auto">
          <UploadDropzone onDone={() => {}} />
          <p className="text-[11px] text-navy-600 mt-2">Supports MP4 · MOV · AVI · MKV</p>
        </div>

        {/* Capabilities grid */}
        <div className="mt-10 grid grid-cols-3 gap-3 max-w-sm mx-auto">
          {CAPABILITIES.map((c) => (
            <div
              key={c.label}
              className="flex flex-col items-center gap-2 p-3 rounded-xl bg-navy-800/50 border border-navy-700/50 text-center"
            >
              <span className="grid place-items-center w-8 h-8 rounded-lg bg-navy-700 text-navy-300">
                <Icon name={c.icon} size={16} />
              </span>
              <div>
                <p className="text-[12px] font-medium text-navy-200">{c.label}</p>
                <p className="text-[10px] text-navy-500 leading-snug mt-0.5">{c.desc}</p>
              </div>
            </div>
          ))}
        </div>
      </div>
    </div>
  )
}
