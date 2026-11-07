import { Check } from 'lucide-react'
import { type ReactNode, useState } from 'react'
import { ConfirmDialog } from '@/components/ConfirmDialog'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Checkbox } from '@/components/ui/checkbox'
import { Label } from '@/components/ui/label'
import { formatClock } from '@/lib/format'
import { type Handoff, type Task, useHandoffDone, useTaskDone } from '@/lib/handoffs'
import { cn } from '@/lib/utils'

const GROUPS: { kind: Task['kind']; title: string }[] = [
  { kind: 'medicine', title: 'Medicines to give' },
  { kind: 'procedure', title: 'Procedures to do' },
  { kind: 'precaution', title: 'Precautions to explain' },
]

/**
 * A patient, or one section of a visit, passed to someone (D-0014), with its
 * tasks to tick off as they're done (requirements §6). Used on the Tasks
 * screen and on the visit screen. `actions` adds buttons beside "Mark done".
 */
export function HandoffView({ handoff, actions }: { handoff: Handoff; actions?: ReactNode }) {
  const markTask = useTaskDone(handoff.visit_id)
  const markDone = useHandoffDone(handoff.visit_id)
  const notTicked = handoff.tasks.filter((t) => !t.done)
  const open = notTicked.length
  // Marking done with tasks not ticked asks first (D-0014).
  const [asking, setAsking] = useState(false)
  const setDone = (done: boolean) =>
    markDone.mutate({ id: handoff.id, done }, { onSuccess: () => setAsking(false) })
  const to = handoff.to_user_id === null ? 'the nurses' : handoff.to_name
  const what = handoff.at_finish ? `Sent to ${to}` : `${handoff.section_label}, passed to ${to}`

  return (
    <div className={cn('grid gap-3', handoff.done && 'opacity-70')}>
      <div className="grid gap-0.5">
        <p className="text-sm font-medium">{what}</p>
        <p className="text-xs text-muted-foreground">
          By {handoff.created_by} at {formatClock(handoff.created_at)}
          {handoff.done && handoff.done_at && (
            <>
              {' '}
              · done by {handoff.done_by} at {formatClock(handoff.done_at)}
            </>
          )}
        </p>
        {handoff.message && <p className="text-sm">“{handoff.message}”</p>}
      </div>

      {GROUPS.map(({ kind, title }) => {
        const tasks = handoff.tasks.filter((t) => t.kind === kind)
        if (tasks.length === 0) return null
        return (
          <div key={kind} className="grid gap-1.5">
            <p className="text-xs font-medium tracking-wide text-muted-foreground uppercase">
              {title}
            </p>
            {tasks.map((task) => (
              <Label key={task.uid} className="items-start font-normal">
                <Checkbox
                  className="mt-0.5"
                  aria-label={`${task.name} done`}
                  checked={task.done}
                  disabled={markTask.isPending}
                  onCheckedChange={(checked) =>
                    markTask.mutate({ uid: task.uid, done: checked === true })
                  }
                />
                <span className="grid gap-0.5">
                  <span className={cn(task.done && 'text-muted-foreground line-through')}>
                    {task.name}
                    {task.how && <span className="text-muted-foreground"> — {task.how}</span>}
                    {task.changed_after_done && !task.done && (
                      <Badge variant="outline" className="ml-2 border-amber-400 text-amber-700">
                        Updated
                      </Badge>
                    )}
                  </span>
                  {task.changed_after_done && !task.done && (
                    <span className="text-xs text-amber-700">
                      Changed after it was done. Do it again as it is now.
                    </span>
                  )}
                  {task.note && <span className="text-xs text-muted-foreground">{task.note}</span>}
                  {task.done && task.done_at && (
                    <span className="text-xs text-muted-foreground">
                      {task.done_by}, {formatClock(task.done_at)}
                    </span>
                  )}
                </span>
              </Label>
            ))}
          </div>
        )
      })}

      <div className="flex flex-wrap items-center gap-2">
        {actions}
        <div className="ml-auto flex items-center gap-2">
          {!handoff.done && open > 0 && (
            <span className="text-xs text-muted-foreground">
              {open} of {handoff.tasks.length} not ticked
            </span>
          )}
          <Button
            size="sm"
            variant={handoff.done ? 'ghost' : 'default'}
            disabled={markDone.isPending}
            onClick={() => (!handoff.done && open > 0 ? setAsking(true) : setDone(!handoff.done))}
          >
            {handoff.done ? (
              'Open again'
            ) : (
              <>
                <Check /> Mark done
              </>
            )}
          </Button>
        </div>
      </div>
      {asking && (
        <ConfirmDialog
          title="Mark done with tasks not ticked?"
          confirmLabel="Mark done anyway"
          destructive={false}
          busy={markDone.isPending}
          onClose={() => setAsking(false)}
          onConfirm={() => setDone(true)}
        >
          <p>
            Not ticked yet ({open} of {handoff.tasks.length}):{' '}
            {notTicked.map((t) => t.name).join(', ')}.
          </p>
          <p>It moves to "Done today" with them unticked.</p>
        </ConfirmDialog>
      )}
    </div>
  )
}
