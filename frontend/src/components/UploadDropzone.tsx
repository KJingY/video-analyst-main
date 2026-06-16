import { useRef, useState } from 'react'
import { useVideoStore } from '@/store/videoStore'
import { useSessionStore } from '@/store/sessionStore'
import { videos as videoApi } from '@/api/client'

interface Props {
  onDone: () => void
}

export function UploadDropzone({ onDone }: Props) {
  const registerVideo = useVideoStore((s) => s.registerVideo)
  const addVideo = useVideoStore((s) => s.addVideo)
  const selectVideo = useVideoStore((s) => s.selectVideo)
  const createSession = useSessionStore((s) => s.createSession)
  const [loading, setLoading] = useState(false)
  const [err, setErr] = useState<string | null>(null)
  const fileInputRef = useRef<HTMLInputElement>(null)

  const handleClick = async () => {
    setErr(null)

    if (window.electronAPI) {
      // Electron: native file dialog → local path → register by path (no copy overhead)
      const filePath = await window.electronAPI.openFile()
      if (!filePath) return
      setLoading(true)
      try {
        const video = await registerVideo(filePath)
        selectVideo(video.id)
        await createSession(`Chat – ${video.filename}`, video.id)
        onDone()
      } catch (e) {
        setErr(String(e))
      } finally {
        setLoading(false)
      }
    } else {
      // Browser: open the hidden <input type="file">
      fileInputRef.current?.click()
    }
  }

  const handleFileChange = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0]
    if (!file) return
    // Reset so the same file can be re-selected if needed
    e.target.value = ''

    setErr(null)
    setLoading(true)
    try {
      const video = await videoApi.upload(file)
      addVideo(video)
      selectVideo(video.id)
      await createSession(`Chat – ${video.filename}`, video.id)
      onDone()
    } catch (e) {
      setErr(String(e))
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="mb-2">
      {/* Hidden native file input for browser mode */}
      <input
        ref={fileInputRef}
        type="file"
        accept="video/mp4,video/quicktime,video/x-msvideo,.mp4,.mov,.avi"
        className="hidden"
        onChange={handleFileChange}
      />

      <button
        onClick={handleClick}
        disabled={loading}
        className="w-full py-2 px-3 rounded border border-dashed border-navy-600 text-xs text-navy-400 hover:border-accent hover:text-accent transition-colors disabled:opacity-50 flex items-center justify-center gap-2"
      >
        {loading ? (
          <>
            <span className="animate-spin inline-block w-3 h-3 border border-current border-t-transparent rounded-full" />
            Uploading…
          </>
        ) : (
          <>
            <svg className="w-3.5 h-3.5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2}
                d="M15 10l4.553-2.069A1 1 0 0121 8.87v6.26a1 1 0 01-1.447.9L15 14M3 8a2 2 0 012-2h10a2 2 0 012 2v8a2 2 0 01-2 2H5a2 2 0 01-2-2V8z" />
            </svg>
            Select video file…
          </>
        )}
      </button>

      {err && (
        <p className="text-red-400 text-xs mt-1 truncate" title={err}>{err}</p>
      )}
    </div>
  )
}
