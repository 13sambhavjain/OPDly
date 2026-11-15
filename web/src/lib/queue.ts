import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'
import { api, unwrap, type Schemas } from '@/api/client'
import { usePollInterval } from '@/lib/live'

export type Token = Schemas['TokenOut']
export type TokenAction = 'call' | 'skip' | 'miss' | 'requeue' | 'cancel'
export type JoiningMode = Schemas['JoiningIn']['mode']

// How often to check when no live updates are arriving (D-0016).
const POLL_MS = 5000

export function useQueueToday() {
  return useQuery({
    queryKey: ['queue', 'today'],
    queryFn: () => unwrap(api.GET('/api/queue/today')),
    refetchInterval: usePollInterval(POLL_MS),
  })
}

export function useQueueDisplay() {
  return useQuery({
    queryKey: ['queue', 'display'],
    queryFn: () => unwrap(api.GET('/api/queue/display')),
    refetchInterval: usePollInterval(POLL_MS),
  })
}

export function useTokenDetail(tokenId: number | null) {
  return useQuery({
    queryKey: ['queue', 'token', tokenId],
    queryFn: () =>
      unwrap(api.GET('/api/queue/tokens/{token_id}', { params: { path: { token_id: tokenId! } } })),
    enabled: tokenId !== null,
  })
}

/** After any change to the queue, refetch everything queue-related. */
function useQueueMutation<TArgs, TResult>(fn: (args: TArgs) => Promise<TResult>) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: fn,
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['queue'] }),
    onError: (error) => toast.error(error.message),
  })
}

export function useTokenAction() {
  return useQueueMutation(({ tokenId, action }: { tokenId: number; action: TokenAction }) =>
    unwrap(
      api.POST('/api/queue/tokens/{token_id}/{action}', {
        params: { path: { token_id: tokenId, action } },
      }),
    ),
  )
}

export function useLinkPatient() {
  return useQueueMutation(({ tokenId, patientId }: { tokenId: number; patientId: number }) =>
    unwrap(
      api.POST('/api/queue/tokens/{token_id}/link', {
        params: { path: { token_id: tokenId } },
        body: { patient_id: patientId },
      }),
    ),
  )
}

export function useNewPatient() {
  return useQueueMutation((tokenId: number) =>
    unwrap(
      api.POST('/api/queue/tokens/{token_id}/new-patient', {
        params: { path: { token_id: tokenId } },
      }),
    ),
  )
}

export function useAddWalkIn() {
  return useQueueMutation((body: Schemas['WalkInIn']) =>
    unwrap(api.POST('/api/queue/tokens', { body })),
  )
}

export function useSetJoining() {
  return useQueueMutation((mode: JoiningMode) =>
    unwrap(api.PUT('/api/queue/joining', { body: { mode } })),
  )
}

export function useStartVisit() {
  return useQueueMutation((tokenId: number) =>
    unwrap(api.POST('/api/visits', { body: { token_id: tokenId } })),
  )
}

export function usePatientSearch(q: string) {
  const text = q.trim()
  return useQuery({
    queryKey: ['patients', text],
    queryFn: () => unwrap(api.GET('/api/patients', { params: { query: { q: text } } })),
    enabled: text.length >= 2,
  })
}

/** Correct a patient's own details. Everything showing the patient refetches. */
export function useUpdatePatient() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: ({ id, body }: { id: number; body: Schemas['PatientDetailsIn'] }) =>
      unwrap(api.PUT('/api/patients/{patient_id}', { params: { path: { patient_id: id } }, body })),
    onSuccess: () =>
      Promise.all(
        ['queue', 'visit', 'patients'].map((key) =>
          queryClient.invalidateQueries({ queryKey: [key] }),
        ),
      ),
    onError: (error) => toast.error(error.message),
  })
}
