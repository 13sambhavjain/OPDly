import { useState } from 'react'
import { toast } from 'sonner'
import { PatientForm } from '@/components/PatientForm'
import { PatientSummary } from '@/components/PatientSummary'
import { Button } from '@/components/ui/button'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { strings } from '@/lib/i18n'
import { type Token, useAddWalkIn, usePatientSearch } from '@/lib/queue'

/** A nurse adds someone at the desk: either a known patient, or new details. */
export function WalkInDialog({
  open,
  onClose,
  onCreated,
}: {
  open: boolean
  onClose: () => void
  onCreated: (token: Token) => void
}) {
  const [search, setSearch] = useState('')
  const results = usePatientSearch(search)
  const add = useAddWalkIn()

  function done(token: Token) {
    toast.success(`Added ${token.name} as #${token.number}`)
    setSearch('')
    onClose()
    onCreated(token)
  }

  return (
    <Dialog open={open} onOpenChange={(next) => !next && onClose()}>
      <DialogContent className="max-h-[90svh] overflow-y-auto sm:max-w-lg">
        <DialogHeader>
          <DialogTitle>Add walk-in</DialogTitle>
          <DialogDescription>They join the same queue as QR patients.</DialogDescription>
        </DialogHeader>
        <Tabs defaultValue="find">
          <TabsList className="w-full">
            <TabsTrigger value="find">Find patient</TabsTrigger>
            <TabsTrigger value="new">New details</TabsTrigger>
          </TabsList>

          <TabsContent value="find" className="grid gap-2 pt-3">
            <Input
              autoFocus
              placeholder="Name, phone or patient ID"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
            />
            {results.data?.map((patient) => (
              <div key={patient.id} className="flex items-center gap-3 rounded-lg border p-3">
                <div className="min-w-0 flex-1">
                  <PatientSummary patient={patient} />
                </div>
                <Button
                  size="sm"
                  disabled={add.isPending}
                  onClick={() => add.mutate({ patient_id: patient.id }, { onSuccess: done })}
                >
                  Add to queue
                </Button>
              </div>
            ))}
            {results.data?.length === 0 && (
              <p className="text-sm text-muted-foreground">
                No records found. Use "New details" instead.
              </p>
            )}
          </TabsContent>

          <TabsContent value="new" className="pt-3">
            <PatientForm
              t={strings.en}
              phoneRequired={false}
              busy={add.isPending}
              submitLabel="Add to queue"
              onSubmit={(intake) => add.mutate({ intake }, { onSuccess: done })}
            />
          </TabsContent>
        </Tabs>
      </DialogContent>
    </Dialog>
  )
}
