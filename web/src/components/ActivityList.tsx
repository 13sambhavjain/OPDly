import { CloudOff } from 'lucide-react'
import { Link } from 'react-router'
import { Badge } from '@/components/ui/badge'
import type { Activity } from '@/lib/activity'
import { formatClock, formatDate } from '@/lib/format'

/**
 * Entries of the activity log, newest first: what was done, by whom, when and
 * on which device (D-0018). The log never holds what was written about a
 * patient; the text names rows and conditions as the record has them now.
 */
export function ActivityList({
  activity,
  empty,
  withDate = true,
  withPatient = false,
}: {
  activity: Activity
  empty: string
  // Off on the clinic's log, which is one day already.
  withDate?: boolean
  // On the clinic's log, which mixes patients.
  withPatient?: boolean
}) {
  return (
    <div className="grid gap-4">
      {!activity.complete && (
        <p className="flex items-center gap-2 text-sm text-destructive">
          <CloudOff className="size-4 shrink-0" />
          The activity log can't be reached right now. Only entries still waiting to be written to
          it are shown.
        </p>
      )}
      {activity.entries.length === 0 ? (
        <p className="text-sm text-muted-foreground">{empty}</p>
      ) : (
        <ol className="grid gap-3">
          {activity.entries.map((entry) => (
            <li key={entry.id} className="grid gap-0.5 border-l-2 pl-3 text-sm">
              <p>
                {entry.text}
                {entry.pending && (
                  <Badge
                    variant="outline"
                    className="ml-2"
                    title="Saved, and waiting for the activity log to be reachable"
                  >
                    Not in the log yet
                  </Badge>
                )}
              </p>
              {entry.lines.length > 0 && (
                <ul className="text-muted-foreground">
                  {entry.lines.map((line) => (
                    <li key={line}>{line}</li>
                  ))}
                </ul>
              )}
              <p className="text-xs text-muted-foreground">
                {entry.by_name} <span className="capitalize">({entry.by_role})</span> ·{' '}
                {withDate && `${formatDate(entry.at)}, `}
                {formatClock(entry.at)}
                {entry.device && (
                  <span title="The browser it was done on. It stays the same across logins.">
                    {' '}
                    · device {entry.device}
                  </span>
                )}
                {withPatient && entry.patient && (
                  <>
                    {' · '}
                    {entry.visit_id ? (
                      <Link to={`/visits/${entry.visit_id}`} className="underline">
                        {entry.patient.name} ({entry.patient.clinic_patient_id})
                      </Link>
                    ) : (
                      `${entry.patient.name} (${entry.patient.clinic_patient_id})`
                    )}
                  </>
                )}
              </p>
            </li>
          ))}
        </ol>
      )}
    </div>
  )
}
