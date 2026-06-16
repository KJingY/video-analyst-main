import { useEffect } from 'react'
import { Sidebar } from './Sidebar'
import { ChatPanel } from './ChatPanel'
import { VideoHeaderCard } from './VideoHeaderCard'
import { AnalysisSummary } from './AnalysisSummary'
import { PipelineStepper } from './PipelineStepper'
import { InsightsPanel } from './InsightsPanel'
import { EmptyState } from './EmptyState'
import { ReportModal } from './ReportModal'
import { useSessionStore } from '@/store/sessionStore'
import { useVideoStore } from '@/store/videoStore'
import { useUIStore } from '@/store/uiStore'

export function Layout() {
  // ── Sessions are an internal implementation detail ─────────────────────────
  // The UI exposes only Videos. Each video automatically gets one session,
  // created on first select. Users never see or manage sessions directly.
  const sessions = useSessionStore((s) => s.sessions)
  const activeSessionId = useSessionStore((s) => s.activeSessionId)
  const selectSession = useSessionStore((s) => s.selectSession)
  const createSession = useSessionStore((s) => s.createSession)

  const videos = useVideoStore((s) => s.videos)
  const activeVideoId = useVideoStore((s) => s.activeVideoId)
  const activeVideo = useVideoStore((s) => s.videos.find((v) => v.id === activeVideoId))
  const results = useVideoStore((s) => (activeVideoId ? s.results[activeVideoId] : null))
  const analysisProgress = useVideoStore((s) => s.analysisProgress)

  const insightsOpen = useUIStore((s) => s.insightsOpen)

  // Auto-select or auto-create the session for the active video.
  // This runs whenever the active video changes or the sessions list updates
  // (e.g. after initial load). The session is created once and reused.
  useEffect(() => {
    if (!activeVideoId) return
    const existing = sessions.find((s) => s.video_id === activeVideoId)
    if (existing) {
      if (activeSessionId !== existing.id) selectSession(existing.id)
    } else {
      const video = videos.find((v) => v.id === activeVideoId)
      createSession(`Chat – ${video?.filename ?? activeVideoId}`, activeVideoId)
    }
  }, [activeVideoId, sessions.length])  // eslint-disable-line react-hooks/exhaustive-deps

  const progress = Object.values(analysisProgress).find(
    (p) => p.status === 'in_progress' || p.status === 'pending'
  )
  const analysing = activeVideo?.analysis_status === 'in_progress'

  return (
    <div className="flex h-full overflow-hidden bg-navy-900">
      {/* Left: video library */}
      <aside className="w-[280px] shrink-0 flex flex-col border-r border-navy-700 bg-navy-800/60">
        <Sidebar />
      </aside>

      {/* Center: workspace */}
      {!activeVideo ? (
        <main className="flex-1 min-w-0">
          <EmptyState />
        </main>
      ) : (
        <>
          <main className="flex-1 min-w-0 flex flex-col overflow-hidden">
            {/* Compact video header — filename, metadata, action toolbar */}
            <VideoHeaderCard video={activeVideo} />

            {/* Analysis progress stepper (while analysing) */}
            {analysing && progress && (
              <div className="shrink-0 px-5 py-3 border-b border-navy-700">
                <PipelineStepper progress={progress} />
              </div>
            )}

            {/* Analysis overview tiles + collapsible summary (after analysis) */}
            {!analysing && results && (
              <AnalysisSummary results={results} />
            )}

            {/* Chat — fills all remaining space */}
            {activeSessionId ? (
              <ChatPanel sessionId={activeSessionId} />
            ) : (
              /* Session being created — show a brief loading state */
              <div className="flex-1 grid place-items-center text-sm text-navy-500">
                <span className="flex items-center gap-2">
                  <span className="w-1.5 h-1.5 rounded-full bg-navy-500 animate-bounce [animation-delay:0ms]" />
                  <span className="w-1.5 h-1.5 rounded-full bg-navy-500 animate-bounce [animation-delay:150ms]" />
                  <span className="w-1.5 h-1.5 rounded-full bg-navy-500 animate-bounce [animation-delay:300ms]" />
                </span>
              </div>
            )}
          </main>

          {/* Right: insights panel */}
          {insightsOpen && (
            <aside className="w-[320px] shrink-0 border-l border-navy-700 bg-navy-800/40">
              <InsightsPanel results={results} status={activeVideo.analysis_status} />
            </aside>
          )}
        </>
      )}

      <ReportModal />
    </div>
  )
}
