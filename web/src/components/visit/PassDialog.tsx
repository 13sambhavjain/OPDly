import { useState } from 'react'
import { toast } from 'sonner'
import { Button } from '@/components/ui/button'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { Label } from '@/components/ui/label'
import { NativeSelect } from '@/components/ui/native-select'
import { Textarea } from '@/components/ui/textarea'
import { useMe } from '@/lib/auth'
import { SECTIONS, type Section, usePassOn, useStaff } from '@/lib/handoffs'

/** Who a patient or a section can go to: every nurse, or one person (not yourself). */
export function RecipientSelect({
  id,
  value,
  onChange,
}: {
  id: string
  value: number | null
  onChange: (value: number | null) => void
}) {
  const { data: me } = useMe()
  const staff = useStaff()
  return (
    <NativeSelect
      id={id}
      aria-label="To"
      value={value === null ? '' : String(value)}
      onChange={(e) => onChange(e.target.value === '' ? null : Number(e.target.value))}
    >
      <option value="">All the nurses</option>
      {(staff.data ?? [])
        .filter((person) => person.id !== me?.id)
        .map((person) => (
          <option key={person.id} value={person.id}>
            {person.name} ({person.role})
          </option>
        ))}
    </NativeSelect>
  )
}

/**
 * Pass the patient, or one section of the visit, to someone for attention
 * (D-0014). It shows on their Tasks screen. It doesn't let them write in the
 * visit: that is still the clinic's permission.
 */
export function PassDialog({ visitId, onClose }: { visitId: number; onClose: () => void }) {
  const pass = usePassOn(visitId)
  const [section, setSection] = useState<NonNullable<Section>>('patient')
  const [toUser, setToUser] = useState<number | null>(null)
  const [message, setMessage] = useState('')

  function submit() {
    pass.mutate(
      { section, to_user_id: toUser, message },
      {
        onSuccess: (handoff) => {
          toast.success(`Passed to ${handoff.to_name}`)
          onClose()
        },
      },
    )
  }

  return (
    <Dialog open onOpenChange={(open) => !open && onClose()}>
      <DialogContent className="sm:max-w-md">
        <DialogHeader>
          <DialogTitle>Pass to someone</DialogTitle>
          <DialogDescription>
            It appears on their Tasks screen until they mark it done.
          </DialogDescription>
        </DialogHeader>
        <div className="grid gap-3">
          <div className="grid gap-1.5">
            <Label htmlFor="pass-section">What</Label>
            <NativeSelect
              id="pass-section"
              aria-label="What"
              value={section}
              onChange={(e) => setSection(e.target.value as NonNullable<Section>)}
            >
              {SECTIONS.map((s) => (
                <option key={s.value} value={s.value}>
                  {s.label}
                </option>
              ))}
            </NativeSelect>
          </div>
          <div className="grid gap-1.5">
            <Label htmlFor="pass-to">To</Label>
            <RecipientSelect id="pass-to" value={toUser} onChange={setToUser} />
          </div>
          <div className="grid gap-1.5">
            <Label htmlFor="pass-message">Message</Label>
            <Textarea
              id="pass-message"
              rows={2}
              maxLength={300}
              placeholder="e.g. Please do the dressing"
              value={message}
              onChange={(e) => setMessage(e.target.value)}
            />
          </div>
        </div>
        <DialogFooter>
          <Button variant="outline" onClick={onClose}>
            Cancel
          </Button>
          <Button disabled={pass.isPending} onClick={submit}>
            Pass on
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
