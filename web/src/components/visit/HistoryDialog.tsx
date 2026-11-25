import { useState } from 'react'
import { ActivityList } from '@/components/ActivityList'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { usePatientActivity, useVisitActivity } from '@/lib/activity'

type Shown = 'visit' | 'patient'

/**
 * Who did what in this visit, or to the patient's record in any visit (D-0018).
 * Saves made as people type aren't listed one by one: finishing the visit says
 * who wrote in which section.
 */
export function HistoryDialog({
  visitId,
  patientId,
  onClose,
}: {
  visitId: number
  patientId: number
  onClose: () => void
}) {
  const [shown, setShown] = useState<Shown>('visit')
  return (
    <Dialog open onOpenChange={(open) => !open && onClose()}>
      <DialogContent className="max-h-[90svh] overflow-y-auto sm:max-w-2xl">
        <DialogHeader>
          <DialogTitle>History</DialogTitle>
          <DialogDescription>
            Who did what, and when. What was written is in the visit itself; a deleted entry is
            listed without what it said.
          </DialogDescription>
        </DialogHeader>
        {/* A hidden tab's panel isn't drawn, so its history is only fetched when it is shown. */}
        <Tabs value={shown} onValueChange={(value) => setShown(value as Shown)}>
          <TabsList>
            <TabsTrigger value="visit">This visit</TabsTrigger>
            <TabsTrigger value="patient">Whole record</TabsTrigger>
          </TabsList>
          <TabsContent value="visit" className="pt-2">
            <VisitHistory visitId={visitId} />
          </TabsContent>
          <TabsContent value="patient" className="pt-2">
            <PatientHistory patientId={patientId} />
          </TabsContent>
        </Tabs>
      </DialogContent>
    </Dialog>
  )
}

function VisitHistory({ visitId }: { visitId: number }) {
  const activity = useVisitActivity(visitId)
  if (activity.error) return <p className="text-sm text-destructive">{activity.error.message}</p>
  if (!activity.data) return <p className="text-sm text-muted-foreground">Loading…</p>
  return <ActivityList activity={activity.data} empty="Nothing is recorded for this visit yet." />
}

function PatientHistory({ patientId }: { patientId: number }) {
  const activity = usePatientActivity(patientId)
  if (activity.error) return <p className="text-sm text-destructive">{activity.error.message}</p>
  if (!activity.data) return <p className="text-sm text-muted-foreground">Loading…</p>
  return (
    <ActivityList
      activity={activity.data}
      empty="Nothing is recorded for this patient yet. The log starts with this version of OPDly."
    />
  )
}
