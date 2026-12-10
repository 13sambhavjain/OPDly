import { Plus, X } from 'lucide-react'
import { type FormEvent, useState } from 'react'
import { toast } from 'sonner'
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
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { NativeSelect } from '@/components/ui/native-select'
import { type DrugDetail, type DrugIn, useSaveDrug } from '@/lib/medicines'

const FORMS: { value: DrugIn['form']; label: string }[] = [
  { value: 'tablet', label: 'Tablet' },
  { value: 'capsule', label: 'Capsule' },
  { value: 'syrup', label: 'Syrup or suspension' },
  { value: 'drops', label: 'Drops' },
  { value: 'injection', label: 'Injection' },
  { value: 'inhaler', label: 'Inhaler' },
  { value: 'cream', label: 'Cream, gel or ointment' },
  { value: 'sachet', label: 'Sachet or powder' },
  { value: 'other', label: 'Other' },
]

type Form = {
  name: string
  form: NonNullable<DrugIn['form']>
  ingredients: { name: string; strength: string }[]
  dose_unit: string
  mg_per_unit: string
  round_to: string
  dose: string
  frequency: string
  timing: string
  duration: string
  precautions: string
  price: string
  is_active: boolean
}

function initial(drug: DrugDetail | null): Form {
  const text = (n: number | string | null | undefined) => (n == null ? '' : String(Number(n)))
  return {
    name: drug?.name ?? '',
    form: (drug?.form as Form['form']) ?? 'tablet',
    ingredients: drug?.ingredients.map((i) => ({ name: i.name, strength: i.strength ?? '' })) ?? [
      { name: '', strength: '' },
    ],
    dose_unit: drug?.dose_unit ?? '',
    mg_per_unit: text(drug?.mg_per_unit),
    round_to: drug ? text(drug.round_to) : '0.5',
    dose: drug?.dose ?? '',
    frequency: drug?.frequency ?? '',
    timing: drug?.timing ?? '',
    duration: drug?.duration ?? '',
    precautions: drug?.precautions ?? '',
    price: text(drug?.price),
    is_active: drug?.is_active ?? true,
  }
}

/**
 * Add a medicine (`drug` null) or change one (slice 10). Its generic names are
 * what prints show (D-0015). A new strength puts its live per-kg rules back to
 * draft, because their doses come from it.
 */
export function DrugDialog({
  drug,
  onClose,
  onSaved,
}: {
  drug: DrugDetail | null
  onClose: () => void
  onSaved?: (saved: DrugDetail) => void
}) {
  const save = useSaveDrug()
  const [form, setForm] = useState<Form>(() => initial(drug))
  const set = <K extends keyof Form>(key: K, value: Form[K]) => setForm({ ...form, [key]: value })
  const text = (key: Exclude<keyof Form, 'form' | 'ingredients' | 'is_active'>) => ({
    value: form[key],
    onChange: (e: { target: { value: string } }) => set(key, e.target.value),
  })

  const ingredients = form.ingredients.filter((i) => i.name.trim())
  const number = (value: string) => (value.trim() === '' ? null : Number(value))
  const numbersOk = [form.mg_per_unit, form.price, form.round_to].every(
    (v) => v.trim() === '' || (Number.isFinite(Number(v)) && Number(v) >= 0),
  )
  const valid = form.name.trim() !== '' && ingredients.length > 0 && numbersOk

  function submit(event: FormEvent) {
    event.preventDefault()
    if (!valid) return
    const body: DrugIn = {
      name: form.name.trim(),
      form: form.form,
      ingredients: ingredients.map((i) => ({ name: i.name.trim(), strength: i.strength.trim() })),
      dose_unit: form.dose_unit,
      mg_per_unit: number(form.mg_per_unit),
      round_to: form.round_to.trim() === '' ? 0.5 : Number(form.round_to),
      dose: form.dose,
      frequency: form.frequency,
      timing: form.timing,
      duration: form.duration,
      precautions: form.precautions,
      price: number(form.price),
      is_active: form.is_active,
    }
    save.mutate(
      { id: drug?.id ?? null, body },
      {
        onSuccess: (saved) => {
          const drafted = drug && saved.rules.filter((r) => r.status === 'draft').length
          const before = drug && drug.rules.filter((r) => r.status === 'draft').length
          toast.success(
            drafted !== null && before !== null && drafted > before
              ? 'Saved. Its per-kg rules are back in draft: try them again.'
              : 'Saved',
          )
          onSaved?.(saved)
          onClose()
        },
      },
    )
  }

  return (
    <Dialog open onOpenChange={(open) => !open && onClose()}>
      <DialogContent className="max-h-[90svh] overflow-y-auto sm:max-w-2xl">
        <DialogHeader>
          <DialogTitle>{drug ? `Change ${drug.name}` : 'Add a medicine'}</DialogTitle>
          <DialogDescription>
            Picking it in a visit fills in its usual dose, or the dose from its live rules. Every
            filled-in value stays editable in the visit.
          </DialogDescription>
        </DialogHeader>
        <form id="drug-form" className="grid gap-4" onSubmit={submit}>
          <div className="grid gap-3 sm:grid-cols-[1fr_12rem]">
            <div className="grid gap-1.5">
              <Label htmlFor="drug-name">Name as written on prescriptions</Label>
              <Input
                id="drug-name"
                maxLength={200}
                placeholder="e.g. Paracetamol 250 mg/5 ml syrup"
                {...text('name')}
              />
            </div>
            <div className="grid gap-1.5">
              <Label htmlFor="drug-form-select">Form</Label>
              <NativeSelect
                id="drug-form-select"
                value={form.form}
                onChange={(e) => set('form', e.target.value as Form['form'])}
              >
                {FORMS.map((f) => (
                  <option key={f.value} value={f.value}>
                    {f.label}
                  </option>
                ))}
              </NativeSelect>
            </div>
          </div>

          <fieldset className="grid gap-2">
            <legend className="text-sm font-medium">Generic names and strengths</legend>
            <p className="text-xs text-muted-foreground">
              Prints show these. Two or more make a combination, which is checked against banned
              combinations.
            </p>
            {form.ingredients.map((ingredient, index) => (
              <div key={index} className="flex gap-2">
                <Input
                  aria-label={`Generic name ${index + 1}`}
                  placeholder="Generic name, e.g. Paracetamol"
                  maxLength={100}
                  value={ingredient.name}
                  onChange={(e) =>
                    set(
                      'ingredients',
                      form.ingredients.map((i, n) =>
                        n === index ? { ...i, name: e.target.value } : i,
                      ),
                    )
                  }
                />
                <Input
                  aria-label={`Strength ${index + 1}`}
                  placeholder="Strength, e.g. 250 mg/5 ml"
                  className="w-48"
                  maxLength={50}
                  value={ingredient.strength}
                  onChange={(e) =>
                    set(
                      'ingredients',
                      form.ingredients.map((i, n) =>
                        n === index ? { ...i, strength: e.target.value } : i,
                      ),
                    )
                  }
                />
                <Button
                  type="button"
                  variant="ghost"
                  size="icon"
                  aria-label={`Remove generic name ${index + 1}`}
                  disabled={form.ingredients.length === 1}
                  onClick={() =>
                    set(
                      'ingredients',
                      form.ingredients.filter((_, n) => n !== index),
                    )
                  }
                >
                  <X />
                </Button>
              </div>
            ))}
            <div>
              <Button
                type="button"
                variant="outline"
                size="sm"
                disabled={form.ingredients.length >= 10}
                onClick={() =>
                  set('ingredients', [...form.ingredients, { name: '', strength: '' }])
                }
              >
                <Plus /> Another ingredient
              </Button>
            </div>
          </fieldset>

          <fieldset className="grid gap-2">
            <legend className="text-sm font-medium">Usual instructions</legend>
            <p className="text-xs text-muted-foreground">
              Filled in when no live rule is about the patient.
            </p>
            <div className="grid gap-3 sm:grid-cols-2">
              <Input aria-label="Usual dose" placeholder="Dose, e.g. 1 tab" {...text('dose')} />
              <Input
                aria-label="How often"
                placeholder="How often, e.g. Twice a day"
                {...text('frequency')}
              />
              <Input aria-label="When" placeholder="When, e.g. After food" {...text('timing')} />
              <Input
                aria-label="For how long"
                placeholder="For how long, e.g. 5 days"
                {...text('duration')}
              />
            </div>
            <Input
              aria-label="Precautions"
              placeholder="Precautions, copied into the note, e.g. May cause drowsiness"
              maxLength={300}
              {...text('precautions')}
            />
          </fieldset>

          <fieldset className="grid gap-2">
            <legend className="text-sm font-medium">For doses per kg</legend>
            <div className="grid gap-3 sm:grid-cols-3">
              <div className="grid gap-1.5">
                <Label htmlFor="drug-dose-unit">Counted in</Label>
                <Input
                  id="drug-dose-unit"
                  maxLength={20}
                  placeholder="e.g. ml or tab"
                  {...text('dose_unit')}
                />
              </div>
              <div className="grid gap-1.5">
                <Label htmlFor="drug-mg">mg in one</Label>
                <Input
                  id="drug-mg"
                  inputMode="decimal"
                  placeholder="e.g. 50 for 250 mg/5 ml"
                  {...text('mg_per_unit')}
                />
              </div>
              <div className="grid gap-1.5">
                <Label htmlFor="drug-round">Rounded to</Label>
                <Input id="drug-round" inputMode="decimal" {...text('round_to')} />
              </div>
            </div>
            <p className="text-xs text-muted-foreground">
              A rule giving mg per kg works out the dose in these units. Without the mg, rules can
              only give a fixed dose.
            </p>
          </fieldset>

          <div className="flex flex-wrap items-end gap-6">
            <div className="grid gap-1.5">
              <Label htmlFor="drug-price">Price charged (₹)</Label>
              <Input
                id="drug-price"
                inputMode="decimal"
                className="w-36"
                placeholder="Not charged"
                {...text('price')}
              />
            </div>
            <Label className="pb-2 font-normal">
              <Checkbox
                aria-label="In use"
                checked={form.is_active}
                onCheckedChange={(checked) => set('is_active', checked === true)}
              />
              In use (turned off, visits no longer offer it)
            </Label>
          </div>
          {!numbersOk && <p className="text-sm text-destructive">The numbers must be 0 or more.</p>}
        </form>
        <DialogFooter>
          <Button variant="outline" onClick={onClose}>
            Cancel
          </Button>
          <Button type="submit" form="drug-form" disabled={!valid || save.isPending}>
            {drug ? 'Save' : 'Add'}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
