import { Plus, X } from 'lucide-react'
import { type FormEvent, useState } from 'react'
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
import { RadioGroup, RadioGroupItem } from '@/components/ui/radio-group'
import {
  type DrugDetail,
  type Rule,
  type RuleCondition,
  type RuleIn,
  useSaveRule,
} from '@/lib/medicines'
import type { VisitForm } from '@/lib/visit'

type Op = RuleCondition['op']
type Kind = 'number' | 'gender' | 'condition' | 'choice' | 'yes_no' | 'text'

/** What a condition can check: the patient's age and gender, conditions, and the clinic's fields. */
type Subject = { field: string; label: string; kind: Kind; options: string[]; units: string[] }

const NUMBER_OPS: { value: Op; label: string }[] = [
  { value: '<', label: 'under' },
  { value: '<=', label: 'at most' },
  { value: '>', label: 'over' },
  { value: '>=', label: 'at least' },
  { value: '=', label: 'exactly' },
  { value: '!=', label: 'not' },
]
const IS_OPS: { value: Op; label: string }[] = [
  { value: 'is', label: 'is' },
  { value: 'is_not', label: 'is not' },
]
const HAS_OPS: { value: Op; label: string }[] = [
  { value: 'has', label: 'has' },
  { value: 'has_not', label: "doesn't have" },
]

function subjects(form: VisitForm): Subject[] {
  const fixed: Subject[] = [
    { field: 'age_years', label: 'Age in years', kind: 'number', options: [], units: [] },
    { field: 'age_months', label: 'Age in months', kind: 'number', options: [], units: [] },
    {
      field: 'gender',
      label: 'Gender',
      kind: 'gender',
      options: ['male', 'female', 'other'],
      units: [],
    },
    {
      field: 'condition',
      label: 'Special condition',
      kind: 'condition',
      options: form.conditions.map((c) => c.key),
      units: [],
    },
  ]
  const clinic = (where: 'visit' | 'patient', fields: VisitForm['visit_fields']) =>
    fields
      .filter((f) => f.type !== 'date')
      .map<Subject>((f) => ({
        field: `${where}.${f.key}`,
        label: `${where === 'visit' ? 'Visit' : 'Patient'}: ${f.label}`,
        kind: f.type as Kind,
        options: f.options ?? [],
        units: f.type === 'number' ? (f.units ?? []).map((u) => u.unit) : [],
      }))
  return [
    ...fixed,
    ...clinic('visit', form.visit_fields),
    ...clinic('patient', form.patient_fields),
  ]
}

function opsFor(kind: Kind) {
  if (kind === 'number') return NUMBER_OPS
  if (kind === 'condition') return HAS_OPS
  return IS_OPS
}

/** A condition with its value as typed, so a half-typed number can sit in the box. */
type Row = { field: string; op: Op; value: string; unit: string }

function rowFor(subject: Subject): Row {
  return {
    field: subject.field,
    op: opsFor(subject.kind)[0].value,
    value: subject.kind === 'yes_no' ? 'true' : (subject.options[0] ?? ''),
    unit: subject.units[0] ?? '',
  }
}

function rowFrom(condition: Record<string, unknown>): Row {
  return {
    field: String(condition.field ?? ''),
    op: condition.op as Op,
    value: String(condition.value ?? ''),
    unit: String(condition.unit ?? ''),
  }
}

function conditionFrom(row: Row, subject: Subject | undefined): RuleCondition | null {
  if (!subject) return null
  let value: RuleCondition['value'] = row.value
  if (subject.kind === 'number') {
    if (row.value.trim() === '' || !Number.isFinite(Number(row.value))) return null
    value = Number(row.value)
  } else if (subject.kind === 'yes_no') {
    value = row.value === 'true'
  } else if (row.value.trim() === '') {
    return null
  }
  return { field: row.field, op: row.op, value, unit: subject.units.length ? row.unit : '' }
}

type DoseKind = 'fixed' | 'per_kg' | 'none'

/**
 * Add a dose rule (`rule` null) or change one (slice 10, D-0012). Every rule is
 * saved as a draft; a doctor tries it on the sample patients and makes it live.
 */
export function RuleDialog({
  drug,
  rule,
  form,
  onClose,
}: {
  drug: DrugDetail
  rule: Rule | null
  form: VisitForm
  onClose: () => void
}) {
  const save = useSaveRule(drug.id)
  const options = subjects(form)
  const [rows, setRows] = useState<Row[]>(() => (rule?.conditions ?? []).map(rowFrom))
  const [dose, setDose] = useState<DoseKind>(
    rule?.mg_per_kg != null ? 'per_kg' : rule?.dose_text ? 'fixed' : rule ? 'none' : 'fixed',
  )
  const [values, setValues] = useState({
    dose_text: rule?.dose_text ?? '',
    mg_per_kg: rule?.mg_per_kg != null ? String(rule.mg_per_kg) : '',
    max_mg: rule?.max_mg != null ? String(rule.max_mg) : '',
    frequency: rule?.frequency ?? '',
    duration: rule?.duration ?? '',
    warning: rule?.warning ?? '',
    note: rule?.note ?? '',
  })
  const text = (key: keyof typeof values) => ({
    value: values[key],
    onChange: (e: { target: { value: string } }) => setValues({ ...values, [key]: e.target.value }),
  })

  const conditions = rows.map((row) =>
    conditionFrom(
      row,
      options.find((s) => s.field === row.field),
    ),
  )
  const conditionsOk = conditions.every((c) => c !== null)
  const perKg = Number(values.mg_per_kg)
  const doseOk =
    dose === 'none'
      ? values.warning.trim() !== '' || values.frequency.trim() !== '' || values.duration !== ''
      : dose === 'fixed'
        ? values.dose_text.trim() !== ''
        : values.mg_per_kg.trim() !== '' && Number.isFinite(perKg) && perKg > 0
  const valid = conditionsOk && doseOk

  function submit(event: FormEvent) {
    event.preventDefault()
    if (!valid) return
    const body: RuleIn = {
      conditions: conditions as RuleCondition[],
      dose_text: dose === 'fixed' ? values.dose_text : '',
      mg_per_kg: dose === 'per_kg' ? perKg : null,
      max_mg: dose === 'per_kg' && values.max_mg.trim() !== '' ? Number(values.max_mg) : null,
      frequency: values.frequency,
      duration: values.duration,
      warning: values.warning,
      note: values.note,
    }
    save.mutate({ ruleId: rule?.id ?? null, body }, { onSuccess: onClose })
  }

  return (
    <Dialog open onOpenChange={(open) => !open && onClose()}>
      <DialogContent className="max-h-[90svh] overflow-y-auto sm:max-w-2xl">
        <DialogHeader>
          <DialogTitle>
            {rule ? `Change rule ${rule.position}` : 'Add a dose rule'} · {drug.name}
          </DialogTitle>
          <DialogDescription>
            It is saved as a draft. Try it on the sample patients below, then make it live.
            {rule?.status === 'live' && ' Changing what this live rule does puts it back to draft.'}
          </DialogDescription>
        </DialogHeader>
        <form id="rule-form" className="grid gap-5" onSubmit={submit}>
          <fieldset className="grid gap-2">
            <legend className="text-sm font-medium">When all of these hold</legend>
            {rows.length === 0 && (
              <p className="text-sm text-muted-foreground">
                No conditions: the rule fits every patient. Put narrower rules before it.
              </p>
            )}
            {rows.map((row, index) => (
              <ConditionRow
                key={index}
                index={index}
                row={row}
                options={options}
                form={form}
                onChange={(next) => setRows(rows.map((r, n) => (n === index ? next : r)))}
                onRemove={() => setRows(rows.filter((_, n) => n !== index))}
              />
            ))}
            <div>
              <Button
                type="button"
                variant="outline"
                size="sm"
                disabled={rows.length >= 10}
                onClick={() => setRows([...rows, rowFor(options[0])])}
              >
                <Plus /> Add a condition
              </Button>
            </div>
          </fieldset>

          <fieldset className="grid gap-3">
            <legend className="text-sm font-medium">Then</legend>
            <RadioGroup
              value={dose}
              onValueChange={(value) => setDose(value as DoseKind)}
              className="flex flex-wrap gap-x-6 gap-y-2"
            >
              <Label className="font-normal">
                <RadioGroupItem value="fixed" /> A fixed dose
              </Label>
              <Label className="font-normal">
                <RadioGroupItem value="per_kg" disabled={!drug.mg_per_unit} /> mg per kg of weight
              </Label>
              <Label className="font-normal">
                <RadioGroupItem value="none" /> No dose, only a warning or instructions
              </Label>
            </RadioGroup>
            {!drug.mg_per_unit && (
              <p className="text-xs text-muted-foreground">
                A dose per kg needs the medicine's mg in one {drug.dose_unit || 'dose unit'}.
              </p>
            )}
            {dose === 'fixed' && (
              <Input
                aria-label="Dose"
                placeholder="e.g. 5 ml"
                maxLength={100}
                {...text('dose_text')}
              />
            )}
            {dose === 'per_kg' && (
              <div className="flex flex-wrap items-center gap-2 text-sm">
                <Input
                  aria-label="mg per kg"
                  inputMode="decimal"
                  className="w-24"
                  {...text('mg_per_kg')}
                />
                mg/kg, at most
                <Input
                  aria-label="Most mg in one dose"
                  inputMode="decimal"
                  className="w-24"
                  placeholder="no limit"
                  {...text('max_mg')}
                />
                mg a dose
              </div>
            )}
            <div className="grid gap-3 sm:grid-cols-2">
              <Input
                aria-label="How often"
                placeholder="How often (else the usual)"
                maxLength={100}
                {...text('frequency')}
              />
              <Input
                aria-label="For how long"
                placeholder="For how long (else the usual)"
                maxLength={100}
                {...text('duration')}
              />
            </div>
            <Input
              aria-label="Warning"
              placeholder="Warning shown in red, e.g. Avoid in pregnancy"
              maxLength={300}
              {...text('warning')}
            />
            <Input
              aria-label="Your note"
              placeholder="Your note, not shown in visits, e.g. where the dose comes from"
              maxLength={300}
              {...text('note')}
            />
          </fieldset>
          {!conditionsOk && (
            <p className="text-sm text-destructive">Fill in every condition's value.</p>
          )}
        </form>
        <DialogFooter>
          <Button variant="outline" onClick={onClose}>
            Cancel
          </Button>
          <Button type="submit" form="rule-form" disabled={!valid || save.isPending}>
            Save as draft
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}

function ConditionRow({
  index,
  row,
  options,
  form,
  onChange,
  onRemove,
}: {
  index: number
  row: Row
  options: Subject[]
  form: VisitForm
  onChange: (row: Row) => void
  onRemove: () => void
}) {
  const subject = options.find((s) => s.field === row.field)
  const n = index + 1
  return (
    <div className="flex flex-wrap items-center gap-2 rounded-lg border p-2">
      <NativeSelect
        aria-label={`Condition ${n}: what`}
        className="w-52"
        value={subject ? row.field : ''}
        onChange={(e) => {
          const next = options.find((s) => s.field === e.target.value)
          if (next) onChange(rowFor(next))
        }}
      >
        {!subject && <option value="">{row.field} (no longer a field)</option>}
        {options.map((s) => (
          <option key={s.field} value={s.field}>
            {s.label}
          </option>
        ))}
      </NativeSelect>
      {subject && (
        <>
          <NativeSelect
            aria-label={`Condition ${n}: how`}
            className="w-32"
            value={row.op}
            onChange={(e) => onChange({ ...row, op: e.target.value as Op })}
          >
            {opsFor(subject.kind).map((op) => (
              <option key={op.value} value={op.value}>
                {op.label}
              </option>
            ))}
          </NativeSelect>
          {subject.kind === 'number' || subject.kind === 'text' ? (
            <Input
              aria-label={`Condition ${n}: value`}
              inputMode={subject.kind === 'number' ? 'decimal' : undefined}
              className="w-28"
              value={row.value}
              onChange={(e) => onChange({ ...row, value: e.target.value })}
            />
          ) : (
            <NativeSelect
              aria-label={`Condition ${n}: value`}
              className="w-44"
              value={row.value}
              onChange={(e) => onChange({ ...row, value: e.target.value })}
            >
              {subject.kind === 'yes_no' ? (
                <>
                  <option value="true">yes</option>
                  <option value="false">no</option>
                </>
              ) : (
                subject.options.map((option) => (
                  <option key={option} value={option}>
                    {subject.kind === 'condition'
                      ? (form.conditions.find((c) => c.key === option)?.label ?? option)
                      : option}
                  </option>
                ))
              )}
            </NativeSelect>
          )}
          {subject.units.length > 0 && (
            <NativeSelect
              aria-label={`Condition ${n}: unit`}
              className="w-24"
              value={row.unit}
              onChange={(e) => onChange({ ...row, unit: e.target.value })}
            >
              {subject.units.map((unit) => (
                <option key={unit} value={unit}>
                  {unit}
                </option>
              ))}
            </NativeSelect>
          )}
        </>
      )}
      <Button
        type="button"
        variant="ghost"
        size="icon"
        className="ml-auto"
        aria-label={`Remove condition ${n}`}
        onClick={onRemove}
      >
        <X />
      </Button>
    </div>
  )
}
