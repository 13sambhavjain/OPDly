import { useState } from 'react'
import { useNavigate } from 'react-router'
import { toast } from 'sonner'
import { Button } from '@/components/ui/button'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { BillDetails } from '@/components/visit/BillCard'
import { RecipientSelect } from '@/components/visit/PassDialog'
import { formatMoney } from '@/lib/format'
import { useFinishVisit, type Visit } from '@/lib/visit'
import { cn } from '@/lib/utils'

type Where = 'nurses' | 'patient'

/**
 * Finishing a visit (requirements §6, §7): the bill, with the cash marked
 * collected if the doctor took it, and where the patient goes next. The
 * doctor chooses each time; the nurses are offered first when there is
 * something for them to give, do or explain.
 */
export function FinishDialog({ visit, onClose }: { visit: Visit; onClose: () => void }) {
  const navigate = useNavigate()
  const finish = useFinishVisit(visit.id)
  const content = visit.content
  const tasks =
    (content.medicines ?? []).length +
    (content.procedures ?? []).length +
    (content.precautions ?? []).length
  const [where, setWhere] = useState<Where>(tasks > 0 ? 'nurses' : 'patient')
  const [toUser, setToUser] = useState<number | null>(null)
  const [message, setMessage] = useState('')
  const { bill } = visit

  function submit() {
    finish.mutate(
      { handoff: where, to_user_id: where === 'nurses' ? toUser : null, message },
      {
        onSuccess: () => {
          toast.success(
            where === 'nurses' ? 'Visit finished, sent to the nurses' : 'Visit finished',
          )
          navigate('/queue')
        },
      },
    )
  }

  const choice = (value: Where, title: string, detail: string) => (
    <button
      type="button"
      aria-pressed={where === value}
      onClick={() => setWhere(value)}
      className={cn(
        'grid gap-0.5 rounded-lg border p-3 text-left',
        where === value ? 'border-primary ring-2 ring-primary/30' : 'hover:bg-muted',
      )}
    >
      <span className="text-sm font-medium">{title}</span>
      <span className="text-xs text-muted-foreground">{detail}</span>
    </button>
  )

  return (
    <Dialog open onOpenChange={(open) => !open && onClose()}>
      <DialogContent className="sm:max-w-lg">
        <DialogHeader>
          <DialogTitle>Finish visit</DialogTitle>
          <DialogDescription>Where does the patient go next?</DialogDescription>
        </DialogHeader>

        <div className="grid gap-4">
          {bill && (
            <div className="grid gap-2 rounded-lg border p-3">
              <p className="text-sm font-medium">Bill: {formatMoney(bill.total)}</p>
              <BillDetails visitId={visit.id} bill={bill} />
            </div>
          )}

          <div className="grid gap-2 sm:grid-cols-2">
            {choice(
              'nurses',
              'To the nurses',
              tasks > 0
                ? `${tasks} ${tasks === 1 ? 'thing' : 'things'} to give, do or explain`
                : 'Nothing listed for them yet',
            )}
            {choice('patient', 'Straight to the patient', 'Nobody gets a task')}
          </div>

          {where === 'nurses' && (
            <div className="grid gap-3">
              <div className="grid gap-1.5">
                <Label htmlFor="finish-to">To</Label>
                <RecipientSelect id="finish-to" value={toUser} onChange={setToUser} />
              </div>
              <div className="grid gap-1.5">
                <Label htmlFor="finish-message">Message</Label>
                <Input
                  id="finish-message"
                  maxLength={300}
                  placeholder="e.g. Injection first"
                  value={message}
                  onChange={(e) => setMessage(e.target.value)}
                />
              </div>
              {bill && !bill.collected && (
                <p className="text-xs text-muted-foreground">
                  The cash isn't marked collected yet.
                </p>
              )}
            </div>
          )}
        </div>

        <DialogFooter>
          <Button variant="outline" onClick={onClose}>
            Cancel
          </Button>
          <Button disabled={finish.isPending} onClick={submit}>
            {where === 'nurses' ? 'Finish and send to the nurses' : 'Finish visit'}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
