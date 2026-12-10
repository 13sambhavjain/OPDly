import { Plus, X } from 'lucide-react'
import { type FormEvent, useState } from 'react'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Checkbox } from '@/components/ui/checkbox'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { NativeSelect } from '@/components/ui/native-select'
import { randomUUID } from '@/lib/random'
import {
  type MedicineSettings,
  type SamplePatient,
  useMedicineSettings,
  useSaveMedicineSettings,
} from '@/lib/settings'
import { useVisitForm, type VisitForm } from '@/lib/visit'

/** A sample patient as typed: numbers stay text until saved. */
type Draft = {
  id: string
  label: string
  years: string
  months: string
  gender: SamplePatient['gender']
  weight: string
  conditions: string[]
}

const whole = (text: string, most: number) =>
  /^\d+$/.test(text.trim()) && Number(text) <= most ? Number(text) : null

/**
 * The banned-combination warning, and the made-up patients that dose rules are
 * tried on before they go live (D-0001, D-0012).
 */
export function MedicineSettingsCard({ canChange }: { canChange: boolean }) {
  const settings = useMedicineSettings()
  const form = useVisitForm()
  if (!settings.data || !form.data) return null
  return (
    <MedicineForm
      key={JSON.stringify(settings.data)}
      current={settings.data}
      form={form.data}
      canChange={canChange}
    />
  )
}

function MedicineForm({
  current,
  form,
  canChange,
}: {
  current: MedicineSettings
  form: VisitForm
  canChange: boolean
}) {
  const save = useSaveMedicineSettings()
  const [warning, setWarning] = useState(current.banned_combination_warning)
  const [samples, setSamples] = useState<Draft[]>(() =>
    current.sample_patients.map((s) => ({
      id: randomUUID(),
      label: s.label,
      years: String(s.age_years),
      months: String(s.age_months ?? 0),
      gender: s.gender,
      weight: s.weight_kg != null ? String(s.weight_kg) : '',
      conditions: s.conditions ?? [],
    })),
  )
  const update = (index: number, change: Partial<Draft>) =>
    setSamples(samples.map((s, n) => (n === index ? { ...s, ...change } : s)))

  const parsed = samples.map((s) => {
    const weight = s.weight.trim() === '' ? null : Number(s.weight)
    const years = whole(s.years, 120)
    const months = whole(s.months || '0', 11)
    if (!s.label.trim() || years === null || months === null) return null
    if (weight !== null && !(Number.isFinite(weight) && weight > 0 && weight <= 300)) return null
    return {
      label: s.label.trim(),
      age_years: years,
      age_months: months,
      gender: s.gender,
      weight_kg: weight,
      conditions: s.conditions,
    } satisfies SamplePatient
  })
  const valid = samples.length > 0 && parsed.every((p) => p !== null)

  function submit(event: FormEvent) {
    event.preventDefault()
    if (!valid) return
    save.mutate({
      banned_combination_warning: warning,
      sample_patients: parsed as SamplePatient[],
    })
  }

  return (
    <form onSubmit={submit}>
      <fieldset disabled={!canChange} className="grid gap-6">
        <Card>
          <CardHeader>
            <CardTitle>Medicines</CardTitle>
            <CardDescription>
              The medicines themselves, their prices and dose rules are on the Medicines screen.
            </CardDescription>
          </CardHeader>
          <CardContent>
            <Label className="font-normal">
              <Checkbox
                aria-label="Banned combination warning"
                checked={warning}
                onCheckedChange={(checked) => setWarning(checked === true)}
              />
              Warn when a medicine has the ingredients of a banned fixed-dose combination
            </Label>
          </CardContent>
        </Card>
        <Card>
          <CardHeader>
            <CardTitle>Sample patients</CardTitle>
            <CardDescription>
              Made-up patients every dose rule is tried on before it goes live. Cover the ages,
              weights and conditions your rules are about, and one without a weight.
            </CardDescription>
          </CardHeader>
          <CardContent className="grid gap-2">
            {samples.map((sample, index) => (
              <div
                key={sample.id}
                className="grid gap-2 rounded-lg border p-3 sm:grid-cols-[1fr_auto]"
              >
                <div className="flex flex-wrap items-center gap-2 text-sm">
                  <Input
                    aria-label={`Sample ${index + 1} name`}
                    className="w-56"
                    maxLength={60}
                    value={sample.label}
                    onChange={(e) => update(index, { label: e.target.value })}
                  />
                  <Input
                    aria-label={`Sample ${index + 1} years`}
                    inputMode="numeric"
                    className="w-16"
                    value={sample.years}
                    onChange={(e) => update(index, { years: e.target.value })}
                  />
                  y
                  <Input
                    aria-label={`Sample ${index + 1} months`}
                    inputMode="numeric"
                    className="w-16"
                    value={sample.months}
                    onChange={(e) => update(index, { months: e.target.value })}
                  />
                  m
                  <NativeSelect
                    aria-label={`Sample ${index + 1} gender`}
                    className="w-28"
                    value={sample.gender}
                    onChange={(e) =>
                      update(index, { gender: e.target.value as SamplePatient['gender'] })
                    }
                  >
                    <option value="female">Female</option>
                    <option value="male">Male</option>
                    <option value="other">Other</option>
                  </NativeSelect>
                  <Input
                    aria-label={`Sample ${index + 1} weight`}
                    inputMode="decimal"
                    className="w-24"
                    placeholder="No weight"
                    value={sample.weight}
                    onChange={(e) => update(index, { weight: e.target.value })}
                  />
                  kg
                </div>
                <Button
                  type="button"
                  size="icon-sm"
                  variant="ghost"
                  aria-label={`Remove ${sample.label || `sample ${index + 1}`}`}
                  disabled={samples.length === 1}
                  onClick={() => setSamples(samples.filter((_, n) => n !== index))}
                >
                  <X />
                </Button>
                <div className="flex flex-wrap gap-x-4 gap-y-1 sm:col-span-2">
                  {form.conditions.map((c) => (
                    <Label key={c.key} className="text-xs font-normal">
                      <Checkbox
                        aria-label={`${sample.label}: ${c.label}`}
                        checked={sample.conditions.includes(c.key)}
                        onCheckedChange={(checked) =>
                          update(index, {
                            conditions: checked
                              ? [...sample.conditions, c.key]
                              : sample.conditions.filter((k) => k !== c.key),
                          })
                        }
                      />
                      {c.label}
                    </Label>
                  ))}
                </div>
                {parsed[index] === null && (
                  <p className="text-xs text-destructive sm:col-span-2">
                    Give a name, the age in whole years (and months up to 11), and a weight above 0
                    or none.
                  </p>
                )}
              </div>
            ))}
            <div>
              <Button
                type="button"
                variant="outline"
                size="sm"
                disabled={samples.length >= 20}
                onClick={() =>
                  setSamples([
                    ...samples,
                    {
                      id: randomUUID(),
                      label: '',
                      years: '',
                      months: '0',
                      gender: 'female',
                      weight: '',
                      conditions: [],
                    },
                  ])
                }
              >
                <Plus /> Add a sample patient
              </Button>
            </div>
          </CardContent>
        </Card>
        {canChange && (
          <div>
            <Button type="submit" disabled={!valid || save.isPending}>
              Save
            </Button>
          </div>
        )}
      </fieldset>
    </form>
  )
}
