import { Printer } from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router'
import { HandoffView } from '@/components/HandoffView'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { BillDetails } from '@/components/visit/BillCard'
import { PrintDialog } from '@/components/visit/PrintDialog'
import { useMe } from '@/lib/auth'
import { formatMoney, genderShort } from '@/lib/format'
import { type HandoffItem, useHandoffs } from '@/lib/handoffs'
import { copyLabel, optionsFor, wantsCopy } from '@/lib/printing'

/**
 * The nurses' task list (requirements §6), and anything passed to the
 * logged-in user (D-0014). Doctors see the nurses' list too.
 */
export function TasksPage() {
  const { data: me } = useMe()
  const handoffs = useHandoffs()
  if (handoffs.error) return <p className="text-destructive">{handoffs.error.message}</p>
  if (!handoffs.data || !me) return <p className="text-muted-foreground">Loading…</p>

  const items = handoffs.data
  const forMe = items.filter((i) => !i.done && i.for_me)
  const forNurses = items.filter((i) => !i.done && i.to_user_id === null)
  const done = items.filter((i) => i.done)

  return (
    <div className="grid max-w-3xl gap-6">
      <div>
        <h1 className="text-2xl font-semibold">Tasks</h1>
        <p className="text-sm text-muted-foreground">
          Patients sent to the nurses, and anything passed to you. Tick each task as it's done.
        </p>
      </div>

      <Group title="For you" items={forMe} empty="Nothing is passed to you by name." />
      <Group
        title="For the nurses"
        items={forNurses}
        empty="Nothing for the nurses right now."
        shown={me.role === 'nurse' || forNurses.length > 0}
      />
      {done.length > 0 && (
        <details>
          <summary className="cursor-pointer text-sm text-muted-foreground">
            Done today ({done.length})
          </summary>
          <div className="mt-2 grid gap-3">
            {done.map((item) => (
              <Item key={item.id} item={item} />
            ))}
          </div>
        </details>
      )}
    </div>
  )
}

function Group({
  title,
  items,
  empty,
  shown = true,
}: {
  title: string
  items: HandoffItem[]
  empty: string
  shown?: boolean
}) {
  if (!shown) return null
  return (
    <section className="grid gap-2">
      <h2 className="text-sm font-medium text-muted-foreground">
        {title} ({items.length})
      </h2>
      {items.length === 0 ? (
        <p className="text-sm text-muted-foreground">{empty}</p>
      ) : (
        items.map((item) => <Item key={item.id} item={item} />)
      )}
    </section>
  )
}

/** Sections that are on the visit screen under their own heading, for a direct link. */
const ANCHORS: Partial<Record<HandoffItem['section'], string>> = {
  symptoms: 'symptoms',
  medicines: 'medicines',
  precautions: 'precautions',
  procedures: 'procedures',
  tests: 'tests',
}

function Item({ item }: { item: HandoffItem }) {
  const anchor = ANCHORS[item.section]
  const [printing, setPrinting] = useState(false)
  // The doctor asked for a printed copy when sending the patient here (requirements §8).
  const copyWanted = item.at_finish && wantsCopy(item.patient_copy)
  return (
    <Card className="gap-3">
      <CardHeader>
        <CardTitle className="flex flex-wrap items-center gap-2 text-base">
          {item.token_number !== null && (
            <span className="text-xl font-semibold tabular-nums">{item.token_number}</span>
          )}
          <span>{item.patient_name}</span>
          <span className="text-sm font-normal text-muted-foreground">
            {item.patient_age} {genderShort(item.patient_gender)} · {item.clinic_patient_id}
          </span>
          {item.visit_status === 'in_progress' && (
            <Badge variant="secondary">With the doctor</Badge>
          )}
          {item.bill && !item.bill.collected && (
            <Badge variant="outline">To collect: {formatMoney(item.bill.total)}</Badge>
          )}
        </CardTitle>
      </CardHeader>
      <CardContent className="grid gap-4">
        <HandoffView
          handoff={item}
          actions={
            <>
              <Button
                size="sm"
                variant="outline"
                nativeButton={false}
                render={<Link to={`/visits/${item.visit_id}${anchor ? `#${anchor}` : ''}`} />}
              >
                Open visit
              </Button>
              {item.at_finish && (
                <Button size="sm" variant="outline" onClick={() => setPrinting(true)}>
                  <Printer /> {copyWanted ? "Print patient's copy" : 'Print'}
                </Button>
              )}
              {copyWanted && (
                <span className="text-xs text-muted-foreground">
                  {copyLabel(item.patient_copy)}
                </span>
              )}
            </>
          }
        />
        {printing && (
          <PrintDialog
            visitId={item.visit_id}
            initial={optionsFor(item.patient_copy)}
            canSeeCost={item.bill !== null}
            onClose={() => setPrinting(false)}
          />
        )}
        {item.bill && (
          <details className="rounded-lg border p-3">
            <summary className="cursor-pointer text-sm font-medium">
              Bill: {formatMoney(item.bill.total)}
              {item.bill.collected && ' · collected'}
            </summary>
            <div className="mt-3">
              <BillDetails visitId={item.visit_id} bill={item.bill} />
            </div>
          </details>
        )}
      </CardContent>
    </Card>
  )
}
