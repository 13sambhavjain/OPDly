import type { Schemas } from '@/api/client'
import { Badge } from '@/components/ui/badge'
import { type JoiningMode, useSetJoining } from '@/lib/queue'
import { cn } from '@/lib/utils'

const MODES: { value: JoiningMode; label: string }[] = [
  { value: 'auto', label: 'By hours' },
  { value: 'open', label: 'Open' },
  { value: 'closed', label: 'Closed' },
]

/**
 * Whether patients can join by QR right now. Staff with permission can open
 * or close it by hand for today; tomorrow it follows the OPD hours again.
 */
export function JoiningControl({ today }: { today: Schemas['QueueTodayOut'] }) {
  const setJoining = useSetJoining()
  const reason =
    today.joining === 'auto'
      ? today.within_hours
        ? 'within OPD hours'
        : 'outside OPD hours'
      : `set by hand for today`

  return (
    <div className="flex flex-wrap items-center gap-2">
      <Badge variant={today.is_open ? 'default' : 'secondary'}>
        QR joining {today.is_open ? 'open' : 'closed'}
      </Badge>
      <span className="text-xs text-muted-foreground">{reason}</span>
      {today.allowed.open_close_joining && (
        <div className="inline-flex rounded-lg border p-0.5 text-xs" role="group" aria-label="QR joining">
          {MODES.map((mode) => (
            <button
              key={mode.value}
              type="button"
              aria-pressed={today.joining === mode.value}
              disabled={setJoining.isPending}
              onClick={() => setJoining.mutate(mode.value)}
              className={cn(
                'rounded-md px-2 py-0.5',
                today.joining === mode.value
                  ? 'bg-primary text-primary-foreground'
                  : 'text-muted-foreground hover:text-foreground',
              )}
            >
              {mode.label}
            </button>
          ))}
        </div>
      )}
    </div>
  )
}
