import { X } from 'lucide-react'
import { useState } from 'react'
import { toast } from 'sonner'
import type { Schemas } from '@/api/client'
import { ConfirmDialog } from '@/components/ConfirmDialog'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { NativeSelect } from '@/components/ui/native-select'
import { type PatientRecord, usePatientHistory, type VisitForm } from '@/lib/visit'

type Relation = Schemas['FamilyHistoryIn']['relation']
type Entry = PatientRecord['family_history'][number]

/** Conditions in the patient's relatives, such as diabetes in a parent. */
export function FamilyHistoryCard({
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
  const [condition, setCondition] = useState('')
  const [relation, setRelation] = useState<Relation | ''>('')
  const [note, setNote] = useState('')
  const [deleting, setDeleting] = useState<Entry | null>(null)

  function add() {
    if (!relation) return
    history.addFamilyHistory.mutate(
      { condition, relation, note },
      {
        onSuccess: () => {
          setCondition('')
          setRelation('')
          setNote('')
        },
      },
    )
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle>Family history</CardTitle>
      </CardHeader>
      <CardContent className="grid gap-3">
        {patient.family_history.length === 0 && (
          <p className="text-sm text-muted-foreground">None recorded.</p>
        )}
        {patient.family_history.map((entry) => (
          <div key={entry.id} className="flex items-start gap-2">
            <div className="min-w-0 flex-1 text-sm">
              <p>
                <span className="font-medium">{entry.condition}</span> · {entry.relation_label}
              </p>
              {entry.note && <p className="text-muted-foreground">{entry.note}</p>}
            </div>
            {canEdit && (
              <Button
                variant="ghost"
                size="icon-sm"
                aria-label={`Delete ${entry.condition} (${entry.relation_label})`}
                onClick={() => setDeleting(entry)}
              >
                <X />
              </Button>
            )}
          </div>
        ))}

        {deleting && (
          <ConfirmDialog
            title={`Delete ${deleting.condition} (${deleting.relation_label})?`}
            confirmLabel="Delete for good"
            busy={history.deleteFamilyHistory.isPending}
            onClose={() => setDeleting(null)}
            onConfirm={() =>
              history.deleteFamilyHistory.mutate(deleting.id, {
                onSuccess: () => {
                  toast.success('Family history entry deleted')
                  setDeleting(null)
                },
              })
            }
          >
            <p>
              It is removed from this patient's record and from every past visit, and it can't be
              undone.
            </p>
          </ConfirmDialog>
        )}

        {canEdit && (
          <form
            className="grid gap-2 border-t pt-3"
            onSubmit={(e) => {
              e.preventDefault()
              add()
            }}
          >
            <datalist id="family-conditions">
              {form.family_conditions.map((c) => (
                <option key={c} value={c} />
              ))}
            </datalist>
            <div className="flex gap-2">
              <Input
                aria-label="Condition"
                placeholder="Condition"
                list="family-conditions"
                value={condition}
                onChange={(e) => setCondition(e.target.value)}
              />
              <NativeSelect
                aria-label="Relation"
                className="w-36"
                value={relation}
                onChange={(e) => setRelation(e.target.value as Relation | '')}
              >
                <option value="">Relation…</option>
                {form.relations.map((r) => (
                  <option key={r.value} value={r.value}>
                    {r.label}
                  </option>
                ))}
              </NativeSelect>
            </div>
            <div className="flex gap-2">
              <Input
                aria-label="Family history note"
                placeholder="Note (optional)"
                value={note}
                onChange={(e) => setNote(e.target.value)}
              />
              <Button
                type="submit"
                variant="outline"
                disabled={!condition.trim() || !relation || history.addFamilyHistory.isPending}
              >
                Add
              </Button>
            </div>
          </form>
        )}
      </CardContent>
    </Card>
  )
}
