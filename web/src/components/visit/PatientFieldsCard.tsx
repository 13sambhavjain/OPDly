import { useState } from 'react'
import { toast } from 'sonner'
import { Button } from '@/components/ui/button'
import { Card, CardAction, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { FieldInput } from '@/components/visit/FieldInput'
import {
  onlyFields,
  type PatientRecord,
  usePatientHistory,
  type Values,
  valueText,
  type VisitForm,
} from '@/lib/visit'

/** The clinic's patient fields, such as blood group. They stay the same across visits. */
export function PatientFieldsCard({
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
  // While editing: the values on screen. null when not editing.
  const [editing, setEditing] = useState<Values | null>(null)
  const [problems, setProblems] = useState<Record<string, string>>({})
  const fields = form.patient_fields
  if (fields.length === 0) return null

  function save(values: Values) {
    history.saveExtra.mutate(onlyFields(values, fields), {
      onSuccess: () => {
        toast.success('Patient details saved')
        setEditing(null)
      },
    })
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle>Patient details</CardTitle>
        {canEdit && !editing && (
          <CardAction>
            <Button variant="outline" size="sm" onClick={() => setEditing(patient.extra)}>
              Edit
            </Button>
          </CardAction>
        )}
      </CardHeader>
      <CardContent className="grid gap-3">
        {editing ? (
          <>
            {fields.map((field) => (
              <FieldInput
                key={field.key}
                field={field}
                value={editing[field.key]}
                onChange={(value) => {
                  const next = { ...editing }
                  if (value === undefined) delete next[field.key]
                  else next[field.key] = value
                  setEditing(next)
                }}
                onProblem={(message) => {
                  const next = { ...problems }
                  if (message) next[field.key] = message
                  else delete next[field.key]
                  setProblems(next)
                }}
              />
            ))}
            <div className="flex justify-end gap-2">
              <Button variant="outline" size="sm" onClick={() => setEditing(null)}>
                Cancel
              </Button>
              <Button
                size="sm"
                disabled={history.saveExtra.isPending || Object.keys(problems).length > 0}
                onClick={() => save(editing)}
              >
                Save
              </Button>
            </div>
          </>
        ) : (
          <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1 text-sm">
            {fields.map((field) => (
              <div key={field.key} className="contents">
                <dt className="text-muted-foreground">{field.label}</dt>
                <dd>{valueText(field, patient.extra[field.key]) || '—'}</dd>
              </div>
            ))}
          </dl>
        )}
      </CardContent>
    </Card>
  )
}
