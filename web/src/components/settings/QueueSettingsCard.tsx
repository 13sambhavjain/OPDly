import { Plus, X } from 'lucide-react'
import { type FormEvent, useState } from 'react'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Checkbox } from '@/components/ui/checkbox'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import {
  type OpdWindow,
  type QueueSettings,
  useQueueSettings,
  useSaveQueueSettings,
} from '@/lib/settings'

const DAYS: [string, string][] = [
  ['mon', 'Monday'],
  ['tue', 'Tuesday'],
  ['wed', 'Wednesday'],
  ['thu', 'Thursday'],
  ['fri', 'Friday'],
  ['sat', 'Saturday'],
  ['sun', 'Sunday'],
]

/** "09:00:00" → "09:00", for a time box. */
const hhmm = (time: string) => time.slice(0, 5)

/** OPD hours, when token numbers restart, and the patient form (requirements §1). */
export function QueueSettingsCard({ canChange }: { canChange: boolean }) {
  const settings = useQueueSettings()
  if (!settings.data) return null
  // key: a fresh form when the saved settings change.
  return (
    <QueueForm key={JSON.stringify(settings.data)} current={settings.data} canChange={canChange} />
  )
}

function QueueForm({ current, canChange }: { current: QueueSettings; canChange: boolean }) {
  const save = useSaveQueueSettings()
  const [form, setForm] = useState<QueueSettings>(() => ({
    ...current,
    opd_hours: Object.fromEntries(
      DAYS.map(([day]) => [
        day,
        (current.opd_hours[day] ?? []).map((w) => ({ start: hhmm(w.start), end: hhmm(w.end) })),
      ]),
    ),
    reset_times: (current.reset_times ?? []).map(hhmm),
  }))
  const setDay = (day: string, windows: OpdWindow[]) =>
    setForm({ ...form, opd_hours: { ...form.opd_hours, [day]: windows } })

  const backwards = Object.values(form.opd_hours).some((ws) =>
    ws.some((w) => !w.start || !w.end || w.end <= w.start),
  )
  const emptyReset = (form.reset_times ?? []).some((t) => !t)

  function submit(event: FormEvent) {
    event.preventDefault()
    save.mutate(form)
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle>Queue and joining</CardTitle>
        <CardDescription>
          Patients can join by the QR code during OPD hours. Staff can add walk-ins at any time,
          unless that is turned off below.
        </CardDescription>
      </CardHeader>
      <CardContent>
        <form onSubmit={submit}>
          <fieldset disabled={!canChange} className="grid gap-6">
            <div className="grid gap-2">
              <p className="text-sm font-medium">OPD hours</p>
              {DAYS.map(([day, label]) => {
                const windows = form.opd_hours[day] ?? []
                return (
                  <div
                    key={day}
                    className="flex flex-wrap items-center gap-2 border-b pb-2 last:border-0"
                  >
                    <span className="w-24 text-sm">{label}</span>
                    {windows.length === 0 && (
                      <span className="text-sm text-muted-foreground">No OPD</span>
                    )}
                    {windows.map((window, index) => (
                      <span key={index} className="flex items-center gap-1 text-sm">
                        <Input
                          type="time"
                          aria-label={`${label} window ${index + 1} from`}
                          className="w-32"
                          value={window.start}
                          onChange={(e) =>
                            setDay(
                              day,
                              windows.map((w, n) =>
                                n === index ? { ...w, start: e.target.value } : w,
                              ),
                            )
                          }
                        />
                        to
                        <Input
                          type="time"
                          aria-label={`${label} window ${index + 1} to`}
                          className="w-32"
                          value={window.end}
                          onChange={(e) =>
                            setDay(
                              day,
                              windows.map((w, n) =>
                                n === index ? { ...w, end: e.target.value } : w,
                              ),
                            )
                          }
                        />
                        <Button
                          type="button"
                          size="icon-sm"
                          variant="ghost"
                          aria-label={`Remove ${label} window ${index + 1}`}
                          onClick={() =>
                            setDay(
                              day,
                              windows.filter((_, n) => n !== index),
                            )
                          }
                        >
                          <X />
                        </Button>
                      </span>
                    ))}
                    <Button
                      type="button"
                      size="sm"
                      variant="ghost"
                      disabled={windows.length >= 4}
                      onClick={() => setDay(day, [...windows, { start: '09:00', end: '13:00' }])}
                    >
                      <Plus /> Hours
                    </Button>
                  </div>
                )
              })}
              {backwards && (
                <p className="text-sm text-destructive">Each window must end after it starts.</p>
              )}
            </div>

            <div className="grid gap-2">
              <p className="text-sm font-medium">Token numbers restart</p>
              <p className="text-xs text-muted-foreground">
                At midnight, and also at these times, e.g. between the morning and evening OPD.
              </p>
              <div className="flex flex-wrap items-center gap-2">
                {(form.reset_times ?? []).map((time, index) => (
                  <span key={index} className="flex items-center gap-1">
                    <Input
                      type="time"
                      aria-label={`Restart time ${index + 1}`}
                      className="w-32"
                      value={time}
                      onChange={(e) =>
                        setForm({
                          ...form,
                          reset_times: (form.reset_times ?? []).map((t, n) =>
                            n === index ? e.target.value : t,
                          ),
                        })
                      }
                    />
                    <Button
                      type="button"
                      size="icon-sm"
                      variant="ghost"
                      aria-label={`Remove restart time ${index + 1}`}
                      onClick={() =>
                        setForm({
                          ...form,
                          reset_times: (form.reset_times ?? []).filter((_, n) => n !== index),
                        })
                      }
                    >
                      <X />
                    </Button>
                  </span>
                ))}
                <Button
                  type="button"
                  size="sm"
                  variant="ghost"
                  disabled={(form.reset_times ?? []).length >= 6}
                  onClick={() =>
                    setForm({ ...form, reset_times: [...(form.reset_times ?? []), '15:00'] })
                  }
                >
                  <Plus /> A restart time
                </Button>
              </div>
            </div>

            <div className="grid gap-2">
              <Label className="font-normal">
                <Checkbox
                  aria-label="Walk-ins only in OPD hours"
                  checked={form.walk_ins_only_in_opd_hours}
                  onCheckedChange={(checked) =>
                    setForm({ ...form, walk_ins_only_in_opd_hours: checked === true })
                  }
                />
                Staff add walk-ins only during OPD hours
              </Label>
              <Label className="font-normal">
                <Checkbox
                  aria-label="Patients' status page"
                  checked={form.patient_status_page}
                  onCheckedChange={(checked) =>
                    setForm({ ...form, patient_status_page: checked === true })
                  }
                />
                Patients who join by QR see a live status page on their phone
              </Label>
              <Label className="font-normal">
                <Checkbox
                  aria-label="Phone number required"
                  checked={form.phone_required}
                  onCheckedChange={(checked) =>
                    setForm({ ...form, phone_required: checked === true })
                  }
                />
                The QR form asks for a phone number
              </Label>
            </div>

            {canChange && (
              <div>
                <Button type="submit" disabled={backwards || emptyReset || save.isPending}>
                  Save
                </Button>
              </div>
            )}
          </fieldset>
        </form>
      </CardContent>
    </Card>
  )
}
