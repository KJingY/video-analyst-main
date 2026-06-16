import { useState } from 'react'
import type { SseClarificationEvent } from '@/types'
import { useChatStore } from '@/store/chatStore'

interface Props {
  event: SseClarificationEvent
  sessionId: string
}

export function ClarificationDialog({ event, sessionId }: Props) {
  const respondClarification = useChatStore((s) => s.respondClarification)
  const dismiss = useChatStore((s) => s.dismissClarification)
  const [selected, setSelected] = useState<string | null>(null)
  const [freeText, setFreeText] = useState('')
  const [loading, setLoading] = useState(false)

  const handleSubmit = async () => {
    const choice = selected ?? ''
    if (!choice && !freeText.trim()) return
    setLoading(true)
    await respondClarification(sessionId, event.clarification_id, choice, freeText)
    setLoading(false)
  }

  return (
    <div className="mx-4 mb-3 p-4 rounded-xl border border-accent/40 bg-accent-dim/30 text-sm">
      <p className="font-medium text-white mb-3">{event.question}</p>
      <div className="space-y-2 mb-3">
        {event.options.map((opt) => (
          <button
            key={opt}
            onClick={() => setSelected(opt)}
            className={`w-full text-left px-3 py-2 rounded-lg border transition-colors text-xs ${
              selected === opt
                ? 'border-accent bg-accent text-white'
                : 'border-navy-600 text-navy-300 hover:border-accent hover:text-accent'
            }`}
          >
            {opt}
          </button>
        ))}
      </div>

      <div className="flex items-center gap-2 mt-1 mb-3">
        <span className="text-navy-500 text-xs">or type:</span>
        <input
          type="text"
          value={freeText}
          onChange={(e) => { setFreeText(e.target.value); setSelected(null) }}
          placeholder="Custom instruction…"
          className="flex-1 bg-navy-700 border border-navy-600 rounded px-2 py-1 text-xs text-white placeholder-navy-500 outline-none focus:border-accent"
        />
      </div>

      <div className="flex gap-2 justify-end">
        <button
          onClick={dismiss}
          className="px-3 py-1 rounded text-xs text-navy-400 hover:text-white transition-colors"
        >
          Cancel
        </button>
        <button
          onClick={handleSubmit}
          disabled={loading || (!selected && !freeText.trim())}
          className="px-4 py-1 rounded bg-accent text-white text-xs hover:bg-accent-hover transition-colors disabled:opacity-40"
        >
          {loading ? 'Sending…' : 'Confirm'}
        </button>
      </div>
    </div>
  )
}
