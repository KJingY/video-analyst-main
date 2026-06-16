import { create } from 'zustand'
import type { Video, AnalysisProgress, AnalysisResults } from '@/types'
import { videos as api } from '@/api/client'

interface VideoState {
  videos: Video[]
  activeVideoId: string | null
  analysisProgress: Record<string, AnalysisProgress>
  results: Record<string, AnalysisResults | null>
  loading: boolean
  error: string | null

  loadVideos: () => Promise<void>
  registerVideo: (filePath: string) => Promise<Video>
  addVideo: (video: Video) => void
  selectVideo: (id: string) => void
  deleteVideo: (id: string) => Promise<void>
  startAnalysis: (videoId: string, forceRerun?: boolean) => Promise<string>
  watchAnalysis: (videoId: string, analysisId: string) => Promise<void>
  updateVideoStatus: (videoId: string, status: Video['analysis_status']) => void
  loadResults: (videoId: string) => Promise<void>
}

export const useVideoStore = create<VideoState>((set, get) => ({
  videos: [],
  activeVideoId: null,
  analysisProgress: {},
  results: {},
  loading: false,
  error: null,

  loadVideos: async () => {
    set({ loading: true, error: null })
    try {
      const { videos } = await api.list()
      set({ videos, loading: false })
    } catch (e) {
      set({ error: String(e), loading: false })
    }
  },

  registerVideo: async (filePath) => {
    const video = await api.register(filePath)
    set((s) => ({ videos: [video, ...s.videos], activeVideoId: video.id }))
    return video
  },

  addVideo: (video) =>
    set((s) => ({ videos: [video, ...s.videos], activeVideoId: video.id })),

  selectVideo: (id) => set({ activeVideoId: id }),

  deleteVideo: async (id) => {
    await api.delete(id)
    set((s) => ({
      videos: s.videos.filter((v) => v.id !== id),
      activeVideoId: s.activeVideoId === id ? null : s.activeVideoId,
    }))
  },

  startAnalysis: async (videoId, forceRerun = false) => {
    const { analysis_id } = await api.startAnalysis(videoId, forceRerun)
    get().updateVideoStatus(videoId, 'in_progress')
    get().watchAnalysis(videoId, analysis_id)
    return analysis_id
  },

  watchAnalysis: async (videoId, analysisId) => {
    try {
      for await (const progress of api.watchProgress(videoId, analysisId)) {
        set((s) => ({
          analysisProgress: { ...s.analysisProgress, [analysisId]: progress },
        }))
        if (progress.status === 'completed') {
          get().updateVideoStatus(videoId, 'completed')
          const refreshed = await api.get(videoId)
          set((s) => ({
            videos: s.videos.map((v) => (v.id === videoId ? refreshed : v)),
          }))
          await get().loadResults(videoId)
          break
        }
        if (progress.status === 'failed') {
          get().updateVideoStatus(videoId, 'failed')
          break
        }
      }
    } catch {
      get().updateVideoStatus(videoId, 'failed')
    }
  },

  updateVideoStatus: (videoId, status) =>
    set((s) => ({
      videos: s.videos.map((v) => (v.id === videoId ? { ...v, analysis_status: status } : v)),
    })),

  loadResults: async (videoId) => {
    try {
      const res = await api.getResults(videoId)
      set((s) => ({ results: { ...s.results, [videoId]: res } }))
    } catch {
      set((s) => ({ results: { ...s.results, [videoId]: null } }))
    }
  },
}))
