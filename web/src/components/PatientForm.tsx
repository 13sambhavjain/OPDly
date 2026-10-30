import { zodResolver } from '@hookform/resolvers/zod'
import type { ReactNode } from 'react'
import { Controller, useForm, useWatch } from 'react-hook-form'
import { z } from 'zod'
import type { Schemas } from '@/api/client'
import { Button } from '@/components/ui/button'
import { Checkbox } from '@/components/ui/checkbox'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { RadioGroup, RadioGroupItem } from '@/components/ui/radio-group'
import { todayIso } from '@/lib/format'
import type { Strings } from '@/lib/i18n'

export type Intake = Schemas['IntakeIn']

/** Digits only; drops a leading 0 or +91. Matches the backend's rule. */
function normalizePhone(raw: string): string {
  const digits = raw.replace(/\D/g, '')
  return digits.length > 10 && /^(91|0)/.test(digits) ? digits.slice(-10) : digits
}

function yearsAgo(years: number): string {
  const date = new Date(`${todayIso()}T00:00:00`)
  date.setFullYear(date.getFullYear() - years)
  return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, '0')}-${String(date.getDate()).padStart(2, '0')}`
}

function makeSchema(t: Strings, phoneRequired: boolean, askCode: boolean) {
  return z
    .object({
      code: z.string().trim(),
      name: z.string().trim().min(1, t.required),
      knowsOnlyAge: z.boolean(),
      date_of_birth: z.string(),
      age: z.string(),
      gender: z.string().refine((v) => ['male', 'female', 'other'].includes(v), t.required),
      place: z.string().trim(),
      phone: z.string().trim(),
      visited_before: z.enum(['yes', 'no', '']),
      patient_id: z.string().trim(),
    })
    .superRefine((v, ctx) => {
      if (askCode && !v.code) ctx.addIssue({ code: 'custom', path: ['code'], message: t.required })
      if (v.knowsOnlyAge) {
        const age = Number(v.age)
        if (v.age === '' || !Number.isInteger(age) || age < 0 || age > 120) {
          ctx.addIssue({ code: 'custom', path: ['age'], message: t.badAge })
        }
      } else if (!v.date_of_birth || v.date_of_birth > todayIso() || v.date_of_birth < '1900-01-01') {
        ctx.addIssue({ code: 'custom', path: ['date_of_birth'], message: t.badDate })
      }
      const phone = normalizePhone(v.phone)
      if (phone ? phone.length !== 10 : phoneRequired) {
        ctx.addIssue({ code: 'custom', path: ['phone'], message: phone ? t.badPhone : t.required })
      }
    })
}

type FormValues = z.infer<ReturnType<typeof makeSchema>>

/** Whole years between a yyyy-mm-dd date and today. */
function yearsSince(isoDate: string): number {
  const [y, m, d] = isoDate.split('-').map(Number)
  const [ty, tm, td] = todayIso().split('-').map(Number)
  return ty - y - (tm < m || (tm === m && td < d) ? 1 : 0)
}

function toIntake(v: FormValues, initial?: Intake): Intake {
  let dateOfBirth = v.knowsOnlyAge ? yearsAgo(Number(v.age)) : v.date_of_birth
  // Correcting a record: an approximate age left as it was keeps its stored date.
  if (
    v.knowsOnlyAge &&
    initial?.dob_approximate &&
    Number(v.age) === yearsSince(initial.date_of_birth)
  ) {
    dateOfBirth = initial.date_of_birth
  }
  return {
    name: v.name,
    date_of_birth: dateOfBirth,
    dob_approximate: v.knowsOnlyAge,
    gender: v.gender as Intake['gender'],
    place: v.place,
    phone: normalizePhone(v.phone),
    visited_before: v.visited_before === '' ? null : v.visited_before === 'yes',
    patient_id: v.patient_id,
  }
}

type Props = {
  t: Strings
  phoneRequired: boolean
  /** Public form only: today's code and "visited before?". */
  publicForm?: { initialCode: string }
  busy: boolean
  submitLabel: string
  onSubmit: (intake: Intake, code: string) => void
  footer?: ReactNode
  /** Correcting an existing record: the form starts from it and has no patient ID box. */
  initial?: Intake
}

export function PatientForm({
  t,
  phoneRequired,
  publicForm,
  busy,
  submitLabel,
  onSubmit,
  footer,
  initial,
}: Props) {
  const {
    register,
    control,
    handleSubmit,
    formState: { errors },
  } = useForm<FormValues>({
    resolver: zodResolver(makeSchema(t, phoneRequired, Boolean(publicForm))),
    defaultValues: {
      code: publicForm?.initialCode ?? '',
      name: initial?.name ?? '',
      knowsOnlyAge: initial?.dob_approximate ?? false,
      date_of_birth: initial && !initial.dob_approximate ? initial.date_of_birth : '',
      age: initial?.dob_approximate ? String(yearsSince(initial.date_of_birth)) : '',
      gender: initial?.gender ?? '',
      place: initial?.place ?? '',
      phone: initial?.phone ?? '',
      visited_before: '',
      patient_id: '',
    },
  })
  const knowsOnlyAge = useWatch({ control, name: 'knowsOnlyAge' })
  const visitedBefore = useWatch({ control, name: 'visited_before' })

  return (
    <form
      className="grid gap-5"
      noValidate
      onSubmit={handleSubmit((values) => onSubmit(toIntake(values, initial), values.code))}
    >
      {publicForm && (
        <Field label={t.code} help={t.codeHelp} error={errors.code?.message} htmlFor="code">
          <Input
            id="code"
            inputMode="numeric"
            autoComplete="off"
            className="text-lg tracking-widest"
            {...register('code')}
          />
        </Field>
      )}

      <Field label={t.name} error={errors.name?.message} htmlFor="name">
        <Input id="name" autoComplete="name" {...register('name')} />
      </Field>

      {knowsOnlyAge ? (
        <Field label={t.age} error={errors.age?.message} htmlFor="age">
          <Input id="age" type="number" inputMode="numeric" min={0} max={120} {...register('age')} />
        </Field>
      ) : (
        <Field label={t.dateOfBirth} error={errors.date_of_birth?.message} htmlFor="dob">
          <Input id="dob" type="date" max={todayIso()} {...register('date_of_birth')} />
        </Field>
      )}
      <Controller
        control={control}
        name="knowsOnlyAge"
        render={({ field }) => (
          <Label className="-mt-3 font-normal">
            <Checkbox
              aria-label={t.onlyKnowAge}
              checked={field.value}
              onCheckedChange={(checked) => field.onChange(checked)}
            />
            {t.onlyKnowAge}
          </Label>
        )}
      />

      <Field label={t.gender} error={errors.gender?.message}>
        <Controller
          control={control}
          name="gender"
          render={({ field }) => (
            <RadioGroup
              value={field.value}
              onValueChange={(value) => field.onChange(value)}
              className="flex flex-wrap gap-5"
            >
              {(['female', 'male', 'other'] as const).map((g) => (
                <Label key={g} className="font-normal">
                  <RadioGroupItem value={g} aria-label={t[g]} />
                  {t[g]}
                </Label>
              ))}
            </RadioGroup>
          )}
        />
      </Field>

      <Field label={t.place} optional={t.optional} error={errors.place?.message} htmlFor="place">
        <Input id="place" {...register('place')} />
      </Field>

      <Field
        label={t.phone}
        optional={phoneRequired ? undefined : t.optional}
        error={errors.phone?.message}
        htmlFor="phone"
      >
        <Input id="phone" type="tel" inputMode="tel" autoComplete="tel" {...register('phone')} />
      </Field>

      {publicForm && (
        <Field label={t.visitedBefore}>
          <Controller
            control={control}
            name="visited_before"
            render={({ field }) => (
              <RadioGroup
                value={field.value}
                onValueChange={(value) => field.onChange(value)}
                className="flex gap-5"
              >
                <Label className="font-normal">
                  <RadioGroupItem value="yes" aria-label={t.yes} />
                  {t.yes}
                </Label>
                <Label className="font-normal">
                  <RadioGroupItem value="no" aria-label={t.no} />
                  {t.no}
                </Label>
              </RadioGroup>
            )}
          />
        </Field>
      )}

      {((!publicForm && !initial) || visitedBefore === 'yes') && (
        <Field label={t.patientId} help={t.patientIdHelp} optional={t.optional} htmlFor="pid">
          <Input id="pid" autoComplete="off" {...register('patient_id')} />
        </Field>
      )}

      <Button type="submit" size="lg" className="h-11 text-base" disabled={busy}>
        {busy ? t.submitting : submitLabel}
      </Button>
      {footer}
    </form>
  )
}

function Field({
  label,
  help,
  optional,
  error,
  htmlFor,
  children,
}: {
  label: string
  help?: string
  optional?: string
  error?: string
  htmlFor?: string
  children: ReactNode
}) {
  return (
    <div className="grid gap-2">
      <Label htmlFor={htmlFor}>
        {label}
        {optional && <span className="font-normal text-muted-foreground">{optional}</span>}
      </Label>
      {children}
      {help && !error && <p className="text-xs text-muted-foreground">{help}</p>}
      {error && <p className="text-sm text-destructive">{error}</p>}
    </div>
  )
}
