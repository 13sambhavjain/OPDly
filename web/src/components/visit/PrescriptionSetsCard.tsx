import { Repeat, Save } from 'lucide-react'
import { useState } from 'react'
import { toast } from 'sonner'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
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
import { formatDate } from '@/lib/format'
import {
  isEmptyPrescription,
  lastPrescription,
  type Rows,
  type PrescriptionSet,
  setRows,
  setsForSymptoms,
  useSaveSet,
  useSets,
} from '@/lib/sets'
import type { Content, Visit } from '@/lib/visit'

/**
 * Prescription sets in a visit (requirements §3, D-0013): the sets whose tags
 * match the visit's symptoms, any other set, and the patient's last
 * prescription. Each adds the rows the visit doesn't have yet; a medicine on
 * the clinic's list gets its dose filled in as if picked.
 */
export function PrescriptionSetsCard({
  visit,
  draft,
  canSaveSet,
  blockedBy,
  onAdd,
}: {
  visit: Visit
  draft: Content
  canSaveSet: boolean
  /** Who is editing a section a set writes in. Adding waits until they are done (D-0016). */
  blockedBy?: string
  /** Adds the rows to the visit; `label` names where they came from. */
  onAdd: (rows: Rows | PrescriptionSet, label: string) => void
}) {
  const sets = useSets()
  const [saving, setSaving] = useState(false)
  const all = sets.data ?? []
  const suggested = setsForSymptoms(
    all,
    draft.symptoms.map((s) => s.name),
  )
  const last = lastPrescription(visit)

  return (
    <Card>
      <CardHeader>
        <CardTitle>Prescription sets</CardTitle>
      </CardHeader>
      <CardContent className="grid gap-3">
        {blockedBy && (
          <p className="text-sm text-muted-foreground">
            {blockedBy} is editing part of the prescription. A set can be added once they are done.
          </p>
        )}
        {suggested.length > 0 && (
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-sm text-muted-foreground">For these symptoms:</span>
            {suggested.map(({ set }) => (
              <Button
                key={set.id}
                variant="outline"
                size="sm"
                disabled={Boolean(blockedBy)}
                onClick={() => onAdd(set, set.name)}
              >
                {set.name}
              </Button>
            ))}
          </div>
        )}
        <div className="flex flex-wrap items-center gap-2">
          {all.length > 0 && (
            <NativeSelect
              aria-label="Add a prescription set"
              className="w-auto"
              value=""
              disabled={Boolean(blockedBy)}
              onChange={(e) => {
                const found = all.find((s) => s.id === Number(e.target.value))
                if (found) onAdd(found, found.name)
              }}
            >
              <option value="">Add a set…</option>
              {all.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.name}
                </option>
              ))}
            </NativeSelect>
          )}
          {last && (
            <Button
              variant="outline"
              size="sm"
              disabled={Boolean(blockedBy)}
              onClick={() => onAdd(last.rows, `the visit of ${formatDate(last.startedAt)}`)}
            >
              <Repeat /> Repeat last prescription ({formatDate(last.startedAt)})
            </Button>
          )}
          {canSaveSet && (
            <Button
              variant="ghost"
              size="sm"
              className="ml-auto"
              disabled={isEmptyPrescription(setRows(draft))}
              onClick={() => setSaving(true)}
            >
              <Save /> Save as a set
            </Button>
          )}
        </div>
        {all.length === 0 && !last && (
          <p className="text-sm text-muted-foreground">
            No sets yet. Write a prescription and save it as a set, or add sets on the Sets
            screen.
          </p>
        )}
      </CardContent>
      {saving && <SaveSetDialog draft={draft} onClose={() => setSaving(false)} />}
    </Card>
  )
}

/** Save this visit's medicines, precautions, procedures and tests as a new set. */
function SaveSetDialog({ draft, onClose }: { draft: Content; onClose: () => void }) {
  const symptoms = [...new Set(draft.symptoms.map((s) => s.name.trim()).filter(Boolean))]
  const [name, setName] = useState('')
  const [tags, setTags] = useState<string[]>(symptoms)
  const [keepDoses, setKeepDoses] = useState(false)
  const save = useSaveSet()
  const written = setRows(draft)
  // A dose written for this patient (say, per kg) would be wrong for the next
  // one, so medicines on the clinic's list leave theirs out unless asked.
  const rows = {
    ...written,
    medicines: written.medicines.map((m) =>
      keepDoses || m.drug_id == null ? m : { ...m, dose: '' },
    ),
  }
  const counts = [
    [rows.medicines.length, 'medicine'],
    [rows.precautions.length, 'precaution'],
    [rows.procedures.length, 'procedure'],
    [rows.tests.length, 'test'],
  ] as const

  function submit() {
    save.mutate(
      { body: { name, tags, ...rows } },
      {
        onSuccess: () => {
          toast.success(`Saved as the set ${name.trim()}`)
          onClose()
        },
      },
    )
  }

  return (
    <Dialog open onOpenChange={(open) => !open && onClose()}>
      <DialogContent className="sm:max-w-md">
        <DialogHeader>
          <DialogTitle>Save as a set</DialogTitle>
          <DialogDescription>
            {counts
              .filter(([count]) => count > 0)
              .map(([count, what]) => `${count} ${what}${count === 1 ? '' : 's'}`)
              .join(', ')}
            .
          </DialogDescription>
        </DialogHeader>
        <div className="grid gap-4">
          <div className="grid gap-1.5">
            <Label htmlFor="set-name">Name</Label>
            <Input
              id="set-name"
              autoFocus
              placeholder="e.g. Viral fever (adult)"
              value={name}
              onChange={(e) => setName(e.target.value)}
            />
          </div>
          <div className="grid gap-1">
            <Label className="font-normal">
              <Checkbox
                aria-label="Keep the doses written here"
                checked={keepDoses}
                onCheckedChange={(checked) => setKeepDoses(checked === true)}
              />
              Keep the doses written here
            </Label>
            <p className="text-xs text-muted-foreground">
              Without them, a medicine from the clinic's list gets its dose from its rules for each
              patient. Medicines typed by hand keep their dose.
            </p>
          </div>
          {symptoms.length > 0 && (
            <div className="grid gap-2">
              <Label className="font-medium">Suggest it for these symptoms</Label>
              {symptoms.map((symptom) => (
                <Label key={symptom} className="font-normal">
                  <Checkbox
                    aria-label={symptom}
                    checked={tags.includes(symptom)}
                    onCheckedChange={(checked) =>
                      setTags((now) =>
                        checked ? [...now, symptom] : now.filter((t) => t !== symptom),
                      )
                    }
                  />
                  {symptom}
                </Label>
              ))}
            </div>
          )}
        </div>
        <DialogFooter>
          <Button variant="outline" onClick={onClose}>
            Cancel
          </Button>
          <Button disabled={!name.trim() || save.isPending} onClick={submit}>
            Save set
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
