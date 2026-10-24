import type { Schemas } from '@/api/client'
import { genderShort } from '@/lib/format'

/** One line about a patient record: ID, age, gender, place, phone. */
export function PatientSummary({ patient }: { patient: Schemas['PatientOut'] }) {
  return (
    <div className="min-w-0">
      <p className="truncate font-medium">{patient.name}</p>
      <p className="text-sm text-muted-foreground">
        {[
          patient.clinic_patient_id,
          `${patient.age} ${genderShort(patient.gender)}`,
          patient.place,
          patient.phone,
        ]
          .filter(Boolean)
          .join(' · ')}
      </p>
    </div>
  )
}
