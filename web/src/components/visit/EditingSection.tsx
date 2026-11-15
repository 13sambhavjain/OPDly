import { Pencil } from 'lucide-react'
import type { ReactNode } from 'react'
import { Button } from '@/components/ui/button'
import { useMe } from '@/lib/auth'
import { type Editing, sectionLabel, type SectionName } from '@/lib/editing'

const NOTICE =
  'flex flex-wrap items-center gap-x-3 gap-y-1 rounded-lg border border-amber-300 bg-amber-50 px-3 py-2 text-sm text-amber-950 dark:border-amber-800 dark:bg-amber-950 dark:text-amber-100'

/**
 * One section of the visit, as far as who is editing it goes (D-0016). While
 * someone else has it, it is read-only here, and can be asked for.
 *
 * A disabled <fieldset> disables every input and button inside it, however deep,
 * so the sections themselves don't need to know.
 */
export function EditingSection({
  section,
  editing,
  onPassOver,
  children,
}: {
  section: SectionName
  editing: Editing
  /** Hand the section to whoever asked, after saving what was typed. */
  onPassOver: (section: SectionName) => void
  children: ReactNode
}) {
  const { data: me } = useMe()
  const other = editing.heldElsewhere(section)
  const asked = editing.askedHere(section)
  const label = sectionLabel(section)
  const asker = other?.asked_by

  return (
    <div className="grid min-w-0 gap-2">
      {other && (
        <div className={NOTICE}>
          <Pencil className="size-4 shrink-0" />
          <span>
            {other.name === me?.display_name
              ? `You are editing ${label} on another screen.`
              : `${other.name} is editing ${label}.`}{' '}
            {asker?.device === editing.device
              ? 'You asked for it: it comes to you when they agree or stop typing.'
              : asker && `${asker.name} has asked for it.`}
          </span>
          {!asker && (
            <Button
              variant="outline"
              size="xs"
              className="ml-auto"
              onClick={() => editing.ask(section)}
            >
              Ask for it
            </Button>
          )}
        </div>
      )}
      {asked?.asked_by && (
        <div role="alert" className={NOTICE}>
          <Pencil className="size-4 shrink-0" />
          <span>
            {asked.asked_by.name} is asking for {label}. It passes over when you stop typing.
          </span>
          <div className="ml-auto flex gap-2">
            <Button variant="outline" size="xs" onClick={() => editing.keep(section)}>
              Keep editing
            </Button>
            <Button size="xs" onClick={() => onPassOver(section)}>
              Pass it over
            </Button>
          </div>
        </div>
      )}
      <fieldset disabled={Boolean(other)} className="min-w-0">
        {children}
      </fieldset>
    </div>
  )
}
