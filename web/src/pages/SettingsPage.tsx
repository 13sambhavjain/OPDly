import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { type FormEvent, useState } from 'react'
import { toast } from 'sonner'
import { api, type Schemas, unwrap } from '@/api/client'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { NativeSelect } from '@/components/ui/native-select'
import { atLeast, useMe } from '@/lib/auth'
import { type BillingSettings, useBillingSettings, useSaveBillingSettings } from '@/lib/billing'
import { formatMoney } from '@/lib/format'

type Permission = Schemas['PermissionOut']
type RoleName = Permission['lowest_role']

const CHOICES: { value: RoleName; label: string }[] = [
  { value: 'nurse', label: 'Nurses and doctors' },
  { value: 'doctor', label: 'Doctors only' },
]

/**
 * Clinic settings. For now, who may do what (D-0008, D-0010) and billing
 * (requirements §7). Everyone can see them; only a doctor can change them.
 * The other settings move here in slice 10.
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
      <BillingCard canChange={canChange} />
    </div>
  )
}

/** Whether nurses see the cost, and the consultation fee added to every bill. */
function BillingCard({ canChange }: { canChange: boolean }) {
  const settings = useBillingSettings()
  if (!settings.data) return null
  // key: a fresh form when the saved settings change.
  return (
    <BillingForm
      key={`${settings.data.nurses_see_cost}-${settings.data.consultation_fee}`}
      current={settings.data}
      canChange={canChange}
    />
  )
}

function BillingForm({ current, canChange }: { current: BillingSettings; canChange: boolean }) {
  const save = useSaveBillingSettings()
  const [fee, setFee] = useState(
    current.consultation_fee === null ? '' : String(Number(current.consultation_fee)),
  )
  const savedFee = current.consultation_fee === null ? '' : String(Number(current.consultation_fee))

  function saveFee(event: FormEvent) {
    event.preventDefault()
    save.mutate({ nurses_see_cost: current.nurses_see_cost, consultation_fee: fee.trim() || null })
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle>Billing</CardTitle>
        <CardDescription>
          A visit's bill adds up the prices of its medicines, procedures and tests from the clinic's
          lists, and the consultation fee.
        </CardDescription>
      </CardHeader>
      <CardContent className="grid gap-1 divide-y">
        <div className="flex flex-wrap items-center gap-x-4 gap-y-1 pb-3">
          <div className="min-w-56 flex-1">
            <p className="text-sm font-medium">Nurses see the cost</p>
            <p className="text-xs text-muted-foreground">
              They can then change a total the doctor hasn't locked, and mark the cash collected.
            </p>
          </div>
          <NativeSelect
            aria-label="Nurses see the cost"
            className="w-48"
            disabled={!canChange || save.isPending}
            value={current.nurses_see_cost ? 'yes' : 'no'}
            onChange={(e) =>
              save.mutate({
                nurses_see_cost: e.target.value === 'yes',
                consultation_fee: current.consultation_fee,
              })
            }
          >
            <option value="yes">Yes</option>
            <option value="no">No, only doctors</option>
          </NativeSelect>
        </div>
        <form className="flex flex-wrap items-center gap-x-4 gap-y-2 pt-3" onSubmit={saveFee}>
          <div className="min-w-56 flex-1">
            <Label htmlFor="consultation-fee">Consultation fee</Label>
            <p className="text-xs text-muted-foreground">
              {current.fee_hidden
                ? 'Hidden, because nurses here don\'t see costs.'
                : current.consultation_fee === null
                  ? 'None. Leave it empty to charge no fee.'
                  : `Added to every bill: ${formatMoney(current.consultation_fee)}.`}
            </p>
          </div>
          {canChange && (
            <div className="flex items-center gap-2">
              <span className="text-sm text-muted-foreground">₹</span>
              <Input
                id="consultation-fee"
                type="number"
                inputMode="decimal"
                min={0}
                step="0.01"
                className="w-28"
                value={fee}
                onChange={(e) => setFee(e.target.value)}
              />
              <Button
                type="submit"
                variant="outline"
                disabled={save.isPending || fee.trim() === savedFee}
              >
                Save
              </Button>
            </div>
          )}
        </form>
      </CardContent>
    </Card>
  )
}
