import { ArrowLeft, Plus, X } from 'lucide-react'
import { type FormEvent, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router'
import { toast } from 'sonner'
import { ConfirmDialog } from '@/components/ConfirmDialog'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { type Column, RowsSection } from '@/components/visit/RowsSection'
import { atLeast, useMe } from '@/lib/auth'
import { useDrugs } from '@/lib/medicines'
import {
  linkByName,
  type PrescriptionSet,
  type Rows,
  setRows,
  useDeleteSet,
  useLabTests,
  useProcedures,
  useSaveSet,
  useSets,
} from '@/lib/sets'
import { type Medicine, newUid, useVisitForm } from '@/lib/visit'

/** The clinic's prescription sets (requirements §3, D-0013). */
export function SetsPage() {
  const sets = useSets()
  const { data: me } = useMe()
  const isDoctor = me ? atLeast(me.role, 'doctor') : false

  return (
    <div className="grid gap-6">
      <div className="flex flex-wrap items-center gap-3">
        <div>
          <h1 className="text-2xl font-semibold">Prescription sets</h1>
          <p className="text-sm text-muted-foreground">
            Medicines, precautions, procedures and tests added to a visit together. A visit
            suggests the sets tagged with its symptoms. A medicine without a dose here gets one
            from its rules.
          </p>
        </div>
        {isDoctor && (
          <Button className="ml-auto" nativeButton={false} render={<Link to="/sets/new" />}>
            <Plus /> New set
          </Button>
        )}
      </div>

      {sets.isPending ? (
        <p className="text-muted-foreground">Loading…</p>
      ) : (sets.data ?? []).length === 0 ? (
        <p className="text-muted-foreground">
          No sets yet. A doctor can make one here, or save a visit's prescription as a set.
        </p>
      ) : (
        <Card className="gap-0 divide-y py-0">
          {(sets.data ?? []).map((set) => (
            <SetRow key={set.id} set={set} editable={isDoctor} />
          ))}
        </Card>
      )}
    </div>
  )
}

function SetRow({ set, editable }: { set: PrescriptionSet; editable: boolean }) {
  const medicines = (set.medicines ?? []).map((m) =>
    [m.name, m.dose, m.frequency, m.timing, m.duration].filter(Boolean).join(' · '),
  )
  const lines: [string, string[]][] = [
    ['Medicines', medicines],
    ['Precautions', (set.precautions ?? []).map((p) => p.name)],
    ['Procedures', (set.procedures ?? []).map((p) => p.name)],
    ['Tests', (set.tests ?? []).map((t) => t.name)],
  ]
  return (
    <div className="grid gap-1 p-3">
      <div className="flex flex-wrap items-center gap-2">
        <span className="font-medium">{set.name}</span>
        {(set.tags ?? []).map((tag) => (
          <Badge key={tag} variant="secondary">
            {tag}
          </Badge>
        ))}
        {editable && (
          <Button
            size="sm"
            variant="outline"
            className="ml-auto"
            nativeButton={false}
            render={<Link to={`/sets/${set.id}`} />}
          >
            Edit
          </Button>
        )}
      </div>
      {lines
        .filter(([, items]) => items.length > 0)
        .map(([title, items]) => (
          <p key={title} className="text-sm">
            <span className="text-muted-foreground">{title}:</span> {items.join('; ')}
          </p>
        ))}
    </div>
  )
}

/** Make or change a set. Doctors only; the server checks too. */
export function SetPage() {
  const setId = useParams().setId
  const sets = useSets()
  if (sets.isPending) return <p className="text-muted-foreground">Loading…</p>
  const found = setId ? (sets.data ?? []).find((s) => s.id === Number(setId)) : undefined
  if (setId && !found) return <p className="text-destructive">This set doesn't exist.</p>
  // key: a different set starts a fresh form.
  return <SetEditor key={setId ?? 'new'} existing={found} />
}

function SetEditor({ existing }: { existing?: PrescriptionSet }) {
  const navigate = useNavigate()
  const form = useVisitForm()
  const drugs = useDrugs()
  const tests = useLabTests()
  const procedures = useProcedures()
  const save = useSaveSet()
  const remove = useDeleteSet()
  const [name, setName] = useState(existing?.name ?? '')
  const [tags, setTags] = useState<string[]>(existing?.tags ?? [])
  const [tag, setTag] = useState('')
  const [deleting, setDeleting] = useState(false)
  // Rows carry an ID while they are edited here, as in a visit; it isn't saved.
  const [rows, setRows_] = useState<Rows>(() => {
    const withUid = <T,>(list: T[] | undefined) => (list ?? []).map((r) => ({ ...r, uid: newUid() }))
    return {
      medicines: withUid(existing?.medicines),
      precautions: withUid(existing?.precautions),
      procedures: withUid(existing?.procedures),
      tests: withUid(existing?.tests),
    }
  })

  const drugIds = new Map((drugs.data ?? []).map((d) => [d.name.toLowerCase(), d.id]))
  const testIds = new Map((tests.data ?? []).map((t) => [t.name.toLowerCase(), t.id]))
  const procedureIds = new Map((procedures.data ?? []).map((p) => [p.name.toLowerCase(), p.id]))
  const set =
    <K extends keyof Rows>(key: K) =>
    (value: Rows[K]) =>
      setRows_((r) => ({ ...r, [key]: value }))

  function addTag(event: FormEvent) {
    event.preventDefault()
    const text = tag.trim()
    if (text && !tags.some((t) => t.toLowerCase() === text.toLowerCase())) setTags([...tags, text])
    setTag('')
  }

  function submit() {
    const body = { name, tags, ...setRows(rows) }
    save.mutate(
      { id: existing?.id, body },
      {
        onSuccess: () => {
          toast.success(`Saved ${name.trim()}`)
          navigate('/sets')
        },
      },
    )
  }

  const medicineColumns: Column<Medicine>[] = [
    { key: 'name', label: 'Medicine', suggestions: (drugs.data ?? []).map((d) => d.name) },
    { key: 'dose', label: 'Dose', placeholder: 'From rules', className: 'w-24' },
    { key: 'frequency', label: 'How often', className: 'w-24' },
    { key: 'timing', label: 'When', className: 'w-32' },
    { key: 'duration', label: 'For how long', className: 'w-28' },
    { key: 'note', label: 'Note', className: 'w-full' },
  ]

  return (
    <div className="grid gap-6">
      <Link to="/sets" className="flex items-center gap-1 text-sm text-muted-foreground">
        <ArrowLeft className="size-4" /> Prescription sets
      </Link>
      <h1 className="text-2xl font-semibold">{existing ? existing.name : 'New set'}</h1>

      <Card>
        <CardHeader>
          <CardTitle>Name and symptom tags</CardTitle>
        </CardHeader>
        <CardContent className="grid gap-4">
          <div className="grid gap-1.5">
            <Label htmlFor="set-name">Name</Label>
            <Input
              id="set-name"
              className="max-w-sm"
              placeholder="e.g. Viral fever (adult)"
              value={name}
              onChange={(e) => setName(e.target.value)}
            />
          </div>
          <div className="grid gap-2">
            <Label htmlFor="set-tag">Suggest it for these symptoms</Label>
            {tags.length > 0 && (
              <div className="flex flex-wrap gap-1.5">
                {tags.map((t) => (
                  <Badge key={t} variant="secondary" className="gap-1">
                    {t}
                    <button
                      type="button"
                      aria-label={`Remove ${t}`}
                      onClick={() => setTags(tags.filter((other) => other !== t))}
                    >
                      <X className="size-3" />
                    </button>
                  </Badge>
                ))}
              </div>
            )}
            <form onSubmit={addTag} className="flex max-w-sm gap-2">
              <datalist id="set-symptoms">
                {(form.data?.symptoms ?? []).map((s) => (
                  <option key={s} value={s} />
                ))}
              </datalist>
              <Input
                id="set-tag"
                list="set-symptoms"
                placeholder="A symptom"
                value={tag}
                onChange={(e) => setTag(e.target.value)}
              />
              <Button type="submit" variant="outline" disabled={!tag.trim()}>
                Add
              </Button>
            </form>
          </div>
        </CardContent>
      </Card>

      <RowsSection
        id="set-medicines"
        title="Medicines"
        rows={rows.medicines}
        columns={medicineColumns}
        blank={{ name: '', dose: '', frequency: '', timing: '', duration: '', note: '' }}
        addLabel="Add medicine"
        onRows={(next) => set('medicines')(linkByName(next, rows.medicines, drugIds, 'drug_id').rows)}
      />
      <RowsSection
        id="set-precautions"
        title="Precautions"
        rows={rows.precautions}
        columns={[{ key: 'name', label: 'Precaution' }]}
        blank={{ name: '', note: '' }}
        addLabel="Add precaution"
        onRows={set('precautions')}
      />
      <RowsSection
        id="set-procedures"
        title="Procedures"
        rows={rows.procedures}
        columns={[
          {
            key: 'name',
            label: 'Procedure',
            suggestions: (procedures.data ?? []).map((p) => p.name),
          },
          { key: 'note', label: 'Note', className: 'w-full sm:w-56' },
        ]}
        blank={{ name: '', note: '' }}
        addLabel="Add procedure"
        onRows={(next) =>
          set('procedures')(linkByName(next, rows.procedures, procedureIds, 'procedure_id').rows)
        }
      />
      <RowsSection
        id="set-tests"
        title="Tests"
        rows={rows.tests}
        columns={[
          { key: 'name', label: 'Test', suggestions: (tests.data ?? []).map((t) => t.name) },
          { key: 'note', label: 'Note', className: 'w-full sm:w-56' },
        ]}
        blank={{ name: '', note: '' }}
        addLabel="Add test"
        onRows={(next) => set('tests')(linkByName(next, rows.tests, testIds, 'lab_test_id').rows)}
      />

      <div className="sticky bottom-0 -mx-4 flex items-center gap-3 border-t bg-background px-4 py-3 sm:mx-0 sm:rounded-lg sm:border">
        {existing && (
          <Button variant="ghost" className="text-destructive" onClick={() => setDeleting(true)}>
            Delete set
          </Button>
        )}
        <Button className="ml-auto" disabled={!name.trim() || save.isPending} onClick={submit}>
          Save set
        </Button>
      </div>

      {deleting && existing && (
        <ConfirmDialog
          title={`Delete ${existing.name}?`}
          confirmLabel="Delete set"
          busy={remove.isPending}
          onClose={() => setDeleting(false)}
          onConfirm={() =>
            remove.mutate(existing.id, {
              onSuccess: () => {
                toast.success(`${existing.name} deleted`)
                navigate('/sets')
              },
            })
          }
        >
          <p>Visits that used it keep what was added from it.</p>
        </ConfirmDialog>
      )}
    </div>
  )
}
