import { useUIStore } from '@/store/uiStore'
import { Icon } from './ui/icons'

export function Toaster() {
  const toasts = useUIStore((s) => s.toasts)
  const dismiss = useUIStore((s) => s.dismissToast)

  if (toasts.length === 0) return null

  return (
    <div className="fixed bottom-5 right-5 z-50 flex flex-col gap-2">
      {toasts.map((t) => {
        const tone =
          t.type === 'success' ? 'border-emerald-500/40 text-emerald-300'
          : t.type === 'error' ? 'border-rose-500/40 text-rose-300'
          : 'border-accent/40 text-accent'
        const icon = t.type === 'success' ? 'check' : t.type === 'error' ? 'alert' : 'sparkles'
        return (
          <div
            key={t.id}
            className={`card ${tone} flex items-center gap-3 pl-3 pr-2 py-2.5 min-w-[260px] max-w-sm animate-slide-up bg-navy-800/95 backdrop-blur`}
          >
            <Icon name={icon} size={18} />
            <span className="text-sm text-navy-100 flex-1">{t.message}</span>
            <button onClick={() => dismiss(t.id)} className="btn-subtle p-1 text-navy-400">
              <Icon name="x" size={14} />
            </button>
          </div>
        )
      })}
    </div>
  )
}
