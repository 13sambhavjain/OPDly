import { useState } from 'react'
import { toast } from 'sonner'
import type { Schemas } from '@/api/client'
import { PatientSummary } from '@/components/PatientSummary'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Separator } from '@/components/ui/separator'
import { formatDate } from '@/lib/format'
import { useLinkPatient, useNewPatient, usePatientSearch, useTokenDetail } from '@/lib/queue'

/**
 * Staff check whether someone who joined is already in the records (D-0002).
 * OPDly only suggests; a person decides, and records are never merged.
 */
export function MatchDialog({ tokenId, onClose }: { tokenId: number | null; onClose: () => void }) {
  const detail = useTokenDetail(tokenId)
  const link = useLinkPatient()
  const newPatient = useNewPatient()
  const [search, setSearch] = useState('')
  const results = usePatientSearch(search)

  const token = detail.data?.token
  const intake = detail.data?.intake as Partial<Schemas['IntakeIn']> & { language?: string }

  function linkTo(patient: Schemas['PatientOut']) {
    link.mutate(
      { tokenId: tokenId!, patientId: patient.id },
      {
        onSuccess: () => {
          toast.success(`#${token?.number} linked to ${patient.clinic_patient_id}`)
          close()
        },
      },
    )
  }

  function createNew() {
    newPatient.mutate(tokenId!, {
      onSuccess: (t) => {
        toast.success(`New record ${t.patient?.clinic_patient_id} for ${t.name}`)
        close()
      },
    })
  }

  function close() {
    setSearch('')
    onClose()
  }

  const busy = link.isPending || newPatient.isPending
  return (
    <Dialog open={tokenId !== null} onOpenChange={(open) => !open && close()}>
      <DialogContent className="max-h-[90svh] overflow-y-auto sm:max-w-2xl">
        <DialogHeader>
          <DialogTitle>Check record{token ? ` for #${token.number}` : ''}</DialogTitle>
          <DialogDescription>
            Is this person already in the records? Only staff see this.
          </DialogDescription>
        </DialogHeader>

        {intake && (
          <div className="rounded-lg border bg-muted/40 p-3 text-sm">
            <p className="mb-1 text-xs font-medium text-muted-foreground uppercase">As entered</p>
            <p className="text-base font-medium">{intake.name}</p>
            <p className="text-muted-foreground">
              {[
                intake.date_of_birth &&
                  `${intake.dob_approximate ? 'About ' : 'Born '}${formatDate(intake.date_of_birth)}`,
                token?.age,
                intake.gender,
                intake.place,
                intake.phone,
              ]
                .filter(Boolean)
                .join(' · ')}
            </p>
            <p className="mt-1 text-muted-foreground">
              Visited before:{' '}
              {intake.visited_before == null ? 'not said' : intake.visited_before ? 'yes' : 'no'}
              {intake.patient_id && ` · Patient ID entered: ${intake.patient_id}`}
            </p>
          </div>
        )}

        <div className="grid gap-2">
          <p className="text-sm font-medium">Possible earlier records</p>
          {detail.isPending && <p className="text-sm text-muted-foreground">Looking…</p>}
          {detail.data?.candidates.length === 0 && (
            <p className="text-sm text-muted-foreground">No earlier records look similar.</p>
          )}
          {detail.data?.candidates.map((candidate) => (
            <div
              key={candidate.patient.id}
              className="flex items-center gap-3 rounded-lg border p-3"
            >
              <div className="min-w-0 flex-1">
                <PatientSummary patient={candidate.patient} />
                <div className="mt-1.5 flex flex-wrap gap-1">
                  {candidate.reasons.map((reason) => (
                    <Badge key={reason} variant="secondary">
                      {reason}
                    </Badge>
                  ))}
                </div>
              </div>
              <Button size="sm" disabled={busy} onClick={() => linkTo(candidate.patient)}>
                Same person
              </Button>
            </div>
          ))}
        </div>

        <Separator />

        <div className="grid gap-2">
          <p className="text-sm font-medium">Search all records</p>
          <Input
            placeholder="Name, phone or patient ID"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
          />
          {results.data?.map((patient) => (
            <div key={patient.id} className="flex items-center gap-3 rounded-lg border p-3">
              <div className="flex-1">
                <PatientSummary patient={patient} />
              </div>
              <Button size="sm" variant="outline" disabled={busy} onClick={() => linkTo(patient)}>
                Same person
              </Button>
            </div>
          ))}
          {results.data?.length === 0 && (
            <p className="text-sm text-muted-foreground">No records found.</p>
          )}
        </div>

        <DialogFooter>
          <Button variant="outline" onClick={close}>
            Later
          </Button>
          <Button variant="secondary" disabled={busy || !token} onClick={createNew}>
            Not in records: create new patient
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
