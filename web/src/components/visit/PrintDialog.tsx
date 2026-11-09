import { Download, Printer } from 'lucide-react'
import { type ReactNode, useState } from 'react'
import { Button } from '@/components/ui/button'
import { Checkbox } from '@/components/ui/checkbox'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { Label } from '@/components/ui/label'
import { NativeSelect } from '@/components/ui/native-select'
import {
  EARLIER_CHOICES,
  type Earlier,
  type PrintKind,
  type PrintOptions,
  printUrl,
} from '@/lib/printing'
import { cn } from '@/lib/utils'

type What = PrintKind | 'receipt'

/**
 * Printing a visit (requirements §8): the patient's copy, the full record or
 * the receipt, as an A4 PDF from the server. "Open to print" opens it in a new
 * tab, where the browser prints it; "Download PDF" saves it, for when no
 * printer is connected.
 */
export function PrintDialog({
  visitId,
  initial,
  canSeeCost,
  title = 'Print',
  description,
  closeLabel = 'Close',
  onClose,
}: {
  visitId: number
  initial: PrintOptions
  /** Staff who see the cost can add the receipt. */
  canSeeCost: boolean
  title?: string
  description?: ReactNode
  closeLabel?: string
  onClose: () => void
}) {
  const [what, setWhat] = useState<What>(initial.prescription ? initial.kind : 'receipt')
  const [earlier, setEarlier] = useState<Earlier>(initial.earlier)
  const [receipt, setReceipt] = useState(initial.receipt && canSeeCost)
  const options: PrintOptions =
    what === 'receipt'
      ? { kind: 'patient_copy', earlier: 'none', prescription: false, receipt: true }
      : { kind: what, earlier, prescription: true, receipt }

  const choice = (value: What, label: string, detail: string) => (
    <button
      type="button"
      aria-pressed={what === value}
      onClick={() => setWhat(value)}
      className={cn(
        'grid gap-0.5 rounded-lg border p-3 text-left',
        what === value ? 'border-primary ring-2 ring-primary/30' : 'hover:bg-muted',
      )}
    >
      <span className="text-sm font-medium">{label}</span>
      <span className="text-xs text-muted-foreground">{detail}</span>
    </button>
  )

  return (
    <Dialog open onOpenChange={(open) => !open && onClose()}>
      <DialogContent className="sm:max-w-lg">
        <DialogHeader>
          <DialogTitle>{title}</DialogTitle>
          <DialogDescription>{description ?? 'An A4 page to print or save.'}</DialogDescription>
        </DialogHeader>

        <div className="grid gap-4">
          <div className={cn('grid gap-2', canSeeCost ? 'sm:grid-cols-3' : 'sm:grid-cols-2')}>
            {choice('patient_copy', "Patient's copy", 'Without what the clinic keeps to itself')}
            {choice('full_record', 'Full record', 'Everything, for the clinic')}
            {canSeeCost && choice('receipt', 'Receipt only', 'The bill, and whether it is paid')}
          </div>

          {what !== 'receipt' && (
            <div className="grid gap-3">
              <div className="grid gap-1.5">
                <Label htmlFor="print-earlier">Earlier visits</Label>
                <NativeSelect
                  id="print-earlier"
                  value={earlier}
                  onChange={(e) => setEarlier(e.target.value as Earlier)}
                >
                  {EARLIER_CHOICES.map((c) => (
                    <option key={c.value} value={c.value}>
                      {c.label}
                    </option>
                  ))}
                </NativeSelect>
              </div>
              {canSeeCost && (
                <Label className="font-normal">
                  <Checkbox
                    aria-label="Add the receipt on its own page"
                    checked={receipt}
                    onCheckedChange={(checked) => setReceipt(checked === true)}
                  />
                  Add the receipt on its own page
                </Label>
              )}
            </div>
          )}
        </div>

        <DialogFooter>
          <Button variant="outline" onClick={onClose}>
            {closeLabel}
          </Button>
          <Button
            variant="outline"
            nativeButton={false}
            render={<a href={printUrl(visitId, options, true)} download />}
          >
            <Download /> Download PDF
          </Button>
          <Button
            nativeButton={false}
            render={<a href={printUrl(visitId, options)} target="_blank" rel="noopener" />}
          >
            <Printer /> Open to print
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
