import { useEffect, useRef, useState, KeyboardEvent } from 'react'
import { useChatStore } from '@/store/chatStore'
import { useVideoStore } from '@/store/videoStore'
import { MessageBubble, StreamingBubble } from './MessageBubble'
import { ClarificationDialog } from './ClarificationDialog'
import { Icon } from './ui/icons'

interface Props {
  sessionId: string
}

const SUGGESTIONS = [
  { label: 'Summarise', prompt: 'Give me a concise summary of this video.' },
  { label: 'Objects', prompt: 'What objects and people appear in this video?' },
  { label: 'Extract text', prompt: 'What text appears on screen in this video?' },
  { label: 'Create PDF', prompt: 'Generate a PDF report for this video.' },
  { label: 'Make PPT', prompt: 'Create a PowerPoint presentation for this video.' },
  { label: 'Timeline', prompt: 'Create a timeline of key events in this video.' },
]

export function ChatPanel({ sessionId }: Props) {
  const loadMessages = useChatStore((s) => s.loadMessages)
  const messages = useChatStore((s) => s.messages[sessionId]) ?? []
  const sendMessage = useChatStore((s) => s.sendMessage)
  const streaming = useChatStore((s) => s.streaming)
  const pendingClarification = useChatStore((s) => s.pendingClarification)
  const error = useChatStore((s) => s.error)
  const clearError = useChatStore((s) => s.clearError)
  const activeVideoId = useVideoStore((s) => s.activeVideoId)

  const [input, setInput] = useState('')
  const bottomRef = useRef<HTMLDivElement>(null)
  const textareaRef = useRef<HTMLTextAreaElement>(null)

  useEffect(() => { loadMessages(sessionId) }, [sessionId])  // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [messages.length, streaming.streamingContent, streaming.isStreaming])

  const grow = () => {
    const el = textareaRef.current
    if (!el) return
    el.style.height = 'auto'
    el.style.height = `${Math.min(el.scrollHeight, 180)}px`
  }

  const handleSend = async (text?: string) => {
    const value = (text ?? input).trim()
    if (!value || streaming.isStreaming) return
    setInput('')
    if (textareaRef.current) textareaRef.current.style.height = 'auto'
    await sendMessage(sessionId, value, activeVideoId)
  }

  const handleKeyDown = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault()
      handleSend()
    }
  }

  const empty = messages.length === 0 && !streaming.isStreaming

  return (
    <div className="flex flex-col flex-1 min-h-0">
      {/* Message thread */}
      <div className="flex-1 overflow-y-auto px-5 py-4">
        {empty ? (
          <EmptyChatState onSend={handleSend} />
        ) : (
          <div>
            {messages.map((msg) => (
              <MessageBubble key={msg.id} message={msg} />
            ))}
            {streaming.isStreaming && (
              <StreamingBubble
                content={streaming.streamingContent}
                thinkingText={streaming.thinkingText}
                activeTools={streaming.activeTools}
                agent={streaming.agent}
                startedAt={streaming.startedAt}
              />
            )}
          </div>
        )}
        <div ref={bottomRef} />
      </div>

      {/* Clarification dialog */}
      {pendingClarification && pendingClarification.sessionId === sessionId && (
        <div className="px-5 pb-2">
          <ClarificationDialog event={pendingClarification.event} sessionId={sessionId} />
        </div>
      )}

      {/* Error banner */}
      {error && (
        <div className="mx-5 mb-2 px-3 py-2 rounded-xl bg-rose-900/30 border border-rose-700/40 text-rose-300 text-xs flex justify-between items-center">
          <span className="flex items-center gap-2">
            <Icon name="alert" size={13} /> {error}
          </span>
          <button onClick={clearError} className="btn-subtle p-1">
            <Icon name="x" size={13} />
          </button>
        </div>
      )}

      {/* Composer */}
      <div className="px-5 pb-4 pt-2 shrink-0 border-t border-navy-700/50">
        <div className="rounded-2xl border border-navy-700 bg-navy-800 focus-within:border-accent/50 transition-colors shadow-card">
          <textarea
            ref={textareaRef}
            value={input}
            onChange={(e) => { setInput(e.target.value); grow() }}
            onKeyDown={handleKeyDown}
            placeholder="Ask anything about this video…"
            rows={1}
            disabled={streaming.isStreaming}
            className="w-full resize-none bg-transparent px-4 pt-3.5 pb-1 text-sm text-white placeholder-navy-500 outline-none leading-relaxed max-h-44"
          />
          <div className="flex items-center justify-between px-3 pb-2.5 pt-1">
            <p className="text-[10px] text-navy-600">Enter to send · Shift+Enter for newline</p>
            <button
              onClick={() => handleSend()}
              disabled={!input.trim() || streaming.isStreaming}
              className="w-8 h-8 rounded-xl bg-accent text-navy-950 hover:bg-accent-hover transition-colors disabled:opacity-35 grid place-items-center"
              title="Send (Enter)"
            >
              <Icon name="send" size={15} />
            </button>
          </div>
        </div>

        {/* Suggestion chips — only when chat is empty */}
        {empty && (
          <div className="flex flex-wrap gap-1.5 mt-3 justify-center">
            {SUGGESTIONS.map((s) => (
              <button
                key={s.label}
                onClick={() => handleSend(s.prompt)}
                className="chip bg-navy-700/60 border border-navy-600 text-navy-300 hover:text-white hover:bg-navy-700 hover:border-navy-500 transition-colors text-[11px]"
              >
                {s.label}
              </button>
            ))}
          </div>
        )}
      </div>
    </div>
  )
}

function EmptyChatState({ onSend }: { onSend: (text: string) => void }) {
  return (
    <div className="h-full min-h-[200px] flex flex-col items-center justify-center text-center gap-5 px-6 py-10">
      <span className="grid place-items-center w-14 h-14 rounded-2xl bg-accent/10 text-accent">
        <Icon name="sparkles" size={26} />
      </span>
      <div className="max-w-sm">
        <p className="text-base font-semibold text-white">Ask anything about this video</p>
        <p className="text-sm text-navy-400 mt-1.5 leading-relaxed">
          The AI uses the transcript, object detections, and visual analysis to answer your questions.
        </p>
      </div>
    </div>
  )
}
