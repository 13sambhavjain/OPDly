import { ArrowDown, ArrowUp, Plus, X } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Checkbox } from '@/components/ui/checkbox'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { NativeSelect } from '@/components/ui/native-select'
import { Textarea } from '@/components/ui/textarea'
import { randomUUID } from '@/lib/random'
import { type FieldDef, type FieldDraft, keyFrom } from '@/lib/settings'

const TYPES: { value: FieldDef['type']; label: string }[] = [
  { value: 'number', label: 'Number' },
  { value: 'text', label: 'Text' },
  { value: 'date', label: 'Date' },
  { value: 'choice', label: 'Choice from a list' },
  { value: 'yes_no', label: 'Yes or no' },
]

function numberOrNull(value: string): number | null {
  return value.trim() === '' || !Number.isFinite(Number(value)) ? null : Number(value)
}

/**
 * Edit a list of clinic-defined fields (D-0001). A field that exists keeps its
 * type, because values are stored under its key (D-0009). Removing one keeps the
 * values already stored.
 */
export function FieldListEditor({
  name,
  drafts,
  onChange,
  printable = true,
}: {
  name: string
  drafts: FieldDraft[]
  onChange: (drafts: FieldDraft[]) => void
  printable?: boolean
}) {
  const update = (
    index: number,
    change: Omit<Partial<FieldDraft>, 'def'> & { def?: Partial<FieldDef> },
  ) =>
    onChange(
      drafts.map((d, n) =>
        n === index ? { ...d, ...change, def: { ...d.def, ...(change.def ?? {}) } } : d,
      ),
    )
  const move = (index: number, by: -1 | 1) => {
    const next = [...drafts]
    ;[next[index], next[index + by]] = [next[index + by], next[index]]
    onChange(next)
  }

  function add() {
    const key = keyFrom(
      'new field',
      drafts.map((d) => d.def.key),
    )
    onChange([
      ...drafts,
      {
        id: randomUUID(),
        def: {
          key,
          label: '',
          type: 'text',
          units: [],
          options: [],
          required: false,
          on_patient_copy: true,
        },
        optionsText: '',
        isNew: true,
      },
    ])
  }

  return (
    <div className="grid gap-2">
      {drafts.length === 0 && <p className="text-sm text-muted-foreground">No fields.</p>}
      {drafts.map((draft, index) => {
        const { def } = draft
        const n = `${name} ${index + 1}`
        const units = def.units ?? []
        return (
          <div key={draft.id} className="grid gap-3 rounded-lg border p-3">
            <div className="flex flex-wrap items-end gap-2">
              <div className="grid min-w-48 flex-1 gap-1">
                <Label htmlFor={`${name}-${index}-label`} className="text-xs">
                  Name
                </Label>
                <Input
                  id={`${name}-${index}-label`}
                  maxLength={60}
                  value={def.label}
                  onChange={(e) => {
                    const label = e.target.value
                    // A new field's key follows its name until it is saved.
                    const taken = drafts.filter((_, m) => m !== index).map((d) => d.def.key)
                    update(index, {
                      def: draft.isNew ? { label, key: keyFrom(label, taken) } : { label },
                    })
                  }}
                />
              </div>
              <div className="grid gap-1">
                <Label htmlFor={`${name}-${index}-type`} className="text-xs">
                  Type
                </Label>
                <NativeSelect
                  id={`${name}-${index}-type`}
                  className="w-44"
                  disabled={!draft.isNew || Boolean(def.calculation)}
                  value={def.type}
                  onChange={(e) =>
                    update(index, { def: { type: e.target.value as FieldDef['type'] } })
                  }
                >
                  {TYPES.map((t) => (
                    <option key={t.value} value={t.value}>
                      {t.label}
                    </option>
                  ))}
                </NativeSelect>
              </div>
              <div className="ml-auto flex">
                <Button
                  type="button"
                  size="icon-sm"
                  variant="ghost"
                  aria-label={`Move ${n} up`}
                  disabled={index === 0}
                  onClick={() => move(index, -1)}
                >
                  <ArrowUp />
                </Button>
                <Button
                  type="button"
                  size="icon-sm"
                  variant="ghost"
                  aria-label={`Move ${n} down`}
                  disabled={index === drafts.length - 1}
                  onClick={() => move(index, 1)}
                >
                  <ArrowDown />
                </Button>
                <Button
                  type="button"
                  size="icon-sm"
                  variant="ghost"
                  aria-label={`Remove ${n}`}
                  disabled={Boolean(def.calculation)}
                  onClick={() => onChange(drafts.filter((_, m) => m !== index))}
                >
                  <X />
                </Button>
              </div>
            </div>

            {def.type === 'choice' && (
              <div className="grid gap-1">
                <Label htmlFor={`${name}-${index}-options`} className="text-xs">
                  Choices, one per line
                </Label>
                <Textarea
                  id={`${name}-${index}-options`}
                  rows={3}
                  value={draft.optionsText}
                  onChange={(e) => update(index, { optionsText: e.target.value })}
                />
              </div>
            )}

            {def.type === 'number' ? (
              <div className="grid gap-1.5">
                <p className="text-xs text-muted-foreground">
                  Units it can be recorded in, the first being the usual one, each with the range
                  allowed. A value outside it isn't saved.
                </p>
                {units.map((unit, u) => (
                  // Units are only added or removed, never moved.
                  <div
                    key={`${u}-${units.length}`}
                    className="flex flex-wrap items-center gap-2 text-sm"
                  >
                    <Input
                      aria-label={`${n}: unit ${u + 1}`}
                      className="w-24"
                      placeholder="e.g. kg"
                      maxLength={20}
                      value={unit.unit}
                      onChange={(e) =>
                        update(index, {
                          def: {
                            units: units.map((x, m) =>
                              m === u ? { ...x, unit: e.target.value } : x,
                            ),
                          },
                        })
                      }
                    />
                    from
                    <Input
                      aria-label={`${n}: unit ${u + 1} lowest`}
                      className="w-24"
                      inputMode="decimal"
                      defaultValue={unit.min_value ?? ''}
                      onChange={(e) =>
                        update(index, {
                          def: {
                            units: units.map((x, m) =>
                              m === u ? { ...x, min_value: numberOrNull(e.target.value) } : x,
                            ),
                          },
                        })
                      }
                    />
                    to
                    <Input
                      aria-label={`${n}: unit ${u + 1} highest`}
                      className="w-24"
                      inputMode="decimal"
                      defaultValue={unit.max_value ?? ''}
                      onChange={(e) =>
                        update(index, {
                          def: {
                            units: units.map((x, m) =>
                              m === u ? { ...x, max_value: numberOrNull(e.target.value) } : x,
                            ),
                          },
                        })
                      }
                    />
                    <Button
                      type="button"
                      size="icon-sm"
                      variant="ghost"
                      aria-label={`${n}: remove unit ${u + 1}`}
                      onClick={() =>
                        update(index, { def: { units: units.filter((_, m) => m !== u) } })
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
                    onClick={() => update(index, { def: { units: [...units, { unit: '' }] } })}
                  >
                    <Plus /> {units.length === 0 ? 'A unit' : 'Another unit'}
                  </Button>
                </div>
              </div>
            ) : (
              def.type !== 'yes_no' &&
              def.type !== 'date' && (
                <div className="flex items-center gap-2 text-sm">
                  <Label htmlFor={`${name}-${index}-unit`} className="text-xs">
                    Shown beside the box
                  </Label>
                  <Input
                    id={`${name}-${index}-unit`}
                    className="w-28"
                    placeholder="e.g. mmHg"
                    maxLength={20}
                    value={units[0]?.unit ?? ''}
                    onChange={(e) =>
                      update(index, {
                        def: { units: e.target.value ? [{ unit: e.target.value }] : [] },
                      })
                    }
                  />
                </div>
              )
            )}

            <div className="flex flex-wrap items-center gap-x-6 gap-y-2">
              <Label className="font-normal">
                <Checkbox
                  aria-label={`${n}: required`}
                  checked={def.required}
                  onCheckedChange={(checked) =>
                    update(index, { def: { required: checked === true } })
                  }
                />
                Required before the visit is finished
              </Label>
              {printable && (
                <Label className="font-normal">
                  <Checkbox
                    aria-label={`${n}: on the patient's copy`}
                    checked={def.on_patient_copy}
                    onCheckedChange={(checked) =>
                      update(index, { def: { on_patient_copy: checked === true } })
                    }
                  />
                  On the patient's copy
                </Label>
              )}
              <span className="text-xs text-muted-foreground">Key: {def.key}</span>
            </div>
            {def.calculation === 'pregnancy' && (
              <p className="text-xs text-muted-foreground">
                Pregnancy weeks and the due date are worked out from this date, so it stays.
              </p>
            )}
          </div>
        )
      })}
      <div>
        <Button type="button" variant="outline" size="sm" onClick={add}>
          <Plus /> Add a field
        </Button>
      </div>
    </div>
  )
}
