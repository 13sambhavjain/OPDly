import { type ReactNode, useState } from 'react'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { NativeSelect } from '@/components/ui/native-select'
import {
  type FieldDef,
  type FieldValue,
  isMeasurement,
  rememberUnit,
  startingUnit,
} from '@/lib/visit'

/**
 * Why a number can't be saved, or null when it can. Mirrors the backend's
 * check. A field with units has a range for each unit.
 */
function numberProblem(field: FieldDef, text: string, unitName: string): string | null {
  const value = Number(text)
  if (!Number.isFinite(value)) return `${field.label} must be a number.`
  const range = field.units?.find((u) => u.unit === unitName) ?? field
  const low = range.min_value ?? null
  const high = range.max_value ?? null
  if ((low !== null && value < low) || (high !== null && value > high)) {
    const unit = unitName ? ` ${unitName}` : ''
    if (low !== null && high !== null) {
      return `${field.label} must be between ${low} and ${high}${unit}.`
    }
    return low !== null
      ? `${field.label} must be at least ${low}${unit}.`
      : `${field.label} must be at most ${high}${unit}.`
  }
  return null
}

type Props = {
  field: FieldDef
  value: FieldValue | undefined
  /** Called with the value to store, or undefined to clear the field. */
  onChange: (value: FieldValue | undefined) => void
  /** Called with a message while the typed text can't be saved, and null once it can. */
  onProblem?: (message: string | null) => void
}

/** One clinic-defined field, as an input that fits its type (D-0001). */
export function FieldInput({ field, value, onChange, onProblem }: Props) {
  const id = `field-${field.key}`
  const units = field.units ?? []
  // With several units, a picker beside the box shows the unit instead.
  const unit = units.length === 1 ? units[0].unit : ''
  const label = (
    <Label htmlFor={id} className="text-muted-foreground">
      {field.label}
      {unit && <span className="font-normal"> ({unit})</span>}
      {field.required && <span className="text-destructive"> *</span>}
    </Label>
  )

  if (field.type === 'number') {
    return (
      <NumberInput
        id={id}
        label={label}
        field={field}
        value={value}
        onChange={onChange}
        onProblem={onProblem}
      />
    )
  }
  if (field.type === 'choice' || field.type === 'yes_no') {
    const options =
      field.type === 'yes_no'
        ? [
            { value: 'yes', label: 'Yes' },
            { value: 'no', label: 'No' },
          ]
        : (field.options ?? []).map((o) => ({ value: o, label: o }))
    let current = String(value ?? '')
    if (field.type === 'yes_no') current = value === undefined ? '' : value ? 'yes' : 'no'
    return (
      <div className="grid gap-1.5">
        {label}
        <NativeSelect
          id={id}
          value={current}
          onChange={(e) => {
            const next = e.target.value
            if (!next) onChange(undefined)
            else onChange(field.type === 'yes_no' ? next === 'yes' : next)
          }}
        >
          <option value="">—</option>
          {options.map((o) => (
            <option key={o.value} value={o.value}>
              {o.label}
            </option>
          ))}
        </NativeSelect>
      </div>
    )
  }
  return (
    <div className="grid gap-1.5">
      {label}
      <Input
        id={id}
        type={field.type === 'date' ? 'date' : 'text'}
        value={String(value ?? '')}
        onChange={(e) => onChange(e.target.value === '' ? undefined : e.target.value)}
      />
    </div>
  )
}

/** "62.5 kg" for a value with its unit, "62.5" for a plain number. */
function numberKey(value: FieldValue | undefined): string {
  if (value === undefined) return ''
  return isMeasurement(value) ? `${value.value} ${value.unit}` : String(value)
}

function NumberInput({
  id,
  label,
  field,
  value,
  onChange,
  onProblem,
}: Props & { id: string; label: ReactNode }) {
  const units = field.units ?? []
  const number = (v: FieldValue | undefined) => (isMeasurement(v) ? v.value : v)
  // The text as typed, so "62." can sit on screen while the stored value stays 62.
  const [text, setText] = useState(value === undefined ? '' : String(number(value)))
  // A value keeps the unit it was recorded in. A new one starts in the unit
  // this device used last for the field, or the clinic's default.
  const [unit, setUnit] = useState(isMeasurement(value) ? value.unit : startingUnit(field))
  const [problem, setProblem] = useState<string | null>(null)
  // When the value changes from outside (merged in from another device), show
  // it. Adjusting state during render like this is React's pattern for
  // "reset some state when a prop changes".
  const [shown, setShown] = useState(numberKey(value))
  if (numberKey(value) !== shown) {
    setShown(numberKey(value))
    const typed = text.trim() === '' ? undefined : Number(text)
    if (typed !== number(value)) setText(value === undefined ? '' : String(number(value)))
    if (isMeasurement(value)) setUnit(value.unit)
  }

  function change(next: string, nextUnit: string) {
    setText(next)
    const trimmed = next.trim()
    const found = trimmed === '' ? null : numberProblem(field, trimmed, nextUnit)
    setProblem(found)
    onProblem?.(found)
    if (found) return
    if (trimmed === '') onChange(undefined)
    else onChange(units.length > 0 ? { value: Number(trimmed), unit: nextUnit } : Number(trimmed))
  }

  return (
    <div className="grid gap-1.5">
      {label}
      <div className="flex gap-1">
        <Input
          id={id}
          inputMode="decimal"
          value={text}
          aria-invalid={problem !== null}
          onChange={(e) => change(e.target.value, unit)}
        />
        {units.length > 1 && (
          <NativeSelect
            aria-label={`${field.label} unit`}
            className="w-16 shrink-0 px-1"
            value={unit}
            onChange={(e) => {
              // The number stays as typed: switching says which unit it was measured in.
              setUnit(e.target.value)
              rememberUnit(field, e.target.value)
              change(text, e.target.value)
            }}
          >
            {units.map((u) => (
              <option key={u.unit} value={u.unit}>
                {u.unit}
              </option>
            ))}
          </NativeSelect>
        )}
      </div>
      {problem && <p className="text-xs text-destructive">{problem}</p>}
    </div>
  )
}
