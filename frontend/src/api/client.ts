/**
 * API client — dual transport:
 *
 *   Tauri window  →  invoke() / listen()  →  Rust  →  gRPC  →  Python :50051
 *   Browser dev   →  fetch / SSE          →  HTTP          →  Python :8080
 *
 * Transport is selected automatically by checking __TAURI_INTERNALS__.
 * All endpoints return the same TypeScript types regardless of transport.
 */

import { invoke } from '@tauri-apps/api/core'
import { listen } from '@tauri-apps/api/event'
import type {
  AnalysisProgress,
  AnalysisResults,
  Message,
  Report,
  Session,
  SseEvent,
  Video,
} from '@/types'

// ── Transport detection ───────────────────────────────────────────────────────

const IS_TAURI =
  typeof window !== 'undefined' && '__TAURI_INTERNALS__' in window

/** Base URL for the Python HTTP server (used in browser dev + file serving). */
const HTTP_BASE = IS_TAURI ? 'http://127.0.0.1:8080' : ''

// ── HTTP helpers (browser dev + static file endpoints) ───────────────────────

async function req<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${HTTP_BASE}${path}`, {
    headers: { 'Content-Type': 'application/json', ...init?.headers },
    ...init,
  })
  if (!res.ok) {
    const text = await res.text().catch(() => res.statusText)
    throw new Error(`${res.status} ${text}`)
  }
  return res.json() as Promise<T>
}

async function* postSSE(path: string, body: unknown): AsyncGenerator<SseEvent> {
  const res = await fetch(`${HTTP_BASE}${path}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  })
  if (!res.ok || !res.body) throw new Error(`SSE failed: ${res.status}`)

  const reader = res.body.getReader()
  const dec = new TextDecoder()
  let buf = ''

  while (true) {
    const { done, value } = await reader.read()
    if (done) break
    buf += dec.decode(value, { stream: true })
    const parts = buf.split('\n\n')
    buf = parts.pop() ?? ''
    for (const part of parts) {
      const line = part.split('\n').find((l) => l.startsWith('data: '))
      if (line) {
        try { yield JSON.parse(line.slice(6)) as SseEvent } catch { /* skip */ }
      }
    }
  }
}

async function* getSSE(path: string): AsyncGenerator<AnalysisProgress> {
  const res = await fetch(`${HTTP_BASE}${path}`)
  if (!res.ok || !res.body) throw new Error(`SSE failed: ${res.status}`)

  const reader = res.body.getReader()
  const dec = new TextDecoder()
  let buf = ''

  while (true) {
    const { done, value } = await reader.read()
    if (done) break
    buf += dec.decode(value, { stream: true })
    const parts = buf.split('\n\n')
    buf = parts.pop() ?? ''
    for (const part of parts) {
      const line = part.split('\n').find((l) => l.startsWith('data: '))
      if (line) {
        try { yield JSON.parse(line.slice(6)) as AnalysisProgress } catch { /* skip */ }
      }
    }
  }
}

// ── Tauri stream helper ───────────────────────────────────────────────────────
//
// Converts Tauri events emitted by Rust streaming commands into an async
// generator that the existing store code can consume identically to SSE.
//
// Protocol:
//   Rust emits  `{ ...payload }` events until the stream ends, then emits
//   `{ "__stream_end__": true }` as a sentinel. The sentinel is NOT yielded.

async function* tauriStream<T>(
  eventName: string,
  startStream: () => Promise<void>,
): AsyncGenerator<T> {
  const queue: T[] = []
  let wakeUp: (() => void) | null = null
  let ended = false

  const unlisten = await listen<T>(eventName, ({ payload }) => {
    if ((payload as Record<string, unknown>).__stream_end__) {
      ended = true
    } else {
      queue.push(payload)
    }
    wakeUp?.()
    wakeUp = null
  })

  try {
    await startStream()

    while (true) {
      while (queue.length > 0) yield queue.shift()!
      if (ended) break
      await new Promise<void>((r) => { wakeUp = r })
      while (queue.length > 0) yield queue.shift()!
      if (ended) break
    }
  } finally {
    unlisten()
  }
}

// ── Sessions ──────────────────────────────────────────────────────────────────

export const sessions = {
  create: (title: string, videoId?: string): Promise<Session> =>
    IS_TAURI
      ? invoke('grpc_create_session', { title, videoId })
      : req<Session>('/api/sessions', {
          method: 'POST',
          body: JSON.stringify({ title, video_id: videoId }),
        }),

  list: (page = 1, pageSize = 50): Promise<{ sessions: Session[]; total: number }> =>
    IS_TAURI
      ? invoke('grpc_list_sessions', { page, pageSize })
      : req(`/api/sessions?page=${page}&page_size=${pageSize}`),

  get: (id: string): Promise<Session> =>
    IS_TAURI
      ? invoke('grpc_get_session', { id })
      : req(`/api/sessions/${id}`),

  rename: (id: string, title: string): Promise<Session> =>
    IS_TAURI
      ? invoke('grpc_rename_session', { id, title })
      : req(`/api/sessions/${id}`, {
          method: 'PATCH',
          body: JSON.stringify({ title }),
        }),

  delete: (id: string): Promise<{ success: boolean }> =>
    IS_TAURI
      ? invoke('grpc_delete_session', { id })
      : req(`/api/sessions/${id}`, { method: 'DELETE' }),

  messages: (id: string, page = 1, pageSize = 100): Promise<{ messages: Message[]; total: number }> =>
    IS_TAURI
      ? invoke('grpc_get_chat_history', { sessionId: id, page, pageSize })
      : req(`/api/sessions/${id}/messages?page=${page}&page_size=${pageSize}`),

  // Reports still fetched via HTTP (not in gRPC proto scope)
  reports: (id: string): Promise<{ reports: Report[] }> =>
    req(`/api/sessions/${id}/reports`),

  sendMessage: (
    sessionId: string,
    content: string,
    videoId?: string | null,
  ): AsyncGenerator<SseEvent> => {
    if (IS_TAURI) {
      const streamId = crypto.randomUUID()
      return tauriStream<SseEvent>(
        `grpc-stream-${streamId}`,
        () => invoke('grpc_send_message', { sessionId, content, videoId, streamId }),
      )
    }
    return postSSE(`/api/sessions/${sessionId}/messages`, { content, video_id: videoId })
  },

  respondClarification: (
    sessionId: string,
    clarificationId: string,
    chosenOption: string,
    freeText?: string,
  ): AsyncGenerator<SseEvent> => {
    if (IS_TAURI) {
      const streamId = crypto.randomUUID()
      return tauriStream<SseEvent>(
        `grpc-stream-${streamId}`,
        () =>
          invoke('grpc_respond_clarification', {
            sessionId,
            clarificationId,
            chosenOption,
            freeText,
            streamId,
          }),
      )
    }
    return postSSE(`/api/sessions/${sessionId}/clarifications`, {
      clarification_id: clarificationId,
      chosen_option: chosenOption,
      free_text: freeText ?? '',
    })
  },
}

// ── Videos ────────────────────────────────────────────────────────────────────

export const videos = {
  /**
   * Upload a video file.
   *
   * In Tauri mode: reads `file.path` (exposed by WebView2 for local files)
   * and streams directly to the Python gRPC server via the Rust layer.
   * In browser dev mode: falls back to multipart HTTP upload.
   */
  upload: async (file: File): Promise<Video> => {
    if (IS_TAURI) {
      // Tauri's WebView2 exposes the absolute path on File objects
      const filePath = (file as File & { path?: string }).path
      if (!filePath) {
        throw new Error(
          'File.path unavailable — use the file picker dialog or drag a file from Explorer.',
        )
      }
      return invoke<Video>('grpc_upload_video', {
        filePath,
        mimeType: file.type || 'video/mp4',
      })
    }
    const form = new FormData()
    form.append('file', file, file.name)
    const res = await fetch(`${HTTP_BASE}/api/videos/upload`, {
      method: 'POST',
      body: form,
    })
    if (!res.ok) {
      const text = await res.text().catch(() => res.statusText)
      throw new Error(`${res.status} ${text}`)
    }
    return res.json() as Promise<Video>
  },

  // Register by path — HTTP only (server-side file copy, same machine)
  register: (filePath: string, mimeType = 'video/mp4'): Promise<Video> =>
    req<Video>('/api/videos/register', {
      method: 'POST',
      body: JSON.stringify({ file_path: filePath, mime_type: mimeType }),
    }),

  list: (page = 1, pageSize = 20): Promise<{ videos: Video[]; total: number }> =>
    IS_TAURI
      ? invoke('grpc_list_videos', { page, pageSize })
      : req(`/api/videos?page=${page}&page_size=${pageSize}`),

  get: (id: string): Promise<Video> =>
    IS_TAURI
      ? invoke('grpc_get_video', { id })
      : req(`/api/videos/${id}`),

  delete: (id: string): Promise<{ success: boolean }> =>
    IS_TAURI
      ? invoke('grpc_delete_video', { id })
      : req(`/api/videos/${id}`, { method: 'DELETE' }),

  startAnalysis: (id: string, forceRerun = false): Promise<{ analysis_id: string; was_cached: boolean }> =>
    IS_TAURI
      ? invoke('grpc_start_analysis', { id, forceRerun })
      : req(`/api/videos/${id}/analysis`, {
          method: 'POST',
          body: JSON.stringify({ force_rerun: forceRerun }),
        }),

  watchProgress: (videoId: string, analysisId: string): AsyncGenerator<AnalysisProgress> => {
    if (IS_TAURI) {
      const streamId = crypto.randomUUID()
      return tauriStream<AnalysisProgress>(
        `grpc-progress-${streamId}`,
        () => invoke('grpc_watch_progress', { videoId, analysisId, streamId }),
      )
    }
    return getSSE(`/api/videos/${videoId}/analysis/${analysisId}/progress`)
  },

  // Analysis results and frames stay on HTTP — the gRPC proto returns only status,
  // and frame URLs must be resolvable as <img src> in the WebView.
  getResults: (id: string): Promise<AnalysisResults> =>
    req(`/api/videos/${id}/results`),

  frameUrl: (videoId: string, name: string): string =>
    `${HTTP_BASE}/api/videos/${videoId}/frames/${encodeURIComponent(name)}`,

  reports: (id: string): Promise<{ reports: Report[] }> =>
    req(`/api/videos/${id}/reports`),
}

// ── Files ─────────────────────────────────────────────────────────────────────

export const files = {
  downloadUrl: (fileId: string): string => `${HTTP_BASE}/api/files/${fileId}`,
}

// ── Health ────────────────────────────────────────────────────────────────────

export const health = {
  check: (): Promise<{ status: string }> => req('/health'),
}
