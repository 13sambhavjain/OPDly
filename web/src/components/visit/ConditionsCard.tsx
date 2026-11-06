import { Ellipsis, Plus } from 'lucide-react'
import { useState } from 'react'
import { toast } from 'sonner'
import { ConfirmDialog } from '@/components/ConfirmDialog'
import { Button } from '@/components/ui/button'
import { Card, CardAction, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { NativeSelect } from '@/components/ui/native-select'
import { FieldInput } from '@/components/visit/FieldInput'
import { formatDate, todayIso } from '@/lib/format'
import {
  type Condition,
  type ConditionDef,
  conditionDetails,
  onlyFields,
  type PatientRecord,
  pregnancyText,
  usePatientHistory,
  type Values,
  type VisitForm,
} from '@/lib/visit'
import { cn } from '@/lib/utils'

const OTHER = '__other'

/** Special conditions, such as pregnancy or a drug allergy. They belong to the patient. */
export function ConditionsCard({
  visitId,
  patient,
  form,
  canEdit,
}: {
  visitId: number
  patient: PatientRecord
  form: VisitForm
  canEdit: boolean
}) {
  const history = usePatientHistory(visitId, patient.id)
  // null: closed; 'new': adding; a condition: editing that one.
  const [dialog, setDialog] = useState<Condition | 'new' | null>(null)
  const [deleting, setDeleting] = useState<Condition | null>(null)
  const ongoing = patient.conditions.filter((c) => !c.ended_on)
  const ended = patient.conditions.filter((c) => c.ended_on)

  function row(condition: Condition) {
    const definition = form.conditions.find((c) => c.key === condition.key)
    const menu = [
      { label: 'Edit', run: () => setDialog(condition) },
      !condition.ended_on && {
        label: 'Mark ended today',
        run: () =>
          history.updateCondition.mutate(
            {
              id: condition.id,
              values: onlyFields(condition.values, definition?.fields ?? []),
              note: condition.note,
              ended_on: todayIso(),
            },
            { onSuccess: () => toast.success(`${condition.label} marked ended`) },
          ),
      },
      { label: 'Delete (added by mistake)', run: () => setDeleting(condition) },
    ].filter((item) => item !== false)

    return (
      <div key={condition.id} className="flex items-start gap-2">
        <div className="min-w-0 flex-1">
          <p
            className={cn(
              'font-medium',
              condition.highlight && !condition.ended_on && 'text-destructive',
            )}
          >
            {condition.label}
          </p>
          {conditionDetails(condition, form).map((detail) => (
            <p key={detail.label} className="text-sm">
              {detail.label}: {detail.value}
            </p>
          ))}
          {condition.pregnancy && (
            <p className="text-sm">{pregnancyText(condition.pregnancy)}</p>
          )}
          {condition.pregnancy?.warning && (
            <p className="text-sm text-destructive">{condition.pregnancy.warning}</p>
          )}
          {condition.note && <p className="text-sm text-muted-foreground">{condition.note}</p>}
          <p className="text-xs text-muted-foreground">
            {condition.ended_on
              ? `Ended ${formatDate(condition.ended_on)}`
              : `Added ${formatDate(condition.recorded_at)} by ${condition.recorded_by}`}
          </p>
        </div>
        {canEdit && (
          <DropdownMenu>
            <DropdownMenuTrigger
              render={
                <Button size="icon-sm" variant="ghost" aria-label={`${condition.label} actions`} />
              }
            >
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
    )
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle>Special conditions</CardTitle>
        {canEdit && (
          <CardAction>
            <Button variant="outline" size="sm" onClick={() => setDialog('new')}>
              <Plus /> Add
            </Button>
          </CardAction>
        )}
      </CardHeader>
      <CardContent className="grid gap-3">
        {ongoing.length === 0 && <p className="text-sm text-muted-foreground">None recorded.</p>}
        {ongoing.map(row)}
        {ended.length > 0 && (
          <details className="text-sm">
            <summary className="cursor-pointer text-muted-foreground">Ended ({ended.length})</summary>
            <div className="mt-2 grid gap-3">{ended.map(row)}</div>
          </details>
        )}
      </CardContent>
      {deleting && (
        <ConfirmDialog
          title={`Delete ${deleting.label}?`}
          confirmLabel="Delete for good"
          busy={history.deleteCondition.isPending}
          onClose={() => setDeleting(null)}
          onConfirm={() =>
            history.deleteCondition.mutate(deleting.id, {
              onSuccess: () => {
                toast.success(`${deleting.label} deleted`)
                setDeleting(null)
              },
            })
          }
        >
          <p>
            Only for an entry made by mistake. It is removed from this patient's record and from
            every past visit, and it can't be undone.
          </p>
          {!deleting.ended_on && <p>If the condition is over, mark it ended instead.</p>}
        </ConfirmDialog>
      )}
      {dialog && (
        <ConditionDialog
          // A fresh dialog (and fresh inputs) for each condition opened.
          key={dialog === 'new' ? 'new' : dialog.id}
          condition={dialog === 'new' ? null : dialog}
          form={form}
          history={history}
          onClose={() => setDialog(null)}
        />
      )}
    </Card>
  )
}

function ConditionDialog({
  condition,
  form,
  history,
  onClose,
}: {
  condition: Condition | null
  form: VisitForm
  history: ReturnType<typeof usePatientHistory>
  onClose: () => void
}) {
  const [key, setKey] = useState(condition?.key ?? '')
  const [label, setLabel] = useState('')
  const [values, setValues] = useState<Values>(condition?.values ?? {})
  const [note, setNote] = useState(condition?.note ?? '')
  const [endedOn, setEndedOn] = useState(condition?.ended_on ?? '')
  const [problems, setProblems] = useState<Record<string, string>>({})

  const definition: ConditionDef | undefined = form.conditions.find((c) => c.key === key)
  const typed = !condition && key === OTHER
  const busy = history.addCondition.isPending || history.updateCondition.isPending
  const missing = (definition?.fields ?? []).some((f) => f.required && values[f.key] === undefined)
  const ready = (condition ? true : typed ? label.trim() !== '' : Boolean(definition)) && !missing

  function submit() {
    if (condition) {
      history.updateCondition.mutate(
        {
          id: condition.id,
          values: onlyFields(values, definition?.fields ?? []),
          note,
          ended_on: endedOn || null,
        },
        { onSuccess: onClose },
      )
    } else if (typed) {
      history.addCondition.mutate({ key: '', label, note }, { onSuccess: onClose })
    } else {
      history.addCondition.mutate({ key, label: '', values, note }, { onSuccess: onClose })
    }
  }

  return (
    <Dialog open onOpenChange={(open) => !open && onClose()}>
      <DialogContent className="sm:max-w-md">
        <DialogHeader>
          <DialogTitle>{condition ? condition.label : 'Add a special condition'}</DialogTitle>
          <DialogDescription>Kept on the patient's record for every visit.</DialogDescription>
        </DialogHeader>
        <div className="grid gap-4">
          {!condition && (
            <div className="grid gap-1.5">
              <Label htmlFor="condition-key">Condition</Label>
              <NativeSelect
                id="condition-key"
                autoFocus
                value={key}
                onChange={(e) => {
                  setKey(e.target.value)
                  setValues({})
                  setProblems({})
                }}
              >
                <option value="">Pick one…</option>
                {form.conditions.map((c) => (
                  <option key={c.key} value={c.key}>
                    {c.label}
                  </option>
                ))}
                <option value={OTHER}>Something else (type it)</option>
              </NativeSelect>
            </div>
          )}
          {typed && (
            <div className="grid gap-1.5">
              <Label htmlFor="condition-label">Name</Label>
              <Input id="condition-label" value={label} onChange={(e) => setLabel(e.target.value)} />
            </div>
          )}
          {definition?.fields?.map((field) => (
            <FieldInput
              key={field.key}
              field={field}
              value={values[field.key]}
              onChange={(value) => {
                const next = { ...values }
                if (value === undefined) delete next[field.key]
                else next[field.key] = value
                setValues(next)
              }}
              onProblem={(message) => {
                const next = { ...problems }
                if (message) next[field.key] = message
                else delete next[field.key]
                setProblems(next)
              }}
            />
          ))}
          <div className="grid gap-1.5">
            <Label htmlFor="condition-note">Note</Label>
            <Input id="condition-note" value={note} onChange={(e) => setNote(e.target.value)} />
          </div>
          {condition && (
            <div className="grid gap-1.5">
              <Label htmlFor="condition-ended">Ended on (leave empty if ongoing)</Label>
              <Input
                id="condition-ended"
                type="date"
                max={todayIso()}
                value={endedOn}
                onChange={(e) => setEndedOn(e.target.value)}
              />
            </div>
          )}
        </div>
        <DialogFooter>
          <Button variant="outline" onClick={onClose}>
            Cancel
          </Button>
          <Button disabled={!ready || busy || Object.keys(problems).length > 0} onClick={submit}>
            Save
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
