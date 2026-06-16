/**
 * MessageBubble — user and assistant message rendering.
 *
 * For assistant messages the rendered output:
 *  - Uses MarkdownRenderer for all markdown formatting (headings, bold, lists,
 *    tables, code blocks, etc.)
 *  - Detects transcript-heavy responses and makes them collapsible
 *  - Detects file paths (PDF/PPTX) and renders them as ReportCards
 *  - Shows a collapsible tool list and a styled AgentHeader
 *
 * Streaming responses intentionally use plain-text rendering to avoid
 * parsing artifacts from incomplete markdown mid-stream.
 */
import { useState } from 'react'
import type { Message } from '@/types'
import { agentForTools, prettyTool } from '@/lib/format'
import { MarkdownRenderer } from './ui/MarkdownRenderer'
import { Icon } from './ui/icons'
import type { IconName } from './ui/icons'

// ── Helpers ───────────────────────────────────────────────────────────────────

/** Match Windows or Unix absolute paths ending in .pdf / .pptx */
const REPORT_PATH_RE =
  /(?:[A-Za-z]:\\(?:[^"\n\r<>|*?\\]+\\)*[^"\n\r<>|*? \\]+\.(?:pdf|pptx))|(?:\/(?:[^"\n\r<>|*? /]+\/)*[^"\n\r<>|*? /]+\.(?:pdf|pptx))/gi

function extractReportPaths(content: string): string[] {
  return [...content.matchAll(REPORT_PATH_RE)].map((m) => m[0])
}

/** True when the response is primarily a transcript (many timestamps, or
 *  transcription tools were called, AND the message is long enough to warrant
 *  collapsing). */
function isTranscriptResponse(tools: string[], content: string): boolean {
  const hasTool = tools.some(
    (t) => t.includes('transcribe_video') || t.includes('extract_speakers')
  )
  const timestampCount = (content.match(/\[\d{1,2}:\d{2}\]/g) ?? []).length
  return (hasTool || timestampCount >= 4) && content.length > 500
}

/** True when report generation tools were used. */
function isReportResponse(tools: string[]): boolean {
  return tools.some((t) => t.includes('generate_pdf') || t.includes('generate_pptx'))
}

// ── User bubble ───────────────────────────────────────────────────────────────

function UserBubble({ content }: { content: string }) {
  return (
    <div className="flex justify-end mb-6 animate-fade-in">
      <div className="max-w-[72%] px-4 py-3 rounded-2xl rounded-br-sm bg-accent text-navy-950 text-[14px] leading-[1.65] whitespace-pre-wrap break-words shadow-card">
        {content}
      </div>
    </div>
  )
}

// ── Agent header ──────────────────────────────────────────────────────────────

export function AgentHeader({
  name,
  icon,
  color,
  confidence,
  elapsed,
  live,
}: {
  name: string
  icon: IconName
  color: string
  confidence?: number | null
  elapsed?: string | null
  live?: boolean
}) {
  return (
    <div className="flex items-center gap-2.5 mb-2 px-0.5">
      <span className={`inline-flex items-center gap-1.5 text-[12px] font-semibold ${color}`}>
        <Icon name={icon} size={14} />
        {name}
      </span>

      {live && (
        <span className="inline-flex items-center gap-1 text-[10px] text-emerald-400 font-medium">
          <span className="w-1.5 h-1.5 rounded-full bg-emerald-400 animate-pulse" />
          Generating
        </span>
      )}

      {confidence != null && (
        <span className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded-full bg-navy-700/60 text-[10px] text-navy-400 font-medium">
          {confidence}%
        </span>
      )}

      {elapsed && !live && (
        <span className="text-[10px] text-navy-600">{elapsed}s</span>
      )}
    </div>
  )
}

// ── Tool list (collapsible) ───────────────────────────────────────────────────

function ToolList({ tools }: { tools: string[] }) {
  const [open, setOpen] = useState(false)

  return (
    <div className="mt-4 pt-3.5 border-t border-navy-700/50">
      <button
        onClick={() => setOpen((v) => !v)}
        className="flex items-center gap-1.5 text-[11px] text-navy-600 hover:text-navy-400 transition-colors"
      >
        <Icon name="bolt" size={11} />
        {tools.length} tool{tools.length !== 1 ? 's' : ''} used
        <Icon
          name="chevronRight"
          size={10}
          className={`transition-transform duration-200 ${open ? 'rotate-90' : ''}`}
        />
      </button>

      {open && (
        <div className="flex flex-wrap gap-1.5 mt-2.5">
          {tools.map((t) => (
            <span
              key={t}
              className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-[11px] bg-navy-700/50 border border-navy-700 text-navy-400"
            >
              <Icon name="check" size={10} className="text-emerald-500" />
              {prettyTool(t)}
            </span>
          ))}
        </div>
      )}
    </div>
  )
}

// ── Report card ───────────────────────────────────────────────────────────────

export function ReportCard({ path }: { path: string }) {
  const parts = path.split(/[/\\]/)
  const filename = parts.at(-1) ?? path
  const dir = parts.slice(0, -1).join(path.includes('\\') ? '\\' : '/')
  const isPdf = filename.toLowerCase().endsWith('.pdf')
  const inElectron = typeof window.electronAPI !== 'undefined'

  return (
    <div className="flex items-center gap-3.5 p-3.5 rounded-xl bg-navy-800/60 border border-navy-700 mt-3.5">
      {/* Icon */}
      <div
        className={`w-11 h-11 rounded-xl flex items-center justify-center shrink-0 ${
          isPdf ? 'bg-rose-500/15 text-rose-300' : 'bg-amber-500/15 text-amber-300'
        }`}
      >
        <Icon name={isPdf ? 'document' : 'presentation'} size={22} />
      </div>

      {/* Info */}
      <div className="flex-1 min-w-0">
        <p className="text-[13px] font-semibold text-white truncate">{filename}</p>
        <p className="text-[11px] text-navy-500 mt-0.5">Generated successfully</p>
      </div>

      {/* Actions — only available in Electron where file system access exists */}
      {inElectron && (
        <div className="flex items-center gap-1.5 shrink-0">
          <button
            onClick={() => window.electronAPI?.openPath(path)}
            className="btn-ghost !py-1 !px-2.5 !text-xs gap-1.5"
          >
            <Icon name="eye" size={12} /> Open
          </button>
          <button
            onClick={() => window.electronAPI?.openPath(dir)}
            className="btn-subtle !py-1 !px-2.5 !text-xs gap-1.5"
          >
            <Icon name="layers" size={12} /> Reveal
          </button>
        </div>
      )}
    </div>
  )
}

// ── Transcript section (collapsible for long transcript responses) ─────────────

function TranscriptSection({ content }: { content: string }) {
  const [expanded, setExpanded] = useState(false)
  // Show the first ~340 chars when collapsed; roughly 4–5 lines
  const preview = content.slice(0, 340).trimEnd()
  const hasMore = content.length > 340

  return (
    <div>
      <MarkdownRenderer content={expanded ? content : preview + (hasMore && !expanded ? '…' : '')} />

      {hasMore && (
        <button
          onClick={() => setExpanded((v) => !v)}
          className="mt-3 flex items-center gap-1.5 text-[12px] text-accent hover:text-accent-hover transition-colors font-medium"
        >
          <Icon
            name="chevronRight"
            size={13}
            className={`transition-transform duration-200 ${expanded ? 'rotate-90' : ''}`}
          />
          {expanded ? 'Collapse transcript' : 'Show full transcript'}
        </button>
      )}
    </div>
  )
}

// ── Assistant message card ────────────────────────────────────────────────────

function AIMessageCard({ message }: { message: Message }) {
  const agent = agentForTools(message.tools_called)
  const conf =
    message.confidence != null && message.confidence > 0
      ? Math.round(message.confidence * 100)
      : null
  const content = message.content
  const tools = message.tools_called

  const isTranscript = isTranscriptResponse(tools, content)
  const isReport = isReportResponse(tools)
  const reportPaths = isReport ? extractReportPaths(content) : []

  return (
    <div className="flex justify-start mb-6 animate-fade-in">
      <div className="w-full max-w-[88%]">
        <AgentHeader
          name={agent.name}
          icon={agent.icon}
          color={agent.color}
          confidence={conf}
        />

        <div className="px-5 py-4 rounded-2xl rounded-tl-sm bg-navy-800 border border-navy-700">
          {isTranscript ? (
            <TranscriptSection content={content} />
          ) : (
            <MarkdownRenderer content={content} />
          )}

          {/* Report file cards */}
          {reportPaths.map((p) => (
            <ReportCard key={p} path={p} />
          ))}

          {/* Tool list */}
          {tools.length > 0 && <ToolList tools={tools} />}
        </div>
      </div>
    </div>
  )
}

// ── Streaming bubble ──────────────────────────────────────────────────────────
// Plain-text rendering during streaming — avoids broken markdown artifacts
// from partial output. Switches to full MarkdownRenderer once finished.

export function StreamingBubble({
  content,
  thinkingText,
  activeTools,
  agent,
  startedAt,
}: {
  content: string
  thinkingText: string
  activeTools: string[]
  agent: string
  startedAt: number
}) {
  const meta = agentForTools(activeTools)
  const name = agent || meta.name
  const elapsed = startedAt ? ((Date.now() - startedAt) / 1000).toFixed(1) : null

  return (
    <div className="flex justify-start mb-6 animate-fade-in">
      <div className="w-full max-w-[88%]">
        <AgentHeader
          name={name}
          icon={meta.icon}
          color={meta.color}
          elapsed={elapsed}
          live
        />

        <div className="px-5 py-4 rounded-2xl rounded-tl-sm bg-navy-800 border border-navy-700">
          {/* Thinking text */}
          {thinkingText && (
            <p className="text-[12px] text-navy-500 italic mb-3 pb-3 border-b border-navy-700/40 leading-relaxed">
              {thinkingText}
            </p>
          )}

          {/* Active tool chips */}
          {activeTools.length > 0 && (
            <div className="flex flex-wrap gap-1.5 mb-3.5">
              {activeTools.map((t) => (
                <span
                  key={t}
                  className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-[11px] bg-amber-500/10 border border-amber-500/20 text-amber-300 animate-pulse"
                >
                  <Icon name="bolt" size={11} />
                  {prettyTool(t)}
                </span>
              ))}
            </div>
          )}

          {/* Streamed content — plain text to avoid partial-markdown glitches */}
          {content ? (
            <p className="text-[14px] leading-[1.75] text-navy-100 whitespace-pre-wrap break-words">
              {content}
            </p>
          ) : (
            <span className="inline-flex gap-1 py-0.5">
              <span className="w-1.5 h-1.5 rounded-full bg-navy-500 animate-bounce [animation-delay:0ms]" />
              <span className="w-1.5 h-1.5 rounded-full bg-navy-500 animate-bounce [animation-delay:150ms]" />
              <span className="w-1.5 h-1.5 rounded-full bg-navy-500 animate-bounce [animation-delay:300ms]" />
            </span>
          )}
        </div>
      </div>
    </div>
  )
}

// ── Public export ─────────────────────────────────────────────────────────────

export function MessageBubble({ message }: { message: Message }) {
  if (message.role === 'user') return <UserBubble content={message.content} />
  return <AIMessageCard message={message} />
}
