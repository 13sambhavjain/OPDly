import { useQuery } from '@tanstack/react-query'
import { api, type Schemas, unwrap } from '@/api/client'
import { usePollInterval } from '@/lib/live'

export type ActivityEntry = Schemas['ActivityEntryOut']
export type Activity = Schemas['ActivityOut']

// Logins and some changes announce nothing on the live stream, so the log also
// checks now and then (D-0016).
const POLL_MS = 60_000

/** What was done in one visit, newest first (D-0018). Anyone on staff. */
export function useVisitActivity(visitId: number) {
  return useQuery({
    queryKey: ['activity', 'visit', visitId],
    queryFn: () =>
      unwrap(api.GET('/api/activity/visits/{visit_id}', { params: { path: { visit_id: visitId } } })),
  })
}

/** Everything done to one patient's record, in every visit, newest first. */
export function usePatientActivity(patientId: number) {
  return useQuery({
    queryKey: ['activity', 'patient', patientId],
    queryFn: () =>
      unwrap(
        api.GET('/api/activity/patients/{patient_id}', {
          params: { path: { patient_id: patientId } },
        }),
      ),
  })
}

/** The clinic's log for one day, maybe one person's only. Doctors only, so `enabled` for them. */
export function useClinicActivity(day: string, userId: number | null, enabled: boolean) {
  return useQuery({
    queryKey: ['activity', 'clinic', day, userId],
    enabled,
    queryFn: () =>
      unwrap(
        api.GET('/api/activity', {
          params: { query: { day, ...(userId !== null && { user_id: userId }) } },
        }),
      ),
    refetchInterval: usePollInterval(POLL_MS),
  })
}
