import { create } from 'zustand'
import type { Message, SseClarificationEvent } from '@/types'
import { sessions as api } from '@/api/client'

interface StreamingState {
  isStreaming: boolean
  streamingContent: string
  thinkingText: string
  activeTools: string[]
  agent: string
  startedAt: number
}

interface PendingClarification {
  event: SseClarificationEvent
  sessionId: string
}

interface ChatState {
  messages: Record<string, Message[]>
  streaming: StreamingState
  pendingClarification: PendingClarification | null
  error: string | null

  loadMessages: (sessionId: string) => Promise<void>
  sendMessage: (sessionId: string, content: string, videoId?: string | null) => Promise<void>
  respondClarification: (
    sessionId: string,
    clarificationId: string,
    chosenOption: string,
    freeText?: string
  ) => Promise<void>
  dismissClarification: () => void
  clearError: () => void
}

const INITIAL_STREAMING: StreamingState = {
  isStreaming: false,
  streamingContent: '',
  thinkingText: '',
  activeTools: [],
  agent: '',
  startedAt: 0,
}

export const useChatStore = create<ChatState>((set, get) => ({
  messages: {},
  streaming: INITIAL_STREAMING,
  pendingClarification: null,
  error: null,

  loadMessages: async (sessionId) => {
    try {
      const { messages } = await api.messages(sessionId)
      set((s) => ({ messages: { ...s.messages, [sessionId]: messages } }))
    } catch (e) {
      set({ error: String(e) })
    }
  },

  sendMessage: async (sessionId, content, videoId) => {
    // Optimistically add the user message
    const userMsg: Message = {
      id: `temp-${Date.now()}`,
      session_id: sessionId,
      role: 'user',
      content,
      tools_called: [],
      confidence: null,
      was_clarification: false,
      created_at: new Date().toISOString(),
    }
    set((s) => ({
      messages: {
        ...s.messages,
        [sessionId]: [...(s.messages[sessionId] ?? []), userMsg],
      },
      streaming: { ...INITIAL_STREAMING, isStreaming: true, startedAt: Date.now() },
      error: null,
    }))

    try {
      for await (const event of api.sendMessage(sessionId, content, videoId)) {
        if (event.type === 'thinking') {
          set((s) => ({
            streaming: { ...s.streaming, thinkingText: event.thought, agent: event.agent || s.streaming.agent },
          }))
        } else if (event.type === 'chunk') {
          set((s) => ({
            streaming: { ...s.streaming, streamingContent: s.streaming.streamingContent + event.chunk },
          }))
        } else if (event.type === 'tool_start') {
          set((s) => ({
            streaming: {
              ...s.streaming,
              activeTools: [...s.streaming.activeTools, event.tool],
            },
          }))
        } else if (event.type === 'tool_done' || event.type === 'tool_fail') {
          set((s) => ({
            streaming: {
              ...s.streaming,
              activeTools: s.streaming.activeTools.filter((t) => t !== event.tool),
            },
          }))
        } else if (event.type === 'clarification') {
          set({
            pendingClarification: { event, sessionId },
            streaming: INITIAL_STREAMING,
          })
          return
        } else if (event.type === 'done') {
          // Reload messages to get the persisted assistant message
          await get().loadMessages(sessionId)
          set({ streaming: INITIAL_STREAMING })
        } else if (event.type === 'error') {
          set({ error: event.message, streaming: INITIAL_STREAMING })
        }
      }
    } catch (e) {
      set({ error: String(e), streaming: INITIAL_STREAMING })
    }
  },

  respondClarification: async (sessionId, clarificationId, chosenOption, freeText) => {
    set({ pendingClarification: null, streaming: { ...INITIAL_STREAMING, isStreaming: true } })

    try {
      for await (const event of api.respondClarification(
        sessionId,
        clarificationId,
        chosenOption,
        freeText
      )) {
        if (event.type === 'chunk') {
          set((s) => ({
            streaming: {
              ...s.streaming,
              streamingContent: s.streaming.streamingContent + event.chunk,
            },
          }))
        } else if (event.type === 'done') {
          await get().loadMessages(sessionId)
          set({ streaming: INITIAL_STREAMING })
        } else if (event.type === 'error') {
          set({ error: event.message, streaming: INITIAL_STREAMING })
        }
      }
    } catch (e) {
      set({ error: String(e), streaming: INITIAL_STREAMING })
    }
  },

  dismissClarification: () => set({ pendingClarification: null }),

  clearError: () => set({ error: null }),
}))
