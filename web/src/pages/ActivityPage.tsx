import { ChevronLeft, ChevronRight } from 'lucide-react'
import { useState } from 'react'
import { ActivityList } from '@/components/ActivityList'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { NativeSelect } from '@/components/ui/native-select'
import { useClinicActivity } from '@/lib/activity'
import { atLeast, useMe } from '@/lib/auth'
import { formatDate, todayIso } from '@/lib/format'
import { useStaff } from '@/lib/handoffs'

/** yyyy-mm-dd, moved by some days. */
function shiftDay(day: string, days: number): string {
  const date = new Date(`${day}T12:00:00`)
  date.setDate(date.getDate() + days)
  return date.toLocaleDateString('en-CA')
}

/**
 * The clinic's activity log, one day at a time, maybe one person's only (D-0018).
 * For the doctor: who logged in, who changed what, settings and permissions.
 */
export function ActivityPage() {
  const { data: me } = useMe()
  const [day, setDay] = useState(todayIso())
  const [userId, setUserId] = useState<number | null>(null)
  const staff = useStaff()
  const isDoctor = me ? atLeast(me.role, 'doctor') : false
  const activity = useClinicActivity(day, userId, isDoctor)

  if (!me) return null
  if (!isDoctor) {
    return <p className="text-muted-foreground">Only a doctor can see the clinic's activity log.</p>
  }
  const today = todayIso()

  return (
    <div className="grid max-w-3xl gap-6">
      <div>
        <h1 className="text-2xl font-semibold">Activity</h1>
        <p className="text-sm text-muted-foreground">
          Who did what in the clinic: visits finished and reopened, tasks, bills, the patient's
          record, logins and settings. Entries can't be changed or deleted, and are kept for at
          least a year.
        </p>
      </div>

      <div className="flex flex-wrap items-end gap-3">
        <div className="grid gap-1.5">
          <Label htmlFor="activity-day">Day</Label>
          <div className="flex items-center gap-1">
            <Button
              variant="outline"
              size="icon"
              aria-label="The day before"
              onClick={() => setDay(shiftDay(day, -1))}
            >
              <ChevronLeft />
            </Button>
            <Input
              id="activity-day"
              type="date"
              className="w-40"
              max={today}
              value={day}
              onChange={(e) => e.target.value && setDay(e.target.value)}
            />
            <Button
              variant="outline"
              size="icon"
              aria-label="The day after"
              disabled={day >= today}
              onClick={() => setDay(shiftDay(day, 1))}
            >
              <ChevronRight />
            </Button>
          </div>
        </div>
        <div className="grid gap-1.5">
          <Label htmlFor="activity-person">Who</Label>
          <NativeSelect
            id="activity-person"
            value={userId === null ? '' : String(userId)}
            onChange={(e) => setUserId(e.target.value === '' ? null : Number(e.target.value))}
          >
            <option value="">Everyone</option>
            {(staff.data ?? []).map((person) => (
              <option key={person.id} value={person.id}>
                {person.name} ({person.role})
              </option>
            ))}
          </NativeSelect>
        </div>
      </div>

      <Card>
        <CardContent>
          {activity.error ? (
            <p className="text-sm text-destructive">{activity.error.message}</p>
          ) : !activity.data ? (
            <p className="text-sm text-muted-foreground">Loading…</p>
          ) : (
            <ActivityList
              activity={activity.data}
              withDate={false}
              withPatient
              empty={`Nothing was recorded on ${formatDate(`${day}T12:00:00`)}.`}
            />
          )}
        </CardContent>
      </Card>
    </div>
  )
}
