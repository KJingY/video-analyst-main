import { useEffect, useState } from 'react'
import { Layout } from './components/Layout'
import { Toaster } from './components/Toaster'
import { Icon } from './components/ui/icons'
import { useSessionStore } from './store/sessionStore'
import { useVideoStore } from './store/videoStore'
import { health } from './api/client'

function BackendStatus({ ok }: { ok: boolean | null }) {
  if (ok === null)
    return (
      <div className="flex items-center gap-2 text-xs text-navy-400 px-4 py-1.5 bg-navy-800 border-b border-navy-700">
        <span className="w-1.5 h-1.5 rounded-full bg-amber-400 animate-pulse" /> Connecting to backend…
      </div>
    )
  if (!ok)
    return (
      <div className="flex items-center gap-2 text-xs text-rose-300 px-4 py-1.5 bg-rose-950/40 border-b border-rose-800/50">
        <Icon name="alert" size={13} />
        Backend offline — run <code className="font-mono text-rose-200">python main.py</code> in <code className="font-mono text-rose-200">backend/</code>
      </div>
    )
  return null
}

export default function App() {
  const loadSessions = useSessionStore((s) => s.loadSessions)
  const loadVideos = useVideoStore((s) => s.loadVideos)
  const [backendOk, setBackendOk] = useState<boolean | null>(null)

  useEffect(() => {
    let cancelled = false

    const check = async () => {
      try {
        await health.check()
        if (!cancelled) {
          setBackendOk(true)
          await loadSessions()
          await loadVideos()
        }
      } catch {
        if (!cancelled) setBackendOk(false)
      }
    }

    check()

    // Retry every 3 s until the backend is up
    const interval = setInterval(async () => {
      if (backendOk) return
      try {
        await health.check()
        if (!cancelled) {
          setBackendOk(true)
          clearInterval(interval)
          await loadSessions()
          await loadVideos()
        }
      } catch {
        // still down
      }
    }, 3000)

    return () => {
      cancelled = true
      clearInterval(interval)
    }
  }, [])  // eslint-disable-line react-hooks/exhaustive-deps

  return (
    <div className="flex flex-col h-full">
      <BackendStatus ok={backendOk} />
      <div className="flex-1 min-h-0">
        <Layout />
      </div>
      <Toaster />
    </div>
  )
}
