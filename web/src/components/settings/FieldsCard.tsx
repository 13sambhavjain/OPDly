import { type FormEvent, useState } from 'react'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import {
  defsFrom,
  draftsFrom,
  type FieldSettings,
  fieldProblem,
  useFieldSettings,
  useSaveFieldSettings,
} from '@/lib/settings'
import { FieldListEditor } from './FieldListEditor'

/** The clinic's own fields on the patient's record and at each visit (D-0001). */
export function FieldsCard({ canChange }: { canChange: boolean }) {
  const settings = useFieldSettings()
  if (!settings.data) return null
  return (
    <FieldsForm key={JSON.stringify(settings.data)} current={settings.data} canChange={canChange} />
  )
}

function FieldsForm({ current, canChange }: { current: FieldSettings; canChange: boolean }) {
  const save = useSaveFieldSettings()
  const [patient, setPatient] = useState(() => draftsFrom(current.patient ?? []))
  const [visit, setVisit] = useState(() => draftsFrom(current.visit ?? []))
  const problem = fieldProblem(patient) || fieldProblem(visit)

  function submit(event: FormEvent) {
    event.preventDefault()
    save.mutate({ patient: defsFrom(patient), visit: defsFrom(visit) })
  }

  return (
    <form onSubmit={submit}>
      <fieldset disabled={!canChange} className="grid gap-6">
        <Card>
          <CardHeader>
            <CardTitle>Visit fields</CardTitle>
            <CardDescription>
              Recorded at each visit, such as weight and BP. Dose rules can check them. A field
              keeps its type once it exists; a field taken away keeps the values already recorded.
            </CardDescription>
          </CardHeader>
          <CardContent>
            <FieldListEditor name="Visit field" drafts={visit} onChange={setVisit} />
          </CardContent>
        </Card>
        <Card>
          <CardHeader>
            <CardTitle>Patient fields</CardTitle>
            <CardDescription>
              Kept on the patient's record, such as blood group, and corrected from there.
            </CardDescription>
          </CardHeader>
          <CardContent>
            <FieldListEditor name="Patient field" drafts={patient} onChange={setPatient} />
          </CardContent>
        </Card>
        {canChange && (
          <div className="flex items-center gap-3">
            <Button type="submit" disabled={problem !== '' || save.isPending}>
              Save fields
            </Button>
            {problem && <p className="text-sm text-destructive">{problem}</p>}
          </div>
        )}
      </fieldset>
    </form>
  )
}
