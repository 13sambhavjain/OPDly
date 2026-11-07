import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'
import { api, type Schemas, unwrap } from '@/api/client'

export type Bill = Schemas['BillOut']
export type BillingSettings = Schemas['BillingSettingsOut']

/**
 * Change a visit's bill (requirements §7): type a total (null goes back to the
 * calculated one), lock it, or mark the cash collected. The visit, and the
 * Tasks screen that shows bills, refetch afterwards.
 */
export function useBillActions(visitId: number) {
  const queryClient = useQueryClient()
  const path = { visit_id: visitId }
  const options = {
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['visit', visitId] })
      queryClient.invalidateQueries({ queryKey: ['handoffs'] })
    },
    onError: (error: Error) => toast.error(error.message),
  }
  return {
    total: useMutation({
      mutationFn: (amount: string | null) =>
        unwrap(
          api.PUT('/api/billing/visits/{visit_id}/total', { params: { path }, body: { amount } }),
        ),
      ...options,
    }),
    lock: useMutation({
      mutationFn: (locked: boolean) =>
        unwrap(
          api.PUT('/api/billing/visits/{visit_id}/lock', { params: { path }, body: { locked } }),
        ),
      ...options,
    }),
    collected: useMutation({
      mutationFn: (collected: boolean) =>
        unwrap(
          api.PUT('/api/billing/visits/{visit_id}/collected', {
            params: { path },
            body: { collected },
          }),
        ),
      ...options,
    }),
  }
}

export function useBillingSettings() {
  return useQuery({
    queryKey: ['billing-settings'],
    queryFn: () => unwrap(api.GET('/api/clinic/billing')),
  })
}

export function useSaveBillingSettings() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (body: Schemas['BillingSettingsIn']) =>
      unwrap(api.PUT('/api/clinic/billing', { body })),
    onSuccess: (data) => {
      queryClient.setQueryData(['billing-settings'], data)
      // Bills and prices show or hide by this setting.
      queryClient.invalidateQueries({ queryKey: ['visit'] })
      queryClient.invalidateQueries({ queryKey: ['handoffs'] })
      toast.success('Saved')
    },
    onError: (error) => toast.error(error.message),
  })
}
