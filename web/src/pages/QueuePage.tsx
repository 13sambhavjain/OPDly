import { Ellipsis, Plus } from 'lucide-react'
import { type ReactNode, useState } from 'react'
import { Link, useNavigate } from 'react-router'
import type { Schemas } from '@/api/client'
import { EditPatientDialog } from '@/components/EditPatientDialog'
import { JoiningControl } from '@/components/JoiningControl'
import { MatchDialog } from '@/components/MatchDialog'
import { WalkInDialog } from '@/components/WalkInDialog'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu'
import { formatClock, formatDate, genderShort } from '@/lib/format'
import { type Token, useQueueToday, useStartVisit, useTokenAction } from '@/lib/queue'
import { cn } from '@/lib/utils'

export function QueuePage() {
  const queue = useQueueToday()
  const [matching, setMatching] = useState<number | null>(null)
  const [addingWalkIn, setAddingWalkIn] = useState(false)
  const [editing, setEditing] = useState<Schemas['PatientOut'] | null>(null)

  if (!queue.data) return <p className="text-muted-foreground">Loading queue…</p>

  const { tokens } = queue.data
  const by = (...statuses: Token['status'][]) => tokens.filter((t) => statuses.includes(t.status))
  // Called patients first, then everyone waiting in token order.
  const waiting = [...by('called'), ...by('waiting')]
  const withDoctor = by('in_visit')
  const setAside = by('skipped', 'missed')
  const finished = by('done', 'cancelled', 'expired')
  const { allowed } = queue.data

  const row = (token: Token) => (
    <TokenRow
      key={token.id}
      token={token}
      allowed={allowed}
      onCheckRecord={() => setMatching(token.id)}
      onEditPatient={() => setEditing(token.patient)}
    />
  )

  return (
    <div className="grid gap-6">
      <div className="flex flex-wrap items-center gap-3">
        <div>
          <h1 className="text-2xl font-semibold">Queue</h1>
          <p className="text-sm text-muted-foreground">
            {queue.data.queue.name} · {formatDate(queue.data.date)}
          </p>
        </div>
        <JoiningControl today={queue.data} />
        <span className="text-sm text-muted-foreground">
          Today's code{' '}
          <span className="font-mono text-base font-semibold text-foreground">
            {queue.data.join_code}
          </span>
        </span>
        <Button className="ml-auto" onClick={() => setAddingWalkIn(true)}>
          <Plus /> Add walk-in
        </Button>
      </div>

      <Section title="Waiting" count={waiting.length}>
        {waiting.length === 0 ? (
          <p className="p-4 text-sm text-muted-foreground">
            No one is waiting. Patients join by scanning the QR code on the clinic screen.
          </p>
        ) : (
          waiting.map(row)
        )}
      </Section>
      {withDoctor.length > 0 && (
        <Section title="With the doctor" count={withDoctor.length}>
          {withDoctor.map(row)}
        </Section>
      )}
      {setAside.length > 0 && (
        <Section title="Skipped or missed" count={setAside.length}>
          {setAside.map(row)}
        </Section>
      )}
      {finished.length > 0 && (
        <details>
          <summary className="cursor-pointer text-sm text-muted-foreground">
            Finished, cancelled or expired ({finished.length})
          </summary>
          <Card className="mt-2 gap-0 py-0">{finished.map(row)}</Card>
        </details>
      )}

      <MatchDialog tokenId={matching} onClose={() => setMatching(null)} />
      <EditPatientDialog
        // A fresh form for each patient opened.
        key={editing?.id}
        patient={editing}
        onClose={() => setEditing(null)}
      />
      <WalkInDialog
        open={addingWalkIn}
        onClose={() => setAddingWalkIn(false)}
        onCreated={(token) => token.match === 'pending' && setMatching(token.id)}
      />
    </div>
  )
}

function Section({ title, count, children }: { title: string; count: number; children: ReactNode }) {
  return (
    <section className="grid gap-2">
      <h2 className="text-sm font-medium text-muted-foreground">
        {title} ({count})
      </h2>
      <Card className="gap-0 divide-y py-0">{children}</Card>
    </section>
  )
}

function TokenRow({
  token,
  allowed,
  onCheckRecord,
  onEditPatient,
}: {
  token: Token
  allowed: Schemas['AllowedOut']
  onCheckRecord: () => void
  onEditPatient: () => void
}) {
  const navigate = useNavigate()
  const action = useTokenAction()
  const startVisit = useStartVisit()
  const busy = action.isPending || startVisit.isPending
  const act = (name: Parameters<typeof action.mutate>[0]['action']) =>
    action.mutate({ tokenId: token.id, action: name })
  const start = () => {
    if (token.match === 'pending') return onCheckRecord()
    startVisit.mutate(token.id, { onSuccess: (visit) => navigate(`/visits/${visit.id}`) })
  }

  const { status } = token
  const menu: { label: string; run: () => void }[] = []
  if (status === 'waiting' || status === 'called') menu.push({ label: 'Skip for now', run: () => act('skip') })
  if (['waiting', 'called', 'skipped', 'missed'].includes(status)) {
    menu.push({ label: 'Cancel token', run: () => act('cancel') })
  }
  if (token.patient && allowed.edit_patient) {
    menu.push({ label: 'Correct patient details', run: onEditPatient })
  }

  return (
    <div
      className={cn(
        'flex flex-wrap items-center gap-x-4 gap-y-2 p-3',
        status === 'called' && 'bg-green-50',
        ['done', 'cancelled', 'expired'].includes(status) && 'opacity-60',
      )}
    >
      <span className="w-12 text-2xl font-semibold tabular-nums">{token.number}</span>
      <div className="min-w-48 flex-1">
        <div className="flex flex-wrap items-center gap-2">
          <span className="font-medium">{token.name}</span>
          <StatusBadge token={token} />
        </div>
        <p className="text-sm text-muted-foreground">
          {[`${token.age} ${genderShort(token.gender)}`, token.place].filter(Boolean).join(' · ')}
          {' · '}
          {token.source === 'qr' ? 'QR' : 'Walk-in'} {formatClock(token.created_at)}
          {token.patient && ` · ${token.patient.clinic_patient_id}`}
        </p>
      </div>

      <div className="flex items-center gap-2">
        {token.match === 'pending' && ['waiting', 'called', 'skipped', 'missed'].includes(status) && (
          <Button size="sm" variant="outline" className="border-amber-400" onClick={onCheckRecord}>
            Check record
          </Button>
        )}
        {status === 'waiting' && allowed.call_patient && (
          <Button size="sm" variant="outline" disabled={busy} onClick={() => act('call')}>
            Call
          </Button>
        )}
        {status === 'called' && (
          <Button size="sm" variant="outline" disabled={busy} onClick={() => act('miss')}>
            Didn't come
          </Button>
        )}
        {(status === 'skipped' || status === 'missed') && (
          <Button size="sm" variant="outline" disabled={busy} onClick={() => act('requeue')}>
            Back to queue
          </Button>
        )}
        {allowed.start_visit && ['waiting', 'called', 'skipped', 'missed'].includes(status) && (
          <Button size="sm" disabled={busy} onClick={start}>
            Start visit
          </Button>
        )}
        {token.visit_id && (status === 'in_visit' || status === 'done') && (
          <Button
            size="sm"
            variant={status === 'in_visit' ? 'default' : 'ghost'}
            nativeButton={false}
            render={<Link to={`/visits/${token.visit_id}`} />}
          >
            Open visit
          </Button>
        )}
        {menu.length > 0 && (
          <DropdownMenu>
            <DropdownMenuTrigger render={<Button size="icon-sm" variant="ghost" aria-label="More" />}>
              <Ellipsis />
            </DropdownMenuTrigger>
            <DropdownMenuContent align="end">
              {menu.map((item) => (
                <DropdownMenuItem key={item.label} onClick={item.run}>
                  {item.label}
                </DropdownMenuItem>
              ))}
            </DropdownMenuContent>
          </DropdownMenu>
        )}
      </div>
    </div>
  )
}

function StatusBadge({ token }: { token: Token }) {
  const labels: Partial<Record<Token['status'], string>> = {
    called: 'Called',
    in_visit: 'With doctor',
    skipped: 'Skipped',
    missed: 'Missed',
    done: 'Done',
    cancelled: 'Cancelled',
    expired: 'Expired',
  }
  return (
    <>
      {labels[token.status] && <Badge variant="secondary">{labels[token.status]}</Badge>}
      {token.handoff === 'nurses' && <Badge variant="outline">Sent to the nurses</Badge>}
      {token.match === 'new' && <Badge variant="outline">New patient</Badge>}
      {token.match === 'pending' && token.visited_before && (
        <Badge variant="outline">Says visited before</Badge>
      )}
    </>
  )
}
