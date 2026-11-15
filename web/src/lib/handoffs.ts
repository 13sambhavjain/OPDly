import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'
import { api, type Schemas, unwrap } from '@/api/client'
import type { Me } from '@/lib/auth'
import { usePollInterval } from '@/lib/live'

export type Handoff = Schemas['HandoffOut']
export type HandoffItem = Schemas['HandoffListItem']
export type Task = Schemas['TaskOut']
export type Section = Schemas['HandoffIn']['section']
export type StaffMember = Schemas['StaffOut']

/** What can be passed on, named as the visit screen names it. */
export const SECTIONS: { value: NonNullable<Section>; label: string }[] = [
  { value: 'patient', label: 'The whole patient' },
  { value: 'details', label: 'Visit details' },
  { value: 'symptoms', label: 'Symptoms' },
  { value: 'notes', label: 'Analysis and notes' },
  { value: 'medicines', label: 'Medicines' },
  { value: 'precautions', label: 'Precautions' },
  { value: 'procedures', label: 'Procedures' },
  { value: 'tests', label: 'Tests' },
]

// How often to check when no live updates are arriving (D-0016).
const POLL_MS = 10_000

/** Hand-offs to the logged-in user or to the nurses: open ones, and those done today. */
export function useHandoffs() {
  return useQuery({
    queryKey: ['handoffs'],
    queryFn: () => unwrap(api.GET('/api/handoffs')),
    refetchInterval: usePollInterval(POLL_MS),
  })
}

/**
 * Open hand-offs waiting for this user: addressed to them by name, or to every
 * nurse when they are a nurse. Doctors see the nurses' list too, but it isn't counted.
 */
export function waitingFor(items: HandoffItem[], me: Me): HandoffItem[] {
  return items.filter(
    (item) => !item.done && (item.for_me || (item.to_user_id === null && me.role === 'nurse')),
  )
}

export function useStaff() {
  return useQuery({
    queryKey: ['staff'],
    queryFn: () => unwrap(api.GET('/api/clinic/staff')),
    staleTime: 60_000,
  })
}

/** After a change, the visit and the Tasks screen refetch. */
function useHandoffMutation<TArgs, TResult>(
  visitId: number | null,
  fn: (args: TArgs) => Promise<TResult>,
) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: fn,
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['handoffs'] })
      if (visitId !== null) queryClient.invalidateQueries({ queryKey: ['visit', visitId] })
    },
    onError: (error) => toast.error(error.message),
  })
}

export function usePassOn(visitId: number) {
  return useHandoffMutation(visitId, (body: Omit<Schemas['HandoffIn'], 'visit_id'>) =>
    unwrap(api.POST('/api/handoffs', { body: { ...body, visit_id: visitId } })),
  )
}

export function useHandoffDone(visitId: number) {
  return useHandoffMutation(visitId, ({ id, done }: { id: number; done: boolean }) =>
    unwrap(
      api.PUT('/api/handoffs/{handoff_id}/done', {
        params: { path: { handoff_id: id } },
        body: { done },
      }),
    ),
  )
}

/** Mark a medicine given, a procedure done or a precaution explained. */
export function useTaskDone(visitId: number) {
  return useHandoffMutation(visitId, ({ uid, done }: { uid: string; done: boolean }) =>
    unwrap(
      api.PUT('/api/visits/{visit_id}/tasks/{uid}', {
        params: { path: { visit_id: visitId, uid } },
        body: { done },
      }),
    ),
  )
}
