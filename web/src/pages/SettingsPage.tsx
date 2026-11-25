import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { type FormEvent, useState } from 'react'
import { toast } from 'sonner'
import { api, type Schemas, unwrap } from '@/api/client'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Checkbox } from '@/components/ui/checkbox'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { NativeSelect } from '@/components/ui/native-select'
import { Textarea } from '@/components/ui/textarea'
import { useAssistSettings, useSaveAssistSettings } from '@/lib/assist'
import { atLeast, useMe } from '@/lib/auth'
import { type BillingSettings, useBillingSettings, useSaveBillingSettings } from '@/lib/billing'
import { formatMoney } from '@/lib/format'
import {
  type PrintDetails,
  type PrintSettings,
  usePrintDetails,
  usePrintSettings,
  useSavePrintDetails,
  useSavePrintSettings,
} from '@/lib/printing'

type Permission = Schemas['PermissionOut']
type RoleName = Permission['lowest_role']

const CHOICES: { value: RoleName; label: string }[] = [
  { value: 'nurse', label: 'Nurses and doctors' },
  { value: 'doctor', label: 'Doctors only' },
]

/**
 * Clinic settings. For now, who may do what (D-0008, D-0010), billing
 * (requirements §7) and printing (§8). Everyone can see them; only a doctor
 * can change them. A doctor also fills in their own details for prescriptions.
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
      <PrintingCard canChange={canChange} />
      <AssistCard canChange={canChange} />
      {canChange && <PrintDetailsCard />}
    </div>
  )
}

/**
 * Automatic help, each kind on or off (principle 2, D-0017). What it produces is
 * only ever a suggestion.
 */
function AssistCard({ canChange }: { canChange: boolean }) {
  const settings = useAssistSettings()
  const save = useSaveAssistSettings()
  if (!settings.data) return null
  return (
    <Card>
      <CardHeader>
        <CardTitle>Automatic help</CardTitle>
        <CardDescription>
          What OPDly reads for you. It only ever suggests: a doctor confirms what was read from a
          scan, and nothing is added to a visit until someone chooses it.
        </CardDescription>
      </CardHeader>
      <CardContent className="grid gap-1 divide-y">
        {settings.data.map((item) => (
          <div
            key={item.switch}
            className="flex flex-wrap items-center gap-x-4 gap-y-1 py-3 first:pt-0 last:pb-0"
          >
            <p className="min-w-56 flex-1 text-sm font-medium">{item.label}</p>
            <NativeSelect
              aria-label={item.label}
              className="w-48"
              disabled={!canChange || save.isPending}
              value={item.on ? 'on' : 'off'}
              onChange={(e) => save.mutate({ [item.switch]: e.target.value === 'on' })}
            >
              <option value="on">On</option>
              <option value="off">Off</option>
            </NativeSelect>
          </div>
        ))}
      </CardContent>
    </Card>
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

/** The letterhead and footer on prints, and what the patient's copy shows (requirements §8). */
function PrintingCard({ canChange }: { canChange: boolean }) {
  const settings = usePrintSettings()
  if (!settings.data) return null
  // key: a fresh form when the saved settings change.
  return (
    <PrintingForm
      key={JSON.stringify(settings.data)}
      current={settings.data}
      canChange={canChange}
    />
  )
}

function PrintingForm({ current, canChange }: { current: PrintSettings; canChange: boolean }) {
  const save = useSavePrintSettings()
  const [lines, setLines] = useState(current.header_lines.join('\n'))
  const [footer, setFooter] = useState(current.footer)
  const changed = lines !== current.header_lines.join('\n') || footer !== current.footer
  const tooMany = lines.split('\n').filter((line) => line.trim()).length > 4
  const body = (change: Partial<Schemas['PrintSettingsIn']>) => ({
    header_lines: current.header_lines,
    footer: current.footer,
    ...change,
  })

  function saveText(event: FormEvent) {
    event.preventDefault()
    save.mutate(body({ header_lines: lines.split('\n'), footer }))
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle>Printing</CardTitle>
        <CardDescription>
          Prescriptions and receipts print on A4, with the clinic's name at the top.
        </CardDescription>
      </CardHeader>
      <CardContent className="grid gap-6">
        <form className="grid gap-3" onSubmit={saveText}>
          <div className="grid gap-1.5">
            <Label htmlFor="print-lines">Under the clinic's name</Label>
            <Textarea
              id="print-lines"
              rows={3}
              placeholder={'Address\nPhone and OPD hours'}
              disabled={!canChange}
              value={lines}
              onChange={(e) => setLines(e.target.value)}
            />
            <p className={tooMany ? 'text-xs text-destructive' : 'text-xs text-muted-foreground'}>
              Up to 4 lines, such as the address, phone and OPD hours.
            </p>
          </div>
          <div className="grid gap-1.5">
            <Label htmlFor="print-footer">At the end</Label>
            <Input
              id="print-footer"
              maxLength={300}
              placeholder="e.g. Bring this slip to your next visit."
              disabled={!canChange}
              value={footer}
              onChange={(e) => setFooter(e.target.value)}
            />
          </div>
          {canChange && (
            <div>
              <Button
                type="submit"
                variant="outline"
                disabled={!changed || tooMany || save.isPending}
              >
                Save
              </Button>
            </div>
          )}
        </form>

        <div className="grid gap-2">
          <div>
            <p className="text-sm font-medium">On the patient's copy</p>
            <p className="text-xs text-muted-foreground">
              What is left out stays in the record, and on the full record printed for the clinic.
            </p>
          </div>
          <div className="grid gap-2 sm:grid-cols-2">
            {current.patient_copy.map((part) => (
              <Label key={part.part} className="font-normal">
                <Checkbox
                  aria-label={part.label}
                  checked={part.shown}
                  disabled={!canChange || save.isPending}
                  onCheckedChange={(checked) =>
                    save.mutate(body({ patient_copy: { [part.part]: checked === true } }))
                  }
                />
                {part.label}
                {part.shown !== part.default && (
                  <span className="text-xs text-muted-foreground">(changed)</span>
                )}
              </Label>
            ))}
          </div>
        </div>
      </CardContent>
    </Card>
  )
}

/** The logged-in doctor's name, qualifications and registration number on prints. */
function PrintDetailsCard() {
  const details = usePrintDetails(true)
  if (!details.data) return null
  return <PrintDetailsForm key={JSON.stringify(details.data)} current={details.data} />
}

function PrintDetailsForm({ current }: { current: PrintDetails }) {
  const save = useSavePrintDetails()
  const [form, setForm] = useState({
    print_name: current.print_name,
    qualifications: current.qualifications,
    registration_number: current.registration_number,
    print_registration: current.print_registration,
  })
  const changed = (Object.keys(form) as (keyof typeof form)[]).some((k) => form[k] !== current[k])
  const text = (key: 'print_name' | 'qualifications' | 'registration_number') => ({
    value: form[key],
    onChange: (e: { target: { value: string } }) => setForm({ ...form, [key]: e.target.value }),
  })

  function submit(event: FormEvent) {
    event.preventDefault()
    save.mutate(form)
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle>Your details on prescriptions</CardTitle>
        <CardDescription>
          Printed at the top of the prescriptions and receipts of the visits you finish.
        </CardDescription>
      </CardHeader>
      <CardContent>
        <form className="grid gap-3 sm:grid-cols-2" onSubmit={submit}>
          <div className="grid gap-1.5">
            <Label htmlFor="print-name">Name as printed</Label>
            <Input
              id="print-name"
              maxLength={100}
              placeholder={current.name_on_prints}
              {...text('print_name')}
            />
          </div>
          <div className="grid gap-1.5">
            <Label htmlFor="print-qualifications">Qualifications</Label>
            <Input
              id="print-qualifications"
              maxLength={150}
              placeholder="e.g. MBBS, MD (Medicine)"
              {...text('qualifications')}
            />
          </div>
          <div className="grid gap-1.5">
            <Label htmlFor="print-registration">Registration number</Label>
            <Input
              id="print-registration"
              maxLength={60}
              placeholder="Council and number, e.g. RMC 12345"
              {...text('registration_number')}
            />
          </div>
          <div className="grid content-end gap-1.5">
            <Label className="font-normal">
              <Checkbox
                aria-label="Print my registration number"
                checked={form.print_registration}
                onCheckedChange={(checked) =>
                  setForm({ ...form, print_registration: checked === true })
                }
              />
              Print my registration number
            </Label>
          </div>
          <p className="text-xs text-muted-foreground sm:col-span-2">
            {!form.registration_number.trim()
              ? 'No registration number yet. '
              : !form.print_registration
                ? 'Your registration number is not printed. '
                : ''}
            The law requires it on prescriptions and receipts (IMC Regulations 2002, 1.4.1).
          </p>
          <div className="sm:col-span-2">
            <Button type="submit" variant="outline" disabled={!changed || save.isPending}>
              Save
            </Button>
          </div>
        </form>
      </CardContent>
    </Card>
  )
}
