import { ArrowDown, ArrowUp, Plus, X } from 'lucide-react'
import { type FormEvent, useState } from 'react'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Checkbox } from '@/components/ui/checkbox'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Textarea } from '@/components/ui/textarea'
import { randomUUID } from '@/lib/random'
import {
  defsFrom,
  draftsFrom,
  type FieldDraft,
  fieldProblem,
  keyFrom,
  type ListSettings,
  useListSettings,
  useSaveListSettings,
} from '@/lib/settings'
import { FieldListEditor } from './FieldListEditor'

type ConditionDraft = {
  id: string
  key: string
  label: string
  highlight: boolean
  fields: FieldDraft[]
  isNew: boolean
}

const lines = (text: string) =>
  text
    .split('\n')
    .map((line) => line.trim())
    .filter(Boolean)

/** Special conditions, symptoms and family-history conditions the visit screen offers. */
export function ListsCard({ canChange }: { canChange: boolean }) {
  const settings = useListSettings()
  if (!settings.data) return null
  return (
    <ListsForm key={JSON.stringify(settings.data)} current={settings.data} canChange={canChange} />
  )
}

function ListsForm({ current, canChange }: { current: ListSettings; canChange: boolean }) {
  const save = useSaveListSettings()
  const [conditions, setConditions] = useState<ConditionDraft[]>(() =>
    (current.conditions ?? []).map((c) => ({
      id: randomUUID(),
      key: c.key,
      label: c.label,
      highlight: c.highlight,
      fields: draftsFrom(c.fields ?? []),
      isNew: false,
    })),
  )
  const [symptoms, setSymptoms] = useState((current.symptoms ?? []).join('\n'))
  const [family, setFamily] = useState((current.family_conditions ?? []).join('\n'))

  const update = (index: number, change: Partial<ConditionDraft>) =>
    setConditions(conditions.map((c, n) => (n === index ? { ...c, ...change } : c)))
  const move = (index: number, by: -1 | 1) => {
    const next = [...conditions]
    ;[next[index], next[index + by]] = [next[index + by], next[index]]
    setConditions(next)
  }
  const problem = conditions.some((c) => !c.label.trim())
    ? 'Every condition needs a name.'
    : (conditions.map((c) => fieldProblem(c.fields)).find(Boolean) ?? '')

  function submit(event: FormEvent) {
    event.preventDefault()
    save.mutate({
      conditions: conditions.map((c) => ({
        key: c.key,
        label: c.label.trim(),
        highlight: c.highlight,
        fields: defsFrom(c.fields),
      })),
      symptoms: lines(symptoms),
      family_conditions: lines(family),
    })
  }

  return (
    <form onSubmit={submit}>
      <fieldset disabled={!canChange} className="grid gap-6">
        <Card>
          <CardHeader>
            <CardTitle>Special conditions</CardTitle>
            <CardDescription>
              Kept on the patient's record, such as pregnancy or a drug allergy, with any details of
              their own. Highlighted ones show in red beside the patient's name. A condition a
              patient still has stays on the list.
            </CardDescription>
          </CardHeader>
          <CardContent className="grid gap-3">
            {conditions.map((condition, index) => (
              <div key={condition.id} className="grid gap-3 rounded-lg border p-3">
                <div className="flex flex-wrap items-center gap-2">
                  <Input
                    aria-label={`Condition ${index + 1}`}
                    className="max-w-xs"
                    maxLength={60}
                    value={condition.label}
                    onChange={(e) => {
                      const label = e.target.value
                      const taken = conditions.filter((_, n) => n !== index).map((c) => c.key)
                      update(
                        index,
                        condition.isNew ? { label, key: keyFrom(label, taken) } : { label },
                      )
                    }}
                  />
                  <Label className="font-normal">
                    <Checkbox
                      aria-label={`Highlight ${condition.label || `condition ${index + 1}`}`}
                      checked={condition.highlight}
                      onCheckedChange={(checked) => update(index, { highlight: checked === true })}
                    />
                    Highlight
                  </Label>
                  <span className="text-xs text-muted-foreground">Key: {condition.key}</span>
                  <div className="ml-auto flex">
                    <Button
                      type="button"
                      size="icon-sm"
                      variant="ghost"
                      aria-label={`Move ${condition.label} up`}
                      disabled={index === 0}
                      onClick={() => move(index, -1)}
                    >
                      <ArrowUp />
                    </Button>
                    <Button
                      type="button"
                      size="icon-sm"
                      variant="ghost"
                      aria-label={`Move ${condition.label} down`}
                      disabled={index === conditions.length - 1}
                      onClick={() => move(index, 1)}
                    >
                      <ArrowDown />
                    </Button>
                    <Button
                      type="button"
                      size="icon-sm"
                      variant="ghost"
                      aria-label={`Remove ${condition.label || `condition ${index + 1}`}`}
                      onClick={() => setConditions(conditions.filter((_, n) => n !== index))}
                    >
                      <X />
                    </Button>
                  </div>
                </div>
                <details open={condition.fields.length > 0}>
                  <summary className="cursor-pointer text-sm text-muted-foreground">
                    Its details ({condition.fields.length})
                  </summary>
                  <div className="pt-2">
                    <FieldListEditor
                      name={`${condition.label || 'Condition'} detail`}
                      drafts={condition.fields}
                      printable={false}
                      onChange={(fields) => update(index, { fields })}
                    />
                  </div>
                </details>
              </div>
            ))}
            <div>
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={() =>
                  setConditions([
                    ...conditions,
                    {
                      id: randomUUID(),
                      key: keyFrom(
                        'condition',
                        conditions.map((c) => c.key),
                      ),
                      label: '',
                      highlight: false,
                      fields: [],
                      isNew: true,
                    },
                  ])
                }
              >
                <Plus /> Add a condition
              </Button>
            </div>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Symptoms and family history</CardTitle>
            <CardDescription>
              Offered as quick picks in a visit, one per line. Anything else can still be typed.
            </CardDescription>
          </CardHeader>
          <CardContent className="grid gap-4 sm:grid-cols-2">
            <div className="grid gap-1.5">
              <Label htmlFor="list-symptoms">Symptoms</Label>
              <Textarea
                id="list-symptoms"
                rows={10}
                value={symptoms}
                onChange={(e) => setSymptoms(e.target.value)}
              />
            </div>
            <div className="grid gap-1.5">
              <Label htmlFor="list-family">Family history conditions</Label>
              <Textarea
                id="list-family"
                rows={10}
                value={family}
                onChange={(e) => setFamily(e.target.value)}
              />
            </div>
          </CardContent>
        </Card>

        {canChange && (
          <div className="flex items-center gap-3">
            <Button type="submit" disabled={problem !== '' || save.isPending}>
              Save lists
            </Button>
            {problem && <p className="text-sm text-destructive">{problem}</p>}
          </div>
        )}
      </fieldset>
    </form>
  )
}
