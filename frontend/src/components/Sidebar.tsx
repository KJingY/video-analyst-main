import { useState, useMemo } from 'react'
import { useSessionStore } from '@/store/sessionStore'
import { useVideoStore } from '@/store/videoStore'
import { useUIStore } from '@/store/uiStore'
import { UploadDropzone } from './UploadDropzone'
import { VideoCard } from './VideoCard'
import { Icon } from './ui/icons'

export function Sidebar() {
  const sessions = useSessionStore((s) => s.sessions)

  const videos = useVideoStore((s) => s.videos)
  const activeVideoId = useVideoStore((s) => s.activeVideoId)
  const selectVideo = useVideoStore((s) => s.selectVideo)
  const loadResults = useVideoStore((s) => s.loadResults)
  const deleteVideo = useVideoStore((s) => s.deleteVideo)
  const pushToast = useUIStore((s) => s.pushToast)

  const [showUpload, setShowUpload] = useState(false)
  const [search, setSearch] = useState('')

  // Message count per video, derived from sessions (sessions are an internal
  // detail — the sidebar only exposes videos, but we still use the count as
  // a subtle usage indicator on each card).
  const msgCountByVideo = useMemo(() => {
    const map: Record<string, number> = {}
    for (const s of sessions) {
      if (s.video_id) map[s.video_id] = (map[s.video_id] ?? 0) + (s.message_count ?? 0)
    }
    return map
  }, [sessions])

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase()
    return q ? videos.filter((v) => v.filename.toLowerCase().includes(q)) : videos
  }, [videos, search])

  const onSelectVideo = (id: string) => {
    selectVideo(id)
    loadResults(id)
  }

  const onDeleteVideo = async (id: string, name: string) => {
    try {
      await deleteVideo(id)
      pushToast('success', `Removed "${name}"`)
    } catch {
      pushToast('error', 'Could not delete video')
    }
  }

  return (
    <div className="flex flex-col h-full text-sm select-none">
      {/* Brand */}
      <div className="titlebar-drag px-4 h-14 flex items-center gap-2.5 border-b border-navy-700 shrink-0">
        <span className="titlebar-nodrag grid place-items-center w-8 h-8 rounded-lg bg-accent/15 text-accent shrink-0">
          <Icon name="sparkles" size={18} />
        </span>
        <div className="titlebar-nodrag leading-tight min-w-0">
          <p className="font-semibold text-white tracking-tight">Video Analyst</p>
          <p className="text-[10px] text-navy-400">Local AI workspace</p>
        </div>
      </div>

      {/* Upload button */}
      <div className="px-3 pt-3 pb-2 shrink-0">
        <button
          onClick={() => setShowUpload((v) => !v)}
          className={`w-full flex items-center justify-center gap-2 py-2 rounded-lg border text-sm font-medium transition-colors ${
            showUpload
              ? 'border-accent/50 bg-accent-dim text-accent'
              : 'border-navy-600 bg-navy-700/40 text-navy-300 hover:text-white hover:bg-navy-700 hover:border-navy-500'
          }`}
        >
          <Icon name="upload" size={15} />
          Upload Video
        </button>
        {showUpload && (
          <div className="mt-2">
            <UploadDropzone onDone={() => setShowUpload(false)} />
          </div>
        )}
      </div>

      {/* Search */}
      <div className="px-3 pb-2 shrink-0">
        <div className="relative">
          <Icon name="search" size={13} className="absolute left-2.5 top-1/2 -translate-y-1/2 text-navy-500 pointer-events-none" />
          <input
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search videos…"
            className="w-full bg-navy-700/40 border border-navy-600 rounded-lg pl-7 pr-3 py-1.5 text-xs text-navy-200 placeholder-navy-500 outline-none focus:border-accent/50 transition-colors"
          />
          {search && (
            <button
              onClick={() => setSearch('')}
              className="absolute right-2 top-1/2 -translate-y-1/2 text-navy-500 hover:text-navy-300"
            >
              <Icon name="x" size={12} />
            </button>
          )}
        </div>
      </div>

      <div className="mx-3 border-t border-navy-700 shrink-0" />

      {/* Video library */}
      <div className="px-3 pt-3 pb-2 flex-1 overflow-y-auto min-h-0">
        <div className="flex items-center justify-between mb-2 px-1">
          <span className="section-label">My Videos</span>
          {videos.length > 0 && (
            <span className="text-[10px] text-navy-500 tabular-nums">{videos.length}</span>
          )}
        </div>

        {videos.length === 0 ? (
          <div className="flex flex-col items-center justify-center py-8 gap-2 text-center px-2">
            <Icon name="video" size={24} className="text-navy-600" />
            <p className="text-xs text-navy-500 leading-relaxed">
              No videos yet.<br />Click <strong className="text-navy-400">Upload Video</strong> to get started.
            </p>
          </div>
        ) : filtered.length === 0 ? (
          <p className="text-xs text-navy-500 text-center py-4">No videos match "{search}"</p>
        ) : (
          <div className="space-y-1.5">
            {filtered.map((v) => (
              <VideoCard
                key={v.id}
                video={v}
                active={v.id === activeVideoId}
                messageCount={msgCountByVideo[v.id] ?? 0}
                onSelect={() => onSelectVideo(v.id)}
                onDelete={() => onDeleteVideo(v.id, v.filename)}
              />
            ))}
          </div>
        )}
      </div>
    </div>
  )
}
