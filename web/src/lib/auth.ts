import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api, unwrap, type Schemas } from '@/api/client'

export type Me = Schemas['MeOut']
export type Role = Me['role']

const rank: Record<Role, number> = { patient: 1, nurse: 2, doctor: 3 }

/** patient < nurse < doctor: a higher role can do everything a lower one can. */
export function atLeast(role: Role, needed: Role): boolean {
  return rank[role] >= rank[needed]
}

/** The logged-in staff member, or null. */
export function useMe() {
  return useQuery({
    queryKey: ['me'],
    queryFn: () => unwrap(api.GET('/api/auth/me')),
    staleTime: Infinity,
  })
}

export function useLogin() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (body: Schemas['LoginIn']) => unwrap(api.POST('/api/auth/login', { body })),
    onSuccess: (me) => queryClient.setQueryData(['me'], me),
  })
}

export function useLogout() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: () => unwrap(api.POST('/api/auth/logout')),
    onSuccess: () => {
      queryClient.clear()
      queryClient.setQueryData(['me'], null)
    },
  })
}

export function useLogoutOtherDevices() {
  return useMutation({
    mutationFn: () => unwrap(api.POST('/api/auth/logout-other-devices')),
  })
}
