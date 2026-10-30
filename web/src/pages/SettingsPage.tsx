import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'
import { api, type Schemas, unwrap } from '@/api/client'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { NativeSelect } from '@/components/ui/native-select'
import { atLeast, useMe } from '@/lib/auth'

type Permission = Schemas['PermissionOut']
type RoleName = Permission['lowest_role']

const CHOICES: { value: RoleName; label: string }[] = [
  { value: 'nurse', label: 'Nurses and doctors' },
  { value: 'doctor', label: 'Doctors only' },
]

/**
 * Clinic settings. For now, who may do what (D-0008, D-0010). Everyone can see
 * them; only a doctor can change them. The other settings move here in slice 10.
 */
export function SettingsPage() {
  const { data: me } = useMe()
  const queryClient = useQueryClient()
  const permissions = useQuery({
    queryKey: ['permissions'],
    queryFn: () => unwrap(api.GET('/api/clinic/permissions')),
  })
  const save = useMutation({
    mutationFn: (change: Partial<Record<Permission['action'], RoleName>>) =>
      unwrap(api.PUT('/api/clinic/permissions', { body: { permissions: change } })),
    onSuccess: (data) => {
      queryClient.setQueryData(['permissions'], data)
      // Screens that show or hide actions by permission refetch.
      queryClient.invalidateQueries({ queryKey: ['queue'] })
      queryClient.invalidateQueries({ queryKey: ['visit'] })
      toast.success('Saved')
    },
    onError: (error) => toast.error(error.message),
  })

  if (!permissions.data || !me) return <p className="text-muted-foreground">Loading…</p>
  const canChange = atLeast(me.role, 'doctor')

  return (
    <div className="grid max-w-3xl gap-6">
      <h1 className="text-2xl font-semibold">Settings</h1>
      <Card>
        <CardHeader>
          <CardTitle>Who may do what</CardTitle>
          <CardDescription>
            {canChange
              ? 'Changes apply straight away, for everyone in the clinic.'
              : 'Only a doctor can change these.'}
          </CardDescription>
        </CardHeader>
        <CardContent className="grid gap-1 divide-y">
          {permissions.data.map((permission) => (
            <div
              key={permission.action}
              className="flex flex-wrap items-center gap-x-4 gap-y-1 py-3 first:pt-0 last:pb-0"
            >
              <div className="min-w-56 flex-1">
                <p className="text-sm font-medium">{permission.label}</p>
                {permission.lowest_role !== permission.default && (
                  <p className="text-xs text-muted-foreground">
                    Changed from the default (
                    {CHOICES.find((c) => c.value === permission.default)?.label.toLowerCase()})
                  </p>
                )}
              </div>
              <NativeSelect
                aria-label={permission.label}
                className="w-48"
                disabled={!canChange || save.isPending}
                value={permission.lowest_role}
                onChange={(e) =>
                  save.mutate({ [permission.action]: e.target.value as RoleName })
                }
              >
                {CHOICES.map((choice) => (
                  <option key={choice.value} value={choice.value}>
                    {choice.label}
                  </option>
                ))}
              </NativeSelect>
            </div>
          ))}
        </CardContent>
      </Card>
    </div>
  )
}
