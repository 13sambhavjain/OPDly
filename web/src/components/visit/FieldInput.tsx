import { type ReactNode, useState } from 'react'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { NativeSelect } from '@/components/ui/native-select'
import type { FieldDef, FieldValue } from '@/lib/visit'

/** Why a number can't be saved, or null when it can. Mirrors the backend's check. */
function numberProblem(field: FieldDef, text: string): string | null {
  const value = Number(text)
  if (!Number.isFinite(value)) return `${field.label} must be a number.`
  const low = field.min_value ?? null
  const high = field.max_value ?? null
  if ((low !== null && value < low) || (high !== null && value > high)) {
    const unit = field.unit ? ` ${field.unit}` : ''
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
  const label = (
    <Label htmlFor={id} className="text-muted-foreground">
      {field.label}
      {field.unit && <span className="font-normal"> ({field.unit})</span>}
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

function NumberInput({
  id,
  label,
  field,
  value,
  onChange,
  onProblem,
}: Props & { id: string; label: ReactNode }) {
  // The text as typed, so "62." can sit on screen while the stored value stays 62.
  const [text, setText] = useState(value === undefined ? '' : String(value))
  const [problem, setProblem] = useState<string | null>(null)
  // When the value changes from outside (merged in from another device), show
  // it. Adjusting state during render like this is React's pattern for
  // "reset some state when a prop changes".
  const [shown, setShown] = useState(value)
  if (value !== shown) {
    setShown(value)
    const typed = text.trim() === '' ? undefined : Number(text)
    if (typed !== value) setText(value === undefined ? '' : String(value))
  }

  function change(next: string) {
    setText(next)
    const trimmed = next.trim()
    const found = trimmed === '' ? null : numberProblem(field, trimmed)
    setProblem(found)
    onProblem?.(found)
    if (found) return
    onChange(trimmed === '' ? undefined : Number(trimmed))
  }

  return (
    <div className="grid gap-1.5">
      {label}
      <Input
        id={id}
        inputMode="decimal"
        value={text}
        aria-invalid={problem !== null}
        onChange={(e) => change(e.target.value)}
      />
      {problem && <p className="text-xs text-destructive">{problem}</p>}
    </div>
  )
}
