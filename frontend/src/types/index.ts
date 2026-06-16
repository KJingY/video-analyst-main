// ── Domain types (mirror backend REST shapes) ─────────────────────────────────

export interface Session {
  id: string
  title: string
  video_id: string | null
  message_count: number
  created_at: string
  updated_at: string
}

export interface Message {
  id: string
  session_id: string
  role: 'user' | 'assistant' | 'system'
  content: string
  tools_called: string[]
  confidence: number | null
  was_clarification: boolean
  created_at: string
}

export interface Video {
  id: string
  filename: string
  absolute_path: string
  file_size_bytes: number
  duration_seconds: number | null
  width: number | null
  height: number | null
  fps: number | null
  codec: string | null
  mime_type: string
  analysis_status: 'pending' | 'in_progress' | 'completed' | 'failed' | 'unknown'
  uploaded_at: string
  analyzed_at: string | null
}

export interface AnalysisProgress {
  stage: string
  progress: number
  message: string
  status: string
}

export interface Report {
  id: string
  session_id: string | null
  video_id: string | null
  file_type: 'pdf' | 'pptx'
  filename: string
  title: string | null
  absolute_path: string
  file_size_bytes: number
  created_at: string
}

export interface BBox {
  x1: number
  y1: number
  x2: number
  y2: number
}

export interface AnalysisResults {
  video_id: string
  results: {
    transcription?: {
      text: string
      segments: Array<{ start: number; end: number; text: string }>
      summary: string
      speaker_turns: Array<{ speaker: string; start: number; end: number; text: string }>
      language: string
      language_probability: number
      duration_s: number
    }
    vision?: {
      frames_analyzed: number
      frames?: Array<{ name: string; timestamp_s: number }>
      detected_objects: Array<{ label: string; confidence: number; timestamp_s: number; bbox?: BBox }>
      frame_captions: Array<{ caption: string; timestamp_s: number }>
      ocr_text_blocks: Array<{ text: string; confidence: number; timestamp_s: number; bbox?: BBox }>
      graph_detections: Array<{ chart_type: string; confidence: number; timestamp_s: number; description?: string; bounding_box?: number[] }>
    }
  }
}

// ── SSE event types ───────────────────────────────────────────────────────────

export type SseEventType =
  | 'thinking'
  | 'chunk'
  | 'tool_start'
  | 'tool_done'
  | 'tool_fail'
  | 'clarification'
  | 'complete'
  | 'error'
  | 'done'
  | 'unknown'

export interface SseThinkingEvent {
  type: 'thinking'
  agent: string
  thought: string
  confidence: number
}

export interface SseChunkEvent {
  type: 'chunk'
  chunk: string
}

export interface SseToolStartEvent {
  type: 'tool_start'
  tool: string
  server: string
}

export interface SseToolDoneEvent {
  type: 'tool_done'
  tool: string
  server: string
  summary: string
}

export interface SseToolFailEvent {
  type: 'tool_fail'
  tool: string
  error: string
}

export interface SseClarificationEvent {
  type: 'clarification'
  clarification_id: string
  question: string
  options: string[]
  confidence: number
}

export interface SseCompleteEvent {
  type: 'complete'
  content: string
  confidence: number
  agent: string
  tools: string[]
  files: Array<{ type: string; path: string }>
}

export interface SseErrorEvent {
  type: 'error'
  message: string
  code: string
}

export interface SseDoneEvent {
  type: 'done'
  message_id: string
}

export type SseEvent =
  | SseThinkingEvent
  | SseChunkEvent
  | SseToolStartEvent
  | SseToolDoneEvent
  | SseToolFailEvent
  | SseClarificationEvent
  | SseCompleteEvent
  | SseErrorEvent
  | SseDoneEvent
  | { type: 'unknown' }

// ── Electron global ───────────────────────────────────────────────────────────

declare global {
  interface Window {
    electronAPI?: {
      openFile: () => Promise<string | null>
      openPath: (filePath: string) => Promise<void>
    }
  }
}
