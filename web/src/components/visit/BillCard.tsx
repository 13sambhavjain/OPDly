import { Lock, LockOpen } from 'lucide-react'
import { type FormEvent, useState } from 'react'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardAction, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Checkbox } from '@/components/ui/checkbox'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { type Bill, useBillActions } from '@/lib/billing'
import { formatClock, formatMoney } from '@/lib/format'

/** A visit's bill on the visit screen (requirements §7). */
export function BillCard({ visitId, bill }: { visitId: number; bill: Bill }) {
  return (
    <Card>
      <CardHeader>
        <CardTitle>Bill</CardTitle>
        {bill.locked && (
          <CardAction>
            <Badge variant="secondary">
              <Lock /> Locked
            </Badge>
          </CardAction>
        )}
      </CardHeader>
      <CardContent>
        <BillDetails visitId={visitId} bill={bill} />
      </CardContent>
    </Card>
  )
}

/**
 * The lines, the total, and what this user may do with them: change the
 * total, lock it (doctors), and mark the cash collected. Also shown when the
 * doctor finishes the visit, and on the Tasks screen.
 */
export function BillDetails({
  visitId,
  bill,
  showLines = true,
}: {
  visitId: number
  bill: Bill
  showLines?: boolean
}) {
  const actions = useBillActions(visitId)
  const [editing, setEditing] = useState(false)
  const [amount, setAmount] = useState('')
  const busy = actions.total.isPending || actions.lock.isPending || actions.collected.isPending
  // The total was typed, locked or collected, and the rows have changed since.
  const differs = bill.total !== bill.calculated

  function saveTotal(event: FormEvent) {
    event.preventDefault()
    if (amount.trim() === '') return
    actions.total.mutate(amount.trim(), { onSuccess: () => setEditing(false) })
  }

  return (
    <div className="grid gap-3 text-sm">
      {showLines && (
        <div className="grid gap-1">
          {bill.lines.length === 0 && (
            <p className="text-muted-foreground">Nothing with a price yet.</p>
          )}
          {bill.lines.map((line, i) => (
            <div key={i} className="flex justify-between gap-3">
              <span>{line.name}</span>
              <span className="tabular-nums">{formatMoney(line.price)}</span>
            </div>
          ))}
          {bill.unpriced.length > 0 && (
            <p className="text-xs text-muted-foreground">
              Not on the bill (no price on the clinic's list): {bill.unpriced.join(', ')}
            </p>
          )}
        </div>
      )}

      <div className="grid gap-1 border-t pt-2">
        {editing ? (
          <form className="flex items-center gap-2" onSubmit={saveTotal}>
            <Label htmlFor={`total-${visitId}`} className="shrink-0">
              Total ₹
            </Label>
            <Input
              id={`total-${visitId}`}
              type="number"
              inputMode="decimal"
              min={0}
              step="0.01"
              autoFocus
              // Typing replaces the total shown.
              onFocus={(e) => e.target.select()}
              className="h-8 w-28"
              value={amount}
              onChange={(e) => setAmount(e.target.value)}
            />
            <Button type="submit" size="sm" disabled={busy || amount.trim() === ''}>
              Save
            </Button>
            <Button type="button" size="sm" variant="ghost" onClick={() => setEditing(false)}>
              Cancel
            </Button>
          </form>
        ) : (
          <div className="flex items-center justify-between gap-3">
            <span className="font-medium">Total</span>
            <span className="flex items-center gap-2">
              {bill.can_change && (
                <Button
                  size="xs"
                  variant="outline"
                  onClick={() => {
                    setAmount(String(Number(bill.total)))
                    setEditing(true)
                  }}
                >
                  Change
                </Button>
              )}
              <span className="text-base font-semibold tabular-nums">
                {formatMoney(bill.total)}
              </span>
            </span>
          </div>
        )}
        {bill.changed_by && (
          <p className="text-xs text-muted-foreground">Changed by {bill.changed_by}</p>
        )}
        {differs && (
          <p className="flex flex-wrap items-center gap-2 text-xs text-amber-700">
            The rows now add up to {formatMoney(bill.calculated)}.
            {bill.can_change && (
              <Button
                size="xs"
                variant="outline"
                disabled={busy}
                onClick={() => actions.total.mutate(null)}
              >
                Use {formatMoney(bill.calculated)}
              </Button>
            )}
          </p>
        )}
      </div>

      <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
        <Label className="font-normal">
          <Checkbox
            aria-label="Cash collected"
            checked={bill.collected}
            disabled={busy || !bill.can_collect}
            onCheckedChange={(checked) => actions.collected.mutate(checked === true)}
          />
          Cash collected
          {bill.collected && bill.collected_at && (
            <span className="text-xs text-muted-foreground">
              ({bill.collected_by}, {formatClock(bill.collected_at)})
            </span>
          )}
        </Label>
        {bill.can_lock ? (
          <Button
            size="xs"
            variant="outline"
            disabled={busy}
            onClick={() => actions.lock.mutate(!bill.locked)}
          >
            {bill.locked ? (
              <>
                <LockOpen /> Unlock the total
              </>
            ) : (
              <>
                <Lock /> Lock the total
              </>
            )}
          </Button>
        ) : (
          bill.locked && (
            <span className="text-xs text-muted-foreground">Locked by {bill.locked_by}</span>
          )
        )}
      </div>
    </div>
  )
}
