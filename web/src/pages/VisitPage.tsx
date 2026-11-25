import {
  AlertCircle,
  ArrowLeft,
  Check,
  History,
  LoaderCircle,
  Pencil,
  Printer,
  RotateCcw,
  Send,
} from 'lucide-react'
import { type ReactNode, useCallback, useEffect, useRef, useState } from 'react'
import {
  Link,
  useBeforeUnload,
  useBlocker,
  useLocation,
  useNavigate,
  useParams,
} from 'react-router'
import { toast } from 'sonner'
import { ConfirmDialog } from '@/components/ConfirmDialog'
import { EditingSection } from '@/components/visit/EditingSection'
import { EditPatientDialog } from '@/components/EditPatientDialog'
import { HandoffView } from '@/components/HandoffView'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardAction, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Textarea } from '@/components/ui/textarea'
import { BillCard } from '@/components/visit/BillCard'
import { ConditionsCard } from '@/components/visit/ConditionsCard'
import { FamilyHistoryCard } from '@/components/visit/FamilyHistoryCard'
import { FieldInput } from '@/components/visit/FieldInput'
import { FillFromTextCard } from '@/components/visit/FillFromTextCard'
import { FinishDialog } from '@/components/visit/FinishDialog'
import { HistoryDialog } from '@/components/visit/HistoryDialog'
import { MedicinesSection } from '@/components/visit/MedicinesSection'
import { PassDialog } from '@/components/visit/PassDialog'
import { PrescriptionSetsCard } from '@/components/visit/PrescriptionSetsCard'
import { PrintDialog } from '@/components/visit/PrintDialog'
import { PatientFieldsCard } from '@/components/visit/PatientFieldsCard'
import { ProceduresSection } from '@/components/visit/ProceduresSection'
import { type Column, RowsSection } from '@/components/visit/RowsSection'
import { ScansCard } from '@/components/visit/ScansCard'
import { TestsSection } from '@/components/visit/TestsSection'
import { VisitSummary } from '@/components/visit/VisitSummary'
import { type Suggestion, withSuggestion } from '@/lib/assist'
import { atLeast, useMe } from '@/lib/auth'
import { SECTION_OF, type SectionName, useEditing } from '@/lib/editing'
import { formatDate } from '@/lib/format'
import { copyLabel, optionsFor, type PrintOptions, wantsCopy } from '@/lib/printing'
import { addRows, useLabTests, useProcedures } from '@/lib/sets'
import {
  type Condition,
  conditionDetails,
  type Content,
  fullContent,
  isEmpty,
  pregnancyText,
  type SaveStatus,
  type Symptom,
  useDiscardVisit,
  useReopenVisit,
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
  const loaded = Boolean(visit.data && form.data)
  const { hash } = useLocation()
  const navigate = useNavigate()
  // The print dialog. It lives here, not in the editor, so it stays open when
  // finishing the visit swaps the editor for the finished view.
  const [printing, setPrinting] = useState<{ options: PrintOptions; afterFinish: boolean }>()

  // A link to one section, e.g. from the Tasks screen, scrolls to it once the visit shows.
  useEffect(() => {
    if (loaded && hash) document.getElementById(hash.slice(1))?.scrollIntoView()
  }, [loaded, hash])

  const error = visit.error ?? form.error
  if (error) return <p className="text-destructive">{error.message}</p>
  if (!visit.data || !form.data || !me) return <p className="text-muted-foreground">Loading…</p>

  // The clinic decides who may write what (D-0010); the visit says what this user may do.
  const { allowed, patient } = visit.data
  const inProgress = visit.data.status === 'in_progress'
  const editable = allowed.write_visit && inProgress
  const canFinish = atLeast(me.role, 'doctor')
  // Whoever may start a visit may discard one that was never finished (D-0011, D-0014).
  const canDiscard = allowed.start_visit && inProgress && !visit.data.completed_at
  // The doctor's choice of a copy, when finishing; otherwise the patient's copy of this visit.
  const chosenCopy = visit.data.patient_copy
  const printChosen = () => setPrinting({ options: optionsFor(chosenCopy), afterFinish: false })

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
              onPrint={(options, afterFinish) => setPrinting({ options, afterFinish })}
            />
          ) : (
            <Card>
              <CardHeader>
                <CardTitle>This visit</CardTitle>
                <CardAction className="flex flex-wrap justify-end gap-2">
                  {canDiscard && (
                    <DiscardVisit
                      visit={visit.data}
                      written={!isEmpty(fullContent(visit.data.content))}
                    />
                  )}
                  {visit.data.can_reopen && <ReopenVisit visitId={visit.data.id} />}
                  <Button variant="outline" size="sm" onClick={printChosen}>
                    <Printer /> Print
                  </Button>
                </CardAction>
                {wantsCopy(visit.data.patient_copy) && (
                  <p className="text-sm text-muted-foreground">
                    Patient's copy: {copyLabel(visit.data.patient_copy).toLowerCase()}
                  </p>
                )}
              </CardHeader>
              <CardContent>
                <VisitSummary
                  content={visit.data.content}
                  visitFields={form.data.visit_fields}
                  results={visit.data.test_results}
                  resultsFor={allowed.write_visit ? visit.data.id : undefined}
                  scansOf={{ patientId: patient.id, visitId: visit.data.id, canAdd: allowed.add_scans }}
                />
              </CardContent>
            </Card>
          )}
        </div>

        <div className="grid gap-6">
          {visit.data.bill && <BillCard visitId={visitId} bill={visit.data.bill} />}
          {visit.data.handoffs.length > 0 && (
            <Card>
              <CardHeader>
                <CardTitle>Passed on</CardTitle>
              </CardHeader>
              <CardContent className="grid gap-4 divide-y [&>*:not(:first-child)]:pt-4">
                {visit.data.handoffs.map((handoff) => (
                  <HandoffView key={handoff.id} handoff={handoff} />
                ))}
              </CardContent>
            </Card>
          )}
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
          <ScansCard
            patientId={patient.id}
            visitId={visitId}
            canAdd={allowed.add_scans}
            canConfirm={canFinish}
          />
          <PastVisits visit={visit.data} form={form.data} />
        </div>
      </div>
      {printing && (
        <PrintDialog
          visitId={visit.data.id}
          initial={printing.options}
          canSeeCost={visit.data.bill !== null}
          {...(printing.afterFinish && {
            title: "Print the patient's copy",
            description: 'The visit is finished. Print the copy now, or save it as a PDF.',
            closeLabel: 'Back to the queue',
          })}
          onClose={() => {
            setPrinting(undefined)
            if (printing.afterFinish) navigate('/queue')
          }}
        />
      )}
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
  const [passing, setPassing] = useState(false)
  const [history, setHistory] = useState(false)
  const inProgress = visit.status === 'in_progress'
  const sentTo = { nurses: 'Sent to the nurses', patient: 'Sent to the patient' }[visit.handoff]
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
        <Badge variant={inProgress ? 'default' : 'secondary'}>
          {inProgress ? (visit.completed_at ? 'Reopened' : 'In progress') : 'Finished'}
        </Badge>
        {sentTo && <Badge variant="outline">{sentTo}</Badge>}
        {canEdit && (
          <Button variant="outline" size="sm" onClick={() => setEditing(true)}>
            <Pencil /> Correct details
          </Button>
        )}
        <Button variant="outline" size="sm" onClick={() => setPassing(true)}>
          <Send /> Pass to someone
        </Button>
        <Button variant="outline" size="sm" onClick={() => setHistory(true)}>
          <History /> History
        </Button>
      </div>
      {editing && <EditPatientDialog patient={patient} onClose={() => setEditing(false)} />}
      {passing && <PassDialog visitId={visit.id} onClose={() => setPassing(false)} />}
      {history && (
        <HistoryDialog
          visitId={visit.id}
          patientId={patient.id}
          onClose={() => setHistory(false)}
        />
      )}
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

const PRESCRIPTION_SECTIONS = ['medicines', 'precautions', 'procedures', 'tests'] as const

function VisitEditor({
  visit,
  form,
  canFinish,
  canDiscard,
  onPrint,
}: {
  visit: Visit
  form: VisitForm
  canFinish: boolean
  canDiscard: boolean
  /** Opens the print dialog; `afterFinish` when the doctor just finished with a copy. */
  onPrint: (options: PrintOptions, afterFinish: boolean) => void
}) {
  // Fields whose typed text can't be saved yet, with the reason.
  const [problems, setProblems] = useState<Record<string, string>>({})
  const invalid = Object.values(problems)[0] ?? null
  const { draft, setDraft, status, dirty, save, halt } = useVisitDraft(
    visit,
    form.visit_fields,
    invalid,
  )
  // The finish dialog, opened once everything is saved.
  const [finishing, setFinishing] = useState(false)
  // Set once the visit is discarded, so leaving doesn't try to save it.
  const discarded = useRef(false)
  // Who is editing which section. Typing in one claims it (D-0016).
  const editing = useEditing(visit.id)

  /** A setter for one part of the draft, e.g. set('notes')('Fever 3 days'). */
  const set =
    <K extends keyof Content>(key: K) =>
    (value: Content[K]) => {
      editing.touch(SECTION_OF[key])
      setDraft((d) => ({ ...d, [key]: value }))
    }

  // Whoever asked gets what was typed here: save first.
  async function passOver(section: SectionName) {
    await save()
    await editing.passOver(section)
  }

  /** One section's wrapper: read-only while someone else has it, and asked for from here. */
  const section = (name: SectionName, children: ReactNode) => (
    <EditingSection section={name} editing={editing} onPassOver={passOver}>
      {children}
    </EditingSection>
  )

  // Suggestions from "fill from text" the doctor accepted (D-0017). A test or a
  // procedure from the clinic's list brings its instructions, as when it is picked.
  const labTests = useLabTests()
  const procedures = useProcedures()
  function addSuggestions(suggestions: Suggestion[]) {
    const instructions = (s: Suggestion) => {
      const list = s.section === 'tests' ? labTests.data : s.section === 'procedures' ? procedures.data : undefined
      return list?.find((item) => item.id === s.list_id)?.instructions ?? ''
    }
    for (const suggestion of suggestions) editing.touch(suggestion.section as SectionName)
    setDraft((d) =>
      suggestions.reduce((content, s) => withSuggestion(content, s, instructions(s)) ?? content, d),
    )
  }

  // A prescription set writes in these sections, so it waits for whoever has one.
  const setsBlockedBy = PRESCRIPTION_SECTIONS.map(editing.heldElsewhere).find(Boolean)?.name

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

  // Save first, so the bill and the nurses' tasks are worked out from what's on screen.
  async function finishVisit() {
    if (invalid) return toast.error(invalid)
    if (!(await save())) return toast.error('The visit is not saved yet. Try again.')
    setFinishing(true)
  }

  // The PDF is made from what is saved, so save first here too.
  async function printVisit() {
    if (invalid) return toast.error(invalid)
    if (!(await save())) return toast.error('The visit is not saved yet. Try again.')
    onPrint(optionsFor('this'), false)
  }

  const symptomColumns: Column<Symptom>[] = [
    { key: 'name', label: 'Symptom', suggestions: form.symptoms },
    { key: 'duration', label: 'Since', placeholder: 'Since (e.g. 3 days)', className: 'w-44' },
  ]

  return (
    <>
      {form.fill_from_text && (
        <FillFromTextCard
          visitId={visit.id}
          draft={draft}
          heldBy={(name) => editing.heldElsewhere(name as SectionName)?.name}
          onAdd={addSuggestions}
        />
      )}
      {form.visit_fields.length > 0 &&
        section(
          'details',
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
                  onChange={(value) => {
                    editing.touch('details')
                    setDraft((d) => {
                      const extra = { ...d.extra }
                      if (value === undefined) delete extra[field.key]
                      else extra[field.key] = value
                      return { ...d, extra }
                    })
                  }}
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
          </Card>,
        )}

      {section(
        'symptoms',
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
        />,
      )}

      {section(
        'notes',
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
        </Card>,
      )}

      <PrescriptionSetsCard
        visit={visit}
        draft={draft}
        canSaveSet={canFinish}
        blockedBy={setsBlockedBy}
        onAdd={(rows, label) => {
          const { added, content } = addRows(draft, rows)
          if (added === 0) return toast.info(`Everything from ${label} is already here`)
          for (const name of PRESCRIPTION_SECTIONS) {
            if (content[name].length !== draft[name].length) editing.touch(name)
          }
          setDraft((d) => addRows(d, rows).content)
          toast.success(`Added ${added} ${added === 1 ? 'row' : 'rows'} from ${label}`)
        }}
      />
      {section(
        'medicines',
        <MedicinesSection
          visitId={visit.id}
          rows={draft.medicines}
          savedUids={new Set((visit.content.medicines ?? []).map((m) => m.uid))}
          extra={draft.extra}
          note={draft.medicines_note}
          onRows={set('medicines')}
          onNote={set('medicines_note')}
        />,
      )}
      {section(
        'precautions',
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
        />,
      )}
      {section(
        'procedures',
        <ProceduresSection
          rows={draft.procedures}
          note={draft.procedures_note}
          onRows={set('procedures')}
          onNote={set('procedures_note')}
        />,
      )}
      {section(
        'tests',
        <TestsSection
          visit={visit}
          rows={draft.tests}
          note={draft.tests_note}
          canWriteResults
          canAddScans={visit.allowed.add_scans}
          onRows={set('tests')}
          onNote={set('tests_note')}
        />,
      )}

      <div className="sticky bottom-0 -mx-4 flex flex-wrap items-center gap-3 border-t bg-background px-4 py-3 sm:mx-0 sm:rounded-lg sm:border">
        <SaveState status={status} onRetry={save} />
        <div className="ml-auto flex items-center gap-3">
          <Button variant="outline" disabled={status.kind === 'conflict'} onClick={printVisit}>
            <Printer /> Print
          </Button>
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
            <Button disabled={finishing || status.kind === 'conflict'} onClick={finishVisit}>
              Finish visit
            </Button>
          ) : (
            <span className="text-sm text-muted-foreground">The doctor finishes the visit.</span>
          )}
        </div>
      </div>
      {finishing && (
        <FinishDialog
          visit={visit}
          otherEditors={editing.otherEditors}
          onClose={() => setFinishing(false)}
          onPrint={(copy) => onPrint(optionsFor(copy), true)}
        />
      )}
    </>
  )
}

/** A doctor reopens a visit finished today, e.g. when the patient is back with a report. */
function ReopenVisit({ visitId }: { visitId: number }) {
  const reopen = useReopenVisit(visitId)
  return (
    <Button
      variant="outline"
      size="sm"
      disabled={reopen.isPending}
      onClick={() =>
        reopen.mutate(undefined, { onSuccess: () => toast.success('Visit reopened') })
      }
    >
      <RotateCcw /> Reopen visit
    </Button>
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
                  scansOf={{
                    patientId: visit.patient.id,
                    visitId: past.id,
                    canAdd: visit.allowed.add_scans,
                  }}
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
