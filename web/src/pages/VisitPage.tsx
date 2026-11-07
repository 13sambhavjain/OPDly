import { AlertCircle, ArrowLeft, Check, LoaderCircle, Pencil } from 'lucide-react'
import { useCallback, useEffect, useRef, useState } from 'react'
import { Link, useBeforeUnload, useBlocker, useNavigate, useParams } from 'react-router'
import { toast } from 'sonner'
import { ConfirmDialog } from '@/components/ConfirmDialog'
import { EditPatientDialog } from '@/components/EditPatientDialog'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardAction, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Textarea } from '@/components/ui/textarea'
import { ConditionsCard } from '@/components/visit/ConditionsCard'
import { FamilyHistoryCard } from '@/components/visit/FamilyHistoryCard'
import { FieldInput } from '@/components/visit/FieldInput'
import { MedicinesSection } from '@/components/visit/MedicinesSection'
import { PrescriptionSetsCard } from '@/components/visit/PrescriptionSetsCard'
import { PatientFieldsCard } from '@/components/visit/PatientFieldsCard'
import { type Column, RowsSection } from '@/components/visit/RowsSection'
import { TestsSection } from '@/components/visit/TestsSection'
import { VisitSummary } from '@/components/visit/VisitSummary'
import { atLeast, useMe } from '@/lib/auth'
import { formatDate } from '@/lib/format'
import { addRows } from '@/lib/sets'
import {
  type Condition,
  conditionDetails,
  type Content,
  fullContent,
  isEmpty,
  type Order,
  pregnancyText,
  type SaveStatus,
  type Symptom,
  useDiscardVisit,
  useFinishVisit,
  useVisit,
  useVisitDraft,
  useVisitForm,
  type Visit,
  type VisitForm,
} from '@/lib/visit'
import { cn } from '@/lib/utils'

/** The visit screen (requirements §3). */
export function VisitPage() {
  const visitId = Number(useParams().visitId)
  const { data: me } = useMe()
  const visit = useVisit(visitId)
  const form = useVisitForm()

  const error = visit.error ?? form.error
  if (error) return <p className="text-destructive">{error.message}</p>
  if (!visit.data || !form.data || !me) return <p className="text-muted-foreground">Loading…</p>

  // The clinic decides who may write what (D-0010); the visit says what this user may do.
  const { allowed, patient } = visit.data
  const inProgress = visit.data.status === 'in_progress'
  const editable = allowed.write_visit && inProgress
  const canFinish = atLeast(me.role, 'doctor')
  // Whoever may start a visit may discard one that isn't finished (D-0011).
  const canDiscard = allowed.start_visit && inProgress

  return (
    <div className="grid gap-6">
      <Link to="/queue" className="flex items-center gap-1 text-sm text-muted-foreground">
        <ArrowLeft className="size-4" /> Queue
      </Link>

      <VisitHeader visit={visit.data} form={form.data} canEdit={allowed.edit_patient} />

      <div className="grid items-start gap-6 lg:grid-cols-3">
        <div className="grid gap-6 lg:col-span-2">
          {editable ? (
            // key: a different visit starts a fresh draft.
            <VisitEditor
              key={visit.data.id}
              visit={visit.data}
              form={form.data}
              canFinish={canFinish}
              canDiscard={canDiscard}
            />
          ) : (
            <Card>
              <CardHeader>
                <CardTitle>This visit</CardTitle>
                {canDiscard && (
                  <CardAction>
                    <DiscardVisit
                      visit={visit.data}
                      written={!isEmpty(fullContent(visit.data.content))}
                    />
                  </CardAction>
                )}
              </CardHeader>
              <CardContent>
                <VisitSummary
                  content={visit.data.content}
                  visitFields={form.data.visit_fields}
                  results={visit.data.test_results}
                  resultsFor={allowed.write_visit ? visit.data.id : undefined}
                />
              </CardContent>
            </Card>
          )}
        </div>

        <div className="grid gap-6">
          <ConditionsCard
            visitId={visitId}
            patient={patient}
            form={form.data}
            canEdit={allowed.write_history}
          />
          <FamilyHistoryCard
            visitId={visitId}
            patient={patient}
            form={form.data}
            canEdit={allowed.write_history}
          />
          <PatientFieldsCard
            visitId={visitId}
            patient={patient}
            form={form.data}
            canEdit={allowed.edit_patient}
          />
          <PastVisits visit={visit.data} form={form.data} />
        </div>
      </div>
    </div>
  )
}

/** Name, age, gender and ID, with the patient's ongoing conditions beside them. */
function VisitHeader({
  visit,
  form,
  canEdit,
}: {
  visit: Visit
  form: VisitForm
  canEdit: boolean
}) {
  const { patient } = visit
  const ongoing = patient.conditions.filter((c) => !c.ended_on)
  const [editing, setEditing] = useState(false)
  return (
    <div className="grid gap-2">
      <div className="flex flex-wrap items-end gap-x-6 gap-y-2">
        <div>
          <h1 className="text-2xl font-semibold">{patient.name}</h1>
          <p className="text-muted-foreground">
            {patient.age} · <span className="capitalize">{patient.gender}</span> ·{' '}
            {patient.clinic_patient_id}
            {patient.place && ` · ${patient.place}`}
            {patient.phone && ` · ${patient.phone}`}
          </p>
        </div>
        {visit.token_number && <Badge variant="outline">Token {visit.token_number}</Badge>}
        <Badge variant={visit.status === 'in_progress' ? 'default' : 'secondary'}>
          {visit.status === 'in_progress' ? 'In progress' : 'Finished'}
        </Badge>
        {canEdit && (
          <Button variant="outline" size="sm" onClick={() => setEditing(true)}>
            <Pencil /> Correct details
          </Button>
        )}
      </div>
      {editing && <EditPatientDialog patient={patient} onClose={() => setEditing(false)} />}
      {ongoing.length > 0 && (
        <div className="flex flex-wrap gap-1.5">
          {ongoing.map((c) => {
            const details = c.pregnancy
              ? `${c.pregnancy.weeks} w ${c.pregnancy.days} d`
              : conditionDetails(c, form)
                  .map((detail) => detail.value)
                  .join(', ')
            return (
              <Badge key={c.id} variant={c.highlight ? 'destructive' : 'secondary'}>
                {details ? `${c.label}: ${details}` : c.label}
              </Badge>
            )
          })}
        </div>
      )}
    </div>
  )
}

function VisitEditor({
  visit,
  form,
  canFinish,
  canDiscard,
}: {
  visit: Visit
  form: VisitForm
  canFinish: boolean
  canDiscard: boolean
}) {
  const navigate = useNavigate()
  // Fields whose typed text can't be saved yet, with the reason.
  const [problems, setProblems] = useState<Record<string, string>>({})
  const invalid = Object.values(problems)[0] ?? null
  const { draft, setDraft, status, dirty, save, halt } = useVisitDraft(
    visit,
    form.visit_fields,
    invalid,
  )
  const finish = useFinishVisit(visit.id)
  // Set once the visit is discarded, so leaving doesn't try to save it.
  const discarded = useRef(false)

  /** A setter for one part of the draft, e.g. set('notes')('Fever 3 days'). */
  const set =
    <K extends keyof Content>(key: K) =>
    (value: Content[K]) =>
      setDraft((d) => ({ ...d, [key]: value }))

  // Leaving the screen saves first. If that fails, ask before dropping changes.
  const blocker = useBlocker(
    ({ currentLocation, nextLocation }) =>
      dirty &&
      !discarded.current &&
      status.kind !== 'conflict' &&
      currentLocation.pathname !== nextLocation.pathname,
  )
  const leaving = useRef(false)
  useEffect(() => {
    if (blocker.state !== 'blocked' || leaving.current) return
    leaving.current = true
    ;(async () => {
      const saved = !invalid && (await save())
      if (saved || window.confirm('Some changes are not saved. Leave anyway?')) blocker.proceed()
      else blocker.reset()
      leaving.current = false
    })()
  }, [blocker, invalid, save])
  // Closing the tab or reloading: the browser asks.
  useBeforeUnload(
    useCallback(
      (event: BeforeUnloadEvent) => {
        if (dirty && !discarded.current) event.preventDefault()
      },
      [dirty],
    ),
  )

  async function finishVisit() {
    if (invalid) return toast.error(invalid)
    if (!(await save())) return toast.error('The visit is not saved yet. Try again.')
    finish.mutate(undefined, {
      onSuccess: () => {
        toast.success('Visit finished')
        navigate('/queue')
      },
    })
  }

  const symptomColumns: Column<Symptom>[] = [
    { key: 'name', label: 'Symptom', suggestions: form.symptoms },
    { key: 'duration', label: 'Since', placeholder: 'Since (e.g. 3 days)', className: 'w-44' },
  ]
  const orderColumns = (label: string): Column<Order>[] => [
    { key: 'name', label },
    { key: 'note', label: 'Note', className: 'w-full sm:w-56' },
  ]

  return (
    <>
      {form.visit_fields.length > 0 && (
        <Card>
          <CardHeader>
            <CardTitle>Visit details</CardTitle>
          </CardHeader>
          <CardContent className="grid grid-cols-[repeat(auto-fill,minmax(8rem,1fr))] gap-3">
            {form.visit_fields.map((field) => (
              <FieldInput
                key={field.key}
                field={field}
                value={draft.extra[field.key]}
                onChange={(value) =>
                  setDraft((d) => {
                    const extra = { ...d.extra }
                    if (value === undefined) delete extra[field.key]
                    else extra[field.key] = value
                    return { ...d, extra }
                  })
                }
                onProblem={(message) =>
                  setProblems((p) => {
                    const next = { ...p }
                    if (message) next[field.key] = message
                    else delete next[field.key]
                    return next
                  })
                }
              />
            ))}
          </CardContent>
        </Card>
      )}

      <RowsSection
        id="symptoms"
        title="Symptoms"
        rows={draft.symptoms}
        columns={symptomColumns}
        blank={{ name: '', duration: '' }}
        addLabel="Add symptom"
        note={draft.symptoms_note}
        onRows={set('symptoms')}
        onNote={set('symptoms_note')}
      />

      <Card>
        <CardHeader>
          <CardTitle>Analysis and notes</CardTitle>
        </CardHeader>
        <CardContent>
          <Textarea
            aria-label="Analysis and notes"
            rows={4}
            placeholder="Findings, diagnosis, advice…"
            value={draft.notes}
            onChange={(e) => set('notes')(e.target.value)}
          />
        </CardContent>
      </Card>

      <PrescriptionSetsCard
        visit={visit}
        draft={draft}
        canSaveSet={canFinish}
        onAdd={(rows, label) => {
          const { added } = addRows(draft, rows)
          if (added === 0) return toast.info(`Everything from ${label} is already here`)
          setDraft((d) => addRows(d, rows).content)
          toast.success(`Added ${added} ${added === 1 ? 'row' : 'rows'} from ${label}`)
        }}
      />
      <MedicinesSection
        visitId={visit.id}
        rows={draft.medicines}
        extra={draft.extra}
        note={draft.medicines_note}
        onRows={set('medicines')}
        onNote={set('medicines_note')}
      />
      <RowsSection
        id="precautions"
        title="Precautions"
        rows={draft.precautions}
        columns={[{ key: 'name', label: 'Precaution' }]}
        blank={{ name: '', note: '' }}
        addLabel="Add precaution"
        note={draft.precautions_note}
        onRows={set('precautions')}
        onNote={set('precautions_note')}
      />
      <RowsSection
        id="procedures"
        title="Procedures"
        rows={draft.procedures}
        columns={orderColumns('Procedure')}
        blank={{ name: '', note: '' }}
        addLabel="Add procedure"
        note={draft.procedures_note}
        onRows={set('procedures')}
        onNote={set('procedures_note')}
      />
      <TestsSection
        visit={visit}
        rows={draft.tests}
        note={draft.tests_note}
        canWriteResults
        onRows={set('tests')}
        onNote={set('tests_note')}
      />

      <div className="sticky bottom-0 -mx-4 flex flex-wrap items-center gap-3 border-t bg-background px-4 py-3 sm:mx-0 sm:rounded-lg sm:border">
        <SaveState status={status} onRetry={save} />
        <div className="ml-auto flex items-center gap-3">
          {canDiscard && (
            <DiscardVisit
              visit={visit}
              written={!isEmpty(draft)}
              onDiscarded={() => {
                discarded.current = true
                halt()
              }}
            />
          )}
          {canFinish ? (
            <Button disabled={finish.isPending || status.kind === 'conflict'} onClick={finishVisit}>
              Finish visit
            </Button>
          ) : (
            <span className="text-sm text-muted-foreground">The doctor finishes the visit.</span>
          )}
        </div>
      </div>
    </>
  )
}

/**
 * For a patient who left before the checkup (D-0011). It asks first when
 * anything was written, because the visit is deleted for good.
 */
function DiscardVisit({
  visit,
  written,
  onDiscarded,
}: {
  visit: Visit
  written: boolean
  onDiscarded?: () => void
}) {
  const navigate = useNavigate()
  const discard = useDiscardVisit(visit.id)
  const [asking, setAsking] = useState(false)
  const token = visit.token_number ? `Token ${visit.token_number}` : 'The token'

  function run() {
    discard.mutate(undefined, {
      onSuccess: () => {
        onDiscarded?.()
        toast.success(`Visit discarded. ${token} is marked missed.`)
        navigate('/queue')
      },
    })
  }

  return (
    <>
      <Button
        variant="ghost"
        className="text-destructive"
        disabled={discard.isPending}
        onClick={() => (written ? setAsking(true) : run())}
      >
        Discard visit
      </Button>
      {asking && (
        <ConfirmDialog
          title="Discard this visit?"
          confirmLabel="Discard for good"
          busy={discard.isPending}
          onClose={() => setAsking(false)}
          onConfirm={run}
        >
          <p>Everything written in it is deleted, and it can't be undone.</p>
          <p>
            {token} goes back to missed, so the patient can rejoin the queue. Special conditions and
            family history stay on the patient's record.
          </p>
        </ConfirmDialog>
      )}
    </>
  )
}

function SaveState({ status, onRetry }: { status: SaveStatus; onRetry: () => void }) {
  const muted = 'flex items-center gap-1.5 text-sm text-muted-foreground'
  switch (status.kind) {
    case 'saved':
      return (
        <span className={muted}>
          <Check className="size-4" /> Saved
        </span>
      )
    case 'unsaved':
      return <span className={muted}>Unsaved changes</span>
    case 'saving':
      return (
        <span className={muted}>
          <LoaderCircle className="size-4 animate-spin" /> Saving…
        </span>
      )
    default:
      return (
        <span role="alert" className={cn(muted, 'text-destructive')}>
          <AlertCircle className="size-4 shrink-0" />
          <span>
            {status.kind === 'invalid' ? `Not saved: ${status.message}` : status.message}
          </span>
          {status.kind === 'error' && (
            <Button variant="outline" size="xs" onClick={onRetry}>
              Retry
            </Button>
          )}
          {status.kind === 'conflict' && (
            <Button variant="outline" size="xs" onClick={() => window.location.reload()}>
              Reload
            </Button>
          )}
        </span>
      )
  }
}

/** Earlier visits of this patient, newest first. The latest one starts open. */
function PastVisits({ visit, form }: { visit: Visit; form: VisitForm }) {
  return (
    <Card>
      <CardHeader>
        <CardTitle>Past visits</CardTitle>
      </CardHeader>
      <CardContent className="grid gap-3">
        {visit.past_visits.length === 0 && (
          <p className="text-sm text-muted-foreground">First visit.</p>
        )}
        {visit.past_visits.map((past, index) => {
          const symptoms = (past.content.symptoms ?? []).map((s) => s.name).join(', ')
          return (
            <details key={past.id} open={index === 0} className="group rounded-lg border p-3">
              <summary className="cursor-pointer list-none">
                <p className="text-sm font-medium">
                  {formatDate(past.started_at)}
                  {past.doctor_name && (
                    <span className="font-normal text-muted-foreground"> · {past.doctor_name}</span>
                  )}
                </p>
                {symptoms && (
                  <p className="truncate text-sm text-muted-foreground group-open:hidden">
                    {symptoms}
                  </p>
                )}
              </summary>
              <div className="mt-3 grid gap-3">
                <PastHistory
                  conditions={past.conditions}
                  familyHistory={past.family_history}
                  form={form}
                />
                <VisitSummary
                  content={past.content}
                  visitFields={form.visit_fields}
                  results={past.test_results}
                  // The patient often brings an earlier test's report to a later visit.
                  resultsFor={visit.allowed.write_visit ? past.id : undefined}
                />
              </div>
            </details>
          )
        })}
      </CardContent>
    </Card>
  )
}

/** The patient's history as it stood on a past visit's date (D-0011). */
function PastHistory({
  conditions,
  familyHistory,
  form,
}: {
  conditions: Condition[]
  familyHistory: Visit['past_visits'][number]['family_history']
  form: VisitForm
}) {
  if (conditions.length === 0 && familyHistory.length === 0) return null
  const conditionText = (c: Condition) => {
    const details = c.pregnancy
      ? [pregnancyText(c.pregnancy)]
      : conditionDetails(c, form).map((d) => d.value)
    const text = details.length > 0 ? `${c.label}: ${details.join(', ')}` : c.label
    return c.ended_on ? `${text} (ended ${formatDate(c.ended_on)})` : text
  }
  return (
    <div className="grid gap-0.5">
      <p className="text-xs font-medium tracking-wide text-muted-foreground uppercase">
        History on this date
      </p>
      {conditions.length > 0 && (
        <p className="text-sm">{conditions.map(conditionText).join(' · ')}</p>
      )}
      {familyHistory.length > 0 && (
        <p className="text-sm text-muted-foreground">
          Family: {familyHistory.map((f) => `${f.condition} (${f.relation_label})`).join(', ')}
        </p>
      )}
    </div>
  )
}
