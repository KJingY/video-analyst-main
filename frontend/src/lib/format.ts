import type { IconName } from '@/components/ui/icons'

export function fmtBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`
}

export function fmtDuration(secs?: number | null): string {
  if (!secs) return '—'
  const m = Math.floor(secs / 60)
  const s = Math.floor(secs % 60)
  return `${m}:${s.toString().padStart(2, '0')}`
}

export function fmtTimestamp(secs: number): string {
  const m = Math.floor(secs / 60)
  const s = Math.floor(secs % 60)
  return `${m}:${s.toString().padStart(2, '0')}`
}

export interface StatusMeta {
  label: string
  dot: string
  text: string
  chip: string
}

export function statusMeta(status: string): StatusMeta {
  switch (status) {
    case 'completed':
      return { label: 'Analysed', dot: 'bg-emerald-400', text: 'text-emerald-400', chip: 'bg-emerald-500/10 text-emerald-300' }
    case 'in_progress':
      return { label: 'Processing', dot: 'bg-amber-400 animate-pulse', text: 'text-amber-400', chip: 'bg-amber-500/10 text-amber-300' }
    case 'failed':
      return { label: 'Failed', dot: 'bg-rose-500', text: 'text-rose-400', chip: 'bg-rose-500/10 text-rose-300' }
    case 'pending':
      return { label: 'Pending', dot: 'bg-navy-400', text: 'text-navy-400', chip: 'bg-navy-600 text-navy-300' }
    default:
      return { label: 'Ready', dot: 'bg-navy-400', text: 'text-navy-400', chip: 'bg-navy-600 text-navy-300' }
  }
}

export interface AgentMeta {
  name: string
  icon: IconName
  color: string
}

// Infer which agent answered from the tools it called (messages don't persist
// the agent name, but the tool set is a reliable proxy).
export function agentForTools(tools: string[]): AgentMeta {
  const has = (kw: string) => tools.some((t) => t.toLowerCase().includes(kw))
  if (has('pdf') || has('pptx') || has('report'))
    return { name: 'Report Agent', icon: 'document', color: 'text-violet-300' }
  if (has('object') || has('caption') || has('ocr') || has('graph') || has('vision') || has('frame'))
    return { name: 'Vision Agent', icon: 'eye', color: 'text-sky-300' }
  if (has('transcri') || has('summar') || has('speaker') || has('audio'))
    return { name: 'Transcription Agent', icon: 'mic', color: 'text-emerald-300' }
  return { name: 'Orchestrator', icon: 'sparkles', color: 'text-accent' }
}

// Friendly display names for known MCP tool ids.
const TOOL_LABELS: Record<string, string> = {
  probe_video:          'Probing video',
  extract_audio:        'Audio extraction',
  transcribe_video:     'Transcribing',
  summarize_transcript: 'Summarising',
  extract_speakers:     'Speaker analysis',
  sample_keyframes:     'Sampling frames',
  detect_objects:       'Object detection',
  generate_captions:    'Scene captioning',
  extract_text_ocr:     'OCR text',
  detect_graphs:        'Graph detection',
  detect_layout:        'Layout analysis',
  generate_pdf:         'PDF report',
  generate_pptx:        'PowerPoint',
}

// Turn a raw MCP tool id into a friendly label.
export function prettyTool(tool: string): string {
  const base = tool.includes('.') ? tool.split('.').pop()! : tool
  return TOOL_LABELS[base] ?? base.replace(/_/g, ' ').replace(/\b\w/g, (c) => c.toUpperCase())
}
