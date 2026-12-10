import { AlertTriangle, ArrowDown, ArrowLeft, ArrowUp, Pencil, Plus, Trash2 } from 'lucide-react'
import { type FormEvent, useState } from 'react'
import { Link, useParams } from 'react-router'
import { ConfirmDialog } from '@/components/ConfirmDialog'
import { DrugDialog } from '@/components/medicines/DrugDialog'
import { RuleDialog } from '@/components/medicines/RuleDialog'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Checkbox } from '@/components/ui/checkbox'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { NativeSelect } from '@/components/ui/native-select'
import { atLeast, useMe } from '@/lib/auth'
import { formatMoney } from '@/lib/format'
import {
  type DrugDetail,
  ingredientsText,
  type Rule,
  type SamplePatient,
  sampleAge,
  useDeleteRule,
  useDrug,
  useOrderRules,
  useSetRuleStatus,
  useTryRules,
} from '@/lib/medicines'
import { useVisitForm, type VisitForm } from '@/lib/visit'

/** One medicine: its usual instructions, its dose rules, and trying them (D-0001, D-0012). */
export function MedicinePage() {
  const drugId = Number(useParams().drugId)
  const drug = useDrug(drugId)
  const form = useVisitForm()
  const { data: me } = useMe()

  if (drug.error) return <p className="text-destructive">{drug.error.message}</p>
  if (!drug.data || !form.data || !me) return <p className="text-muted-foreground">Loading…</p>
  const isDoctor = atLeast(me.role, 'doctor')

  return (
    <div className="grid gap-6">
      <Link to="/medicines" className="flex items-center gap-1 text-sm text-muted-foreground">
        <ArrowLeft className="size-4" /> Medicines
      </Link>
      <Header drug={drug.data} canEdit={isDoctor} />
      <Rules drug={drug.data} form={form.data} canEdit={isDoctor} />
      <TryRules drug={drug.data} form={form.data} />
    </div>
  )
}

function Header({ drug, canEdit }: { drug: DrugDetail; canEdit: boolean }) {
  const [editing, setEditing] = useState(false)
  const usual = [drug.dose, drug.frequency, drug.timing, drug.duration].filter(Boolean)
  const strength = drug.mg_per_unit && `${drug.mg_per_unit} mg per ${drug.dose_unit || 'unit'}`
  return (
    <div className="grid gap-1">
      <div className="flex flex-wrap items-center gap-2">
        <h1 className="text-2xl font-semibold">{drug.name}</h1>
        {!drug.is_active && <Badge variant="secondary">Turned off</Badge>}
        {canEdit && (
          <Button variant="outline" size="sm" className="ml-auto" onClick={() => setEditing(true)}>
            <Pencil /> Change
          </Button>
        )}
      </div>
      <p className="text-muted-foreground">
        {[drug.form_label, ingredientsText(drug), strength].filter(Boolean).join(' · ')}
      </p>
      <p className="text-sm">
        Usual: {usual.length > 0 ? usual.join(' · ') : 'nothing filled in'}
        {drug.precautions && <span className="text-muted-foreground"> · {drug.precautions}</span>}
      </p>
      {drug.price !== null && drug.price !== undefined && (
        <p className="text-sm text-muted-foreground">Charged {formatMoney(drug.price)}</p>
      )}
      {drug.banned_warning && (
        <p className="flex items-center gap-1 text-sm font-medium text-destructive">
          <AlertTriangle className="size-4 shrink-0" /> {drug.banned_warning}
        </p>
      )}
      {editing && <DrugDialog drug={drug} onClose={() => setEditing(false)} />}
    </div>
  )
}

function Rules({ drug, form, canEdit }: { drug: DrugDetail; form: VisitForm; canEdit: boolean }) {
  const setStatus = useSetRuleStatus()
  const order = useOrderRules(drug.id)
  const remove = useDeleteRule()
  // undefined: no dialog; null: a new rule.
  const [editing, setEditing] = useState<Rule | null | undefined>(undefined)
  const [deleting, setDeleting] = useState<Rule | null>(null)
  const busy = setStatus.isPending || order.isPending || remove.isPending

  function move(index: number, by: -1 | 1) {
    const ids = drug.rules.map((r) => r.id)
    ;[ids[index], ids[index + by]] = [ids[index + by], ids[index]]
    order.mutate(ids)
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle>Dose rules</CardTitle>
        <CardDescription>
          Read in order: the first rule that fits the patient gives the dose, a warning, or both, so
          narrower rules come first. When none fits, the usual dose applies. Visits use live rules
          only. A changed or moved rule goes back to draft until it is tried again.
        </CardDescription>
      </CardHeader>
      <CardContent className="grid gap-3">
        {drug.rules.length === 0 && (
          <p className="text-sm text-muted-foreground">
            No rules: visits fill in the usual dose above.
          </p>
        )}
        {drug.rules.map((rule, index) => (
          <div key={rule.id} className="flex flex-wrap items-start gap-3 rounded-lg border p-3">
            <span className="w-14 text-sm text-muted-foreground">Rule {index + 1}</span>
            <div className="grid min-w-48 flex-1 gap-0.5">
              <p className="text-sm">
                <span className="font-medium">{rule.when}:</span> {rule.then}
              </p>
              {rule.note && <p className="text-xs text-muted-foreground">{rule.note}</p>}
              {rule.problem && (
                <p className="text-xs font-medium text-destructive">
                  Can't be used: {rule.problem}
                </p>
              )}
            </div>
            <StatusBadge rule={rule} />
            {canEdit && (
              <div className="flex flex-wrap items-center gap-1">
                <Button
                  size="sm"
                  variant={rule.status === 'live' ? 'outline' : 'default'}
                  disabled={busy || (rule.status === 'draft' && rule.problem !== '')}
                  onClick={() =>
                    setStatus.mutate({
                      ruleId: rule.id,
                      status: rule.status === 'live' ? 'draft' : 'live',
                    })
                  }
                >
                  {rule.status === 'live' ? 'Back to draft' : 'Make live'}
                </Button>
                <Button
                  size="icon-sm"
                  variant="ghost"
                  aria-label={`Move rule ${index + 1} up`}
                  disabled={busy || index === 0}
                  onClick={() => move(index, -1)}
                >
                  <ArrowUp />
                </Button>
                <Button
                  size="icon-sm"
                  variant="ghost"
                  aria-label={`Move rule ${index + 1} down`}
                  disabled={busy || index === drug.rules.length - 1}
                  onClick={() => move(index, 1)}
                >
                  <ArrowDown />
                </Button>
                <Button
                  size="icon-sm"
                  variant="ghost"
                  aria-label={`Change rule ${index + 1}`}
                  disabled={busy}
                  onClick={() => setEditing(rule)}
                >
                  <Pencil />
                </Button>
                <Button
                  size="icon-sm"
                  variant="ghost"
                  aria-label={`Delete rule ${index + 1}`}
                  disabled={busy}
                  onClick={() => setDeleting(rule)}
                >
                  <Trash2 />
                </Button>
              </div>
            )}
          </div>
        ))}
        {canEdit && (
          <div>
            <Button variant="outline" size="sm" onClick={() => setEditing(null)}>
              <Plus /> Add a rule
            </Button>
          </div>
        )}
      </CardContent>
      {editing !== undefined && (
        <RuleDialog drug={drug} rule={editing} form={form} onClose={() => setEditing(undefined)} />
      )}
      {deleting && (
        <ConfirmDialog
          title="Delete this rule?"
          confirmLabel="Delete"
          busy={remove.isPending}
          onConfirm={() => remove.mutate(deleting.id, { onSuccess: () => setDeleting(null) })}
          onClose={() => setDeleting(null)}
        >
          <p>
            {deleting.when}: {deleting.then}.
          </p>
          {deleting.status === 'live' && (
            <p>
              It is live: visits stop using it straight away. Doses already given stay as written.
            </p>
          )}
        </ConfirmDialog>
      )}
    </Card>
  )
}

function StatusBadge({ rule }: { rule: Rule }) {
  return rule.status === 'live' ? <Badge>Live</Badge> : <Badge variant="outline">Draft</Badge>
}

/** Every rule, drafts included, tried on the clinic's sample patients and on one of your own. */
function TryRules({ drug, form }: { drug: DrugDetail; form: VisitForm }) {
  const samples = useTryRules(drug.id, null)
  const [own, setOwn] = useState<SamplePatient | null>(null)
  const mine = useTryRules(drug.id, own ? [own] : null, own !== null)
  const rows = [...(samples.data ?? []), ...(own ? (mine.data ?? []) : [])]

  return (
    <Card>
      <CardHeader>
        <CardTitle>Try the rules</CardTitle>
        <CardDescription>
          What a visit would fill in for each sample patient, if every rule here were live. Nothing
          is saved.
        </CardDescription>
      </CardHeader>
      <CardContent className="grid gap-4">
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b text-left text-muted-foreground">
                <th className="py-2 pr-3 font-medium">Patient</th>
                <th className="py-2 pr-3 font-medium">Dose</th>
                <th className="py-2 font-medium">Why</th>
              </tr>
            </thead>
            <tbody>
              {rows.map(({ sample, suggestion }, index) => (
                <tr key={index} className="border-b align-top last:border-0">
                  <td className="py-2 pr-3">
                    <p className="font-medium">{sample.label}</p>
                    <p className="text-xs text-muted-foreground">{sampleText(sample, form)}</p>
                  </td>
                  <td className="py-2 pr-3 whitespace-nowrap">
                    {suggestion.dose || <span className="text-muted-foreground">—</span>}
                    {suggestion.frequency && (
                      <p className="text-xs text-muted-foreground">{suggestion.frequency}</p>
                    )}
                  </td>
                  <td className="grid gap-0.5 py-2">
                    {suggestion.rule_position !== null && (
                      <p>
                        Rule {drug.rules.findIndex((r) => r.id === suggestion.rule_id) + 1}
                        {suggestion.rule_status === 'draft' && ' (draft)'}
                        {suggestion.explanation && `: ${suggestion.explanation}`}
                      </p>
                    )}
                    {suggestion.rule_position === null && suggestion.explanation && (
                      <p>{suggestion.explanation}</p>
                    )}
                    {suggestion.warning && (
                      <p className="font-medium text-destructive">{suggestion.warning}</p>
                    )}
                    {suggestion.message && <p className="text-amber-700">{suggestion.message}</p>}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <OwnSample form={form} onTry={setOwn} />
      </CardContent>
    </Card>
  )
}

/** "35 y · male · 70 kg · Pregnancy" */
function sampleText(sample: SamplePatient, form: VisitForm): string {
  const conditions = (sample.conditions ?? []).map(
    (key) => form.conditions.find((c) => c.key === key)?.label ?? key,
  )
  const weight = sample.weight_kg ? `${sample.weight_kg} kg` : 'no weight'
  return [sampleAge(sample), sample.gender, weight, ...conditions].join(' · ')
}

function OwnSample({ form, onTry }: { form: VisitForm; onTry: (s: SamplePatient) => void }) {
  const [years, setYears] = useState('')
  const [months, setMonths] = useState('')
  const [gender, setGender] = useState<SamplePatient['gender']>('female')
  const [weight, setWeight] = useState('')
  const [conditions, setConditions] = useState<string[]>([])

  const ageYears = Number(years || 0)
  const ageMonths = Number(months || 0)
  const weightKg = weight.trim() === '' ? null : Number(weight)
  const valid =
    (years !== '' || months !== '') &&
    Number.isInteger(ageYears) &&
    Number.isInteger(ageMonths) &&
    ageMonths <= 11 &&
    (weightKg === null || (Number.isFinite(weightKg) && weightKg > 0))

  function submit(event: FormEvent) {
    event.preventDefault()
    if (!valid) return
    onTry({
      label: 'Your sample',
      age_years: ageYears,
      age_months: ageMonths,
      gender,
      weight_kg: weightKg,
      conditions,
    })
  }

  return (
    <form onSubmit={submit} className="grid gap-3 border-t pt-4">
      <p className="text-sm font-medium">Try your own sample patient</p>
      <div className="flex flex-wrap items-end gap-3">
        <div className="grid gap-1.5">
          <Label htmlFor="try-years">Age (years)</Label>
          <Input
            id="try-years"
            inputMode="numeric"
            className="w-24"
            value={years}
            onChange={(e) => setYears(e.target.value)}
          />
        </div>
        <div className="grid gap-1.5">
          <Label htmlFor="try-months">and months</Label>
          <Input
            id="try-months"
            inputMode="numeric"
            className="w-24"
            value={months}
            onChange={(e) => setMonths(e.target.value)}
          />
        </div>
        <div className="grid gap-1.5">
          <Label htmlFor="try-gender">Gender</Label>
          <NativeSelect
            id="try-gender"
            className="w-28"
            value={gender}
            onChange={(e) => setGender(e.target.value as SamplePatient['gender'])}
          >
            <option value="female">Female</option>
            <option value="male">Male</option>
            <option value="other">Other</option>
          </NativeSelect>
        </div>
        <div className="grid gap-1.5">
          <Label htmlFor="try-weight">Weight (kg)</Label>
          <Input
            id="try-weight"
            inputMode="decimal"
            className="w-24"
            placeholder="Not recorded"
            value={weight}
            onChange={(e) => setWeight(e.target.value)}
          />
        </div>
        <Button type="submit" variant="outline" disabled={!valid}>
          Try
        </Button>
      </div>
      <div className="flex flex-wrap gap-x-4 gap-y-2">
        {form.conditions.map((c) => (
          <Label key={c.key} className="font-normal">
            <Checkbox
              aria-label={c.label}
              checked={conditions.includes(c.key)}
              onCheckedChange={(checked) =>
                setConditions((now) =>
                  checked ? [...now, c.key] : now.filter((key) => key !== c.key),
                )
              }
            />
            {c.label}
          </Label>
        ))}
      </div>
    </form>
  )
}
