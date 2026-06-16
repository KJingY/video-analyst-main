import { create } from 'zustand'
import type { Session } from '@/types'
import { sessions as api } from '@/api/client'

interface SessionState {
  sessions: Session[]
  activeSessionId: string | null
  loading: boolean
  error: string | null

  loadSessions: () => Promise<void>
  createSession: (title?: string, videoId?: string) => Promise<Session>
  selectSession: (id: string) => void
  renameSession: (id: string, title: string) => Promise<void>
  deleteSession: (id: string) => Promise<void>
  updateSession: (session: Session) => void
}

export const useSessionStore = create<SessionState>((set, get) => ({
  sessions: [],
  activeSessionId: null,
  loading: false,
  error: null,

  loadSessions: async () => {
    set({ loading: true, error: null })
    try {
      const { sessions } = await api.list()
      set({ sessions, loading: false })
    } catch (e) {
      set({ error: String(e), loading: false })
    }
  },

  createSession: async (title = 'New Session', videoId?: string) => {
    const session = await api.create(title, videoId)
    set((s) => ({ sessions: [session, ...s.sessions], activeSessionId: session.id }))
    return session
  },

  selectSession: (id) => set({ activeSessionId: id }),

  renameSession: async (id, title) => {
    const updated = await api.rename(id, title)
    set((s) => ({
      sessions: s.sessions.map((se) => (se.id === id ? updated : se)),
    }))
  },

  deleteSession: async (id) => {
    await api.delete(id)
    set((s) => ({
      sessions: s.sessions.filter((se) => se.id !== id),
      activeSessionId: s.activeSessionId === id ? null : s.activeSessionId,
    }))
  },

  updateSession: (session) =>
    set((s) => ({
      sessions: s.sessions.map((se) => (se.id === session.id ? session : se)),
    })),
}))

export const activeSession = (): Session | undefined => {
  const { sessions, activeSessionId } = useSessionStore.getState()
  return sessions.find((s) => s.id === activeSessionId)
}
