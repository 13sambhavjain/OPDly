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
import { NativeSelect } from '@/components/ui/native-select'
import { BillDetails } from '@/components/visit/BillCard'
import { RecipientSelect } from '@/components/visit/PassDialog'
import { formatMoney } from '@/lib/format'
import {
  COPY_CHOICES,
  type CopyChoice,
  rememberCopy,
  rememberedCopy,
  wantsCopy,
} from '@/lib/printing'
import { useFinishVisit, type Visit } from '@/lib/visit'
import { cn } from '@/lib/utils'

type Where = 'nurses' | 'patient'

/**
 * Finishing a visit (requirements §6, §7, §8): the bill, with the cash marked
 * collected if the doctor took it, where the patient goes next, and whether
 * they get a printed copy. The doctor chooses each time; the nurses are offered
 * first when there is something for them to give, do or explain.
 *
 * A patient going straight home with a copy: `onPrint` opens the print dialog
 * on the finished visit. Sent to the nurses, they print it from the Tasks screen.
 */
export function FinishDialog({
  visit,
  otherEditors,
  onClose,
  onPrint,
}: {
  visit: Visit
  /** Who else is editing this visit right now. */
  otherEditors: string[]
  onClose: () => void
  onPrint: (copy: CopyChoice) => void
}) {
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
  // The doctor's usual choice on this device.
  const [copy, setCopy] = useState<CopyChoice>(rememberedCopy)
  const { bill } = visit
  const printNow = where === 'patient' && wantsCopy(copy)

  function submit() {
    rememberCopy(copy)
    finish.mutate(
      {
        handoff: where,
        to_user_id: where === 'nurses' ? toUser : null,
        message,
        patient_copy: copy,
      },
      {
        onSuccess: () => {
          toast.success(
            where === 'nurses' ? 'Visit finished, sent to the nurses' : 'Visit finished',
          )
          if (printNow) onPrint(copy)
          else navigate('/queue')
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
          {otherEditors.length > 0 && (
            <p
              role="alert"
              className="rounded-lg border border-amber-300 bg-amber-50 px-3 py-2 text-sm text-amber-950 dark:border-amber-800 dark:bg-amber-950 dark:text-amber-100"
            >
              {otherEditors.join(', ')} {otherEditors.length === 1 ? 'is' : 'are'} still editing
              this visit. Anything not saved yet won't be kept.
            </p>
          )}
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

          <div className="grid gap-1.5">
            <Label htmlFor="finish-copy">Patient's copy</Label>
            <NativeSelect
              id="finish-copy"
              value={copy}
              onChange={(e) => setCopy(e.target.value as CopyChoice)}
            >
              {COPY_CHOICES.map((c) => (
                <option key={c.value} value={c.value}>
                  {c.label}
                </option>
              ))}
            </NativeSelect>
            {where === 'nurses' && wantsCopy(copy) && (
              <p className="text-xs text-muted-foreground">
                The nurses print it from their Tasks screen.
              </p>
            )}
          </div>
        </div>

        <DialogFooter>
          <Button variant="outline" onClick={onClose}>
            Cancel
          </Button>
          <Button disabled={finish.isPending} onClick={submit}>
            {where === 'nurses'
              ? 'Finish and send to the nurses'
              : printNow
                ? 'Finish and print'
                : 'Finish visit'}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
