import { create } from 'zustand'

export type InsightsTab = 'frames' | 'objects' | 'ocr' | 'visual' | 'graphs' | 'timeline'

export interface Toast {
  id: string
  type: 'success' | 'error' | 'info'
  message: string
}

interface ReportModalState {
  open: boolean
  videoId: string | null
}

interface UIState {
  // Insights panel
  insightsOpen: boolean
  insightsTab: InsightsTab
  toggleInsights: () => void
  setInsightsTab: (tab: InsightsTab) => void

  // Report modal
  reportModal: ReportModalState
  openReportModal: (videoId: string) => void
  closeReportModal: () => void

  // Toasts
  toasts: Toast[]
  pushToast: (type: Toast['type'], message: string) => void
  dismissToast: (id: string) => void
}

export const useUIStore = create<UIState>((set) => ({
  insightsOpen: true,
  insightsTab: 'frames',
  toggleInsights: () => set((s) => ({ insightsOpen: !s.insightsOpen })),
  setInsightsTab: (insightsTab) => set({ insightsTab }),

  reportModal: { open: false, videoId: null },
  openReportModal: (videoId) => set({ reportModal: { open: true, videoId } }),
  closeReportModal: () => set({ reportModal: { open: false, videoId: null } }),

  toasts: [],
  pushToast: (type, message) => {
    const id = `t-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`
    set((s) => ({ toasts: [...s.toasts, { id, type, message }] }))
    setTimeout(() => {
      set((s) => ({ toasts: s.toasts.filter((t) => t.id !== id) }))
    }, 4000)
  },
  dismissToast: (id) => set((s) => ({ toasts: s.toasts.filter((t) => t.id !== id) })),
}))
