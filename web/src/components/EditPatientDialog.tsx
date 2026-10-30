import { toast } from 'sonner'
import type { Schemas } from '@/api/client'
import { type Intake, PatientForm } from '@/components/PatientForm'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { strings } from '@/lib/i18n'
import { useUpdatePatient } from '@/lib/queue'

/** Staff correct a patient's own details, such as a name typed wrongly on the QR form. */
export function EditPatientDialog({
  patient,
  onClose,
}: {
  patient: Schemas['PatientOut'] | null
  onClose: () => void
}) {
  const update = useUpdatePatient()
  if (!patient) return null

  const initial: Intake = {
    name: patient.name,
    date_of_birth: patient.date_of_birth,
    dob_approximate: patient.dob_approximate,
    gender: patient.gender as Intake['gender'],
    place: patient.place,
    phone: patient.phone,
    visited_before: null,
    patient_id: '',
  }

  function save({ name, date_of_birth, dob_approximate, gender, place, phone }: Intake) {
    update.mutate(
      { id: patient!.id, body: { name, date_of_birth, dob_approximate, gender, place, phone } },
      {
        onSuccess: (saved) => {
          toast.success(`Details saved for ${saved.clinic_patient_id}`)
          onClose()
        },
      },
    )
  }

  return (
    <Dialog open onOpenChange={(open) => !open && onClose()}>
      <DialogContent className="max-h-[90svh] overflow-y-auto sm:max-w-lg">
        <DialogHeader>
          <DialogTitle>Correct details · {patient.clinic_patient_id}</DialogTitle>
          <DialogDescription>
            Changes apply to this patient's record everywhere. The patient ID stays the same.
          </DialogDescription>
        </DialogHeader>
        <PatientForm
          t={strings.en}
          phoneRequired={false}
          initial={initial}
          busy={update.isPending}
          submitLabel="Save details"
          onSubmit={save}
        />
      </DialogContent>
    </Dialog>
  )
}
