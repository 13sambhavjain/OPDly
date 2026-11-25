import { Check, ExternalLink, LoaderCircle, Pencil, Plus, RefreshCw, Trash2, X } from 'lucide-react'
import { type FormEvent, useState } from 'react'
import { toast } from 'sonner'
import { ConfirmDialog } from '@/components/ConfirmDialog'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardAction, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { NativeSelect } from '@/components/ui/native-select'
import { Textarea } from '@/components/ui/textarea'
import { SECTION_NAME, suggestionText, valueLabel } from '@/lib/assist'
import { formatDate, todayIso } from '@/lib/format'
import {
  ACCEPT,
  fileProblem,
  isOpenReading,
  KIND_NAME,
  type Scan,
  type ScanField,
  type ScanKind,
  useAddScan,
  useScanActions,
  useScans,
} from '@/lib/scans'

const KINDS = Object.entries(KIND_NAME) as [ScanKind, string][]

/** A date without a time ("2024-03-14"), shown in the clinic's style. */
const day = (iso: string) => formatDate(`${iso}T00:00:00`)

/**
 * The patient's scans (requirements §9, D-0017): old prescriptions and reports
 * they brought, kept with the record and marked as external. What OPDly read
 * from one shows as a suggestion until a doctor confirms it (D-0004).
 */
export function ScansCard({
  patientId,
  visitId,
  canAdd,
  canConfirm,
}: {
  patientId: number
  /** The visit a new scan is added in. */
  visitId: number
  canAdd: boolean
  /** Confirming what was read is a doctor's. */
  canConfirm: boolean
}) {
  const scans = useScans(patientId)
  const [adding, setAdding] = useState(false)
  return (
    <Card id="scans">
      <CardHeader>
        <CardTitle>Scans</CardTitle>
        <CardDescription>Old prescriptions and reports the patient brought.</CardDescription>
        {canAdd && (
          <CardAction>
            <Button variant="outline" size="sm" onClick={() => setAdding(true)}>
              <Plus /> Add scan
            </Button>
          </CardAction>
        )}
      </CardHeader>
      <CardContent className="grid gap-3">
        {scans.error && <p className="text-sm text-destructive">{scans.error.message}</p>}
        {scans.data?.length === 0 && <p className="text-sm text-muted-foreground">None yet.</p>}
        {scans.data?.map((scan) => (
          <ScanView key={scan.id} scan={scan} canChange={canAdd} canConfirm={canConfirm} />
        ))}
      </CardContent>
      {adding && (
        <AddScanDialog patientId={patientId} visitId={visitId} onClose={() => setAdding(false)} />
      )}
    </Card>
  )
}

function ScanView({
  scan,
  canChange,
  canConfirm,
}: {
  scan: Scan
  canChange: boolean
  canConfirm: boolean
}) {
  const actions = useScanActions(scan)
  const [editing, setEditing] = useState(false)
  const [deleting, setDeleting] = useState(false)
  const unverified = scan.fields.filter((f) => !f.verified)
  const confirmed = scan.fields.filter((f) => f.verified)
  const file = `/api/scans/${scan.id}/file`
  const reading = scan.reading

  return (
    <details className="group rounded-lg border p-3">
      <summary className="cursor-pointer list-none">
        <p className="flex flex-wrap items-center gap-x-2 gap-y-1 text-sm font-medium">
          <span>{scan.document_date ? day(scan.document_date) : 'No date'}</span>
          <Badge variant="outline">{KIND_NAME[scan.kind]}</Badge>
          <Badge variant="secondary">External · scanned</Badge>
          {unverified.length > 0 && (
            <Badge variant="destructive">{unverified.length} not checked</Badge>
          )}
        </p>
        <p className="truncate text-sm text-muted-foreground">
          {scan.title || scan.filename}
          {scan.test && ` · result of ${scan.test.name}`}
        </p>
      </summary>

      <div className="mt-3 grid gap-3">
        {scan.content_type.startsWith('image/') && (
          <a href={file} target="_blank" rel="noreferrer">
            <img
              src={file}
              alt={`Scan: ${scan.title || scan.filename}`}
              loading="lazy"
              className="max-h-64 rounded-md border object-contain"
            />
          </a>
        )}
        <p className="flex flex-wrap items-center gap-x-3 gap-y-1 text-sm">
          <a
            href={file}
            target="_blank"
            rel="noreferrer"
            className="flex items-center gap-1 underline underline-offset-2"
          >
            <ExternalLink className="size-3.5" /> Open the scan
          </a>
          <span className="text-xs text-muted-foreground">
            Added by {scan.uploaded_by}, {formatDate(scan.uploaded_at)}
          </span>
        </p>
        {scan.note && <p className="text-sm whitespace-pre-line">{scan.note}</p>}

        {reading && isOpenReading(scan) && (
          <p className="flex items-center gap-1.5 text-sm text-muted-foreground">
            <LoaderCircle className="size-4 animate-spin" /> Being read…
          </p>
        )}
        {reading?.status === 'failed' && (
          <p className="text-sm text-muted-foreground">Not read: {reading.error}</p>
        )}
        {reading?.status === 'done' && scan.fields.length === 0 && (
          <p className="text-sm text-muted-foreground">
            Read, and nothing was recognised. The scan itself is saved.
          </p>
        )}

        {unverified.length > 0 && (
          <div className="grid gap-1.5">
            <p className="text-xs font-medium tracking-wide text-destructive uppercase">
              Read from the scan · not checked
            </p>
            <p className="text-xs text-muted-foreground">
              {canConfirm
                ? 'Compare each with the scan. Confirm it, correct it, or reject it.'
                : 'A doctor checks each of these against the scan.'}
            </p>
            {unverified.map((field) => (
              <FieldLine key={field.id} scan={scan} field={field} canConfirm={canConfirm} />
            ))}
          </div>
        )}
        {confirmed.length > 0 && (
          <div className="grid gap-1.5">
            <p className="text-xs font-medium tracking-wide text-muted-foreground uppercase">
              Confirmed
            </p>
            {confirmed.map((field) => (
              <FieldLine key={field.id} scan={scan} field={field} canConfirm={canConfirm} />
            ))}
          </div>
        )}

        {(canChange || scan.can_delete) && (
          <div className="flex flex-wrap gap-2">
            {canChange && (
              <Button variant="outline" size="xs" onClick={() => setEditing(true)}>
                <Pencil /> Details and note
              </Button>
            )}
            {canChange && reading && !isOpenReading(scan) && (
              <Button
                variant="outline"
                size="xs"
                disabled={actions.readAgain.isPending}
                onClick={() => actions.readAgain.mutate()}
              >
                <RefreshCw /> Read again
              </Button>
            )}
            {scan.can_delete && (
              <Button
                variant="ghost"
                size="xs"
                className="text-destructive"
                onClick={() => setDeleting(true)}
              >
                <Trash2 /> Delete
              </Button>
            )}
          </div>
        )}
      </div>

      {editing && <ScanDetailsDialog scan={scan} onClose={() => setEditing(false)} />}
      {deleting && (
        <ConfirmDialog
          title="Delete this scan?"
          confirmLabel="Delete for good"
          busy={actions.remove.isPending}
          onClose={() => setDeleting(false)}
          onConfirm={() =>
            actions.remove.mutate(undefined, {
              onSuccess: () => {
                setDeleting(false)
                toast.success('Scan deleted')
              },
            })
          }
        >
          <p>
            The file and everything read from it are deleted from the patient's record. It can't be
            undone.
          </p>
        </ConfirmDialog>
      )}
    </details>
  )
}

/** One thing read from a scan, with the text it came from. */
function FieldLine({
  scan,
  field,
  canConfirm,
}: {
  scan: Scan
  field: ScanField
  canConfirm: boolean
}) {
  const actions = useScanActions(scan)
  const [editing, setEditing] = useState(false)
  const text = suggestionText(field.section, field.values)
  const busy = actions.confirm.isPending || actions.reject.isPending
  return (
    <div className="grid gap-1 rounded-lg border px-2.5 py-1.5">
      <div className="flex items-start gap-2">
        <Badge variant="secondary" className="mt-0.5 shrink-0">
          {SECTION_NAME[field.section]}
        </Badge>
        <p className="min-w-0 flex-1 text-sm whitespace-pre-line">{text}</p>
      </div>
      {field.source && !field.verified && (
        <p className="text-xs text-muted-foreground">On the scan: “{field.source}”</p>
      )}
      {field.verified && (
        <p className="flex items-center gap-1 text-xs text-muted-foreground">
          <Check className="size-3.5" /> {field.edited ? 'Corrected and confirmed' : 'Confirmed'} by{' '}
          {field.verified_by}
          {field.verified_at && `, ${formatDate(field.verified_at)}`}
        </p>
      )}
      {canConfirm && (
        <div className="flex flex-wrap gap-1.5">
          {!field.verified && (
            <Button
              variant="outline"
              size="xs"
              disabled={busy}
              aria-label={`Confirm ${text}`}
              onClick={() => actions.confirm.mutate({ fieldId: field.id })}
            >
              <Check /> Confirm
            </Button>
          )}
          <Button
            variant="outline"
            size="xs"
            disabled={busy}
            aria-label={`Correct ${text}`}
            onClick={() => setEditing(true)}
          >
            <Pencil /> Correct
          </Button>
          <Button
            variant="ghost"
            size="xs"
            disabled={busy}
            aria-label={`${field.verified ? 'Remove' : 'Reject'} ${text}`}
            onClick={() => actions.reject.mutate(field.id)}
          >
            <X /> {field.verified ? 'Remove' : 'Reject'}
          </Button>
        </div>
      )}
      {editing && <FieldDialog scan={scan} field={field} onClose={() => setEditing(false)} />}
    </div>
  )
}

/** Correct what was read, then confirm it. */
function FieldDialog({
  scan,
  field,
  onClose,
}: {
  scan: Scan
  field: ScanField
  onClose: () => void
}) {
  const { confirm } = useScanActions(scan)
  const [values, setValues] = useState(field.values)
  function save(event: FormEvent) {
    event.preventDefault()
    confirm.mutate({ fieldId: field.id, values }, { onSuccess: onClose })
  }
  return (
    <Dialog open onOpenChange={(open) => !open && onClose()}>
      <DialogContent className="sm:max-w-md">
        <DialogHeader>
          <DialogTitle>Correct this {SECTION_NAME[field.section].toLowerCase()}</DialogTitle>
          <DialogDescription>
            {field.source ? `On the scan: “${field.source}”` : 'Write it as the scan says.'}
          </DialogDescription>
        </DialogHeader>
        <form className="grid gap-3" onSubmit={save}>
          {Object.keys(values).map((key) => {
            const id = `scan-field-${key}`
            const change = (value: string) => setValues((v) => ({ ...v, [key]: value }))
            return (
              <div key={key} className="grid gap-1.5">
                <Label htmlFor={id}>{valueLabel(field.section, key)}</Label>
                {key === 'text' ? (
                  <Textarea
                    id={id}
                    rows={3}
                    value={values[key]}
                    onChange={(e) => change(e.target.value)}
                  />
                ) : (
                  <Input
                    id={id}
                    type={key === 'date' ? 'date' : 'text'}
                    max={key === 'date' ? todayIso() : undefined}
                    value={values[key]}
                    onChange={(e) => change(e.target.value)}
                  />
                )}
              </div>
            )
          })}
          <DialogFooter>
            <Button type="button" variant="outline" onClick={onClose}>
              Cancel
            </Button>
            <Button type="submit" disabled={confirm.isPending}>
              Confirm
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  )
}

/** What kind of document it is, whose, its date, and the clinic's own note on it. */
function DetailFields({
  kind,
  title,
  documentDate,
  onKind,
  onTitle,
  onDate,
}: {
  kind: ScanKind
  title: string
  documentDate: string
  onKind?: (kind: ScanKind) => void
  onTitle: (title: string) => void
  onDate: (date: string) => void
}) {
  return (
    <>
      {onKind && (
        <div className="grid gap-1.5">
          <Label htmlFor="scan-kind">What it is</Label>
          <NativeSelect
            id="scan-kind"
            value={kind}
            onChange={(e) => onKind(e.target.value as ScanKind)}
          >
            {KINDS.map(([value, label]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </NativeSelect>
        </div>
      )}
      <div className="grid gap-1.5">
        <Label htmlFor="scan-title">From (optional)</Label>
        <Input
          id="scan-title"
          maxLength={120}
          placeholder="e.g. Dr Sharma, City Hospital"
          value={title}
          onChange={(e) => onTitle(e.target.value)}
        />
      </div>
      <div className="grid gap-1.5">
        <Label htmlFor="scan-date">Date on the document (optional)</Label>
        <Input
          id="scan-date"
          type="date"
          max={todayIso()}
          value={documentDate}
          onChange={(e) => onDate(e.target.value)}
        />
      </div>
    </>
  )
}

/**
 * Choose a photo or a PDF and add it to the patient's record. On a phone, the
 * file picker offers the camera. `test` attaches it to a test as its result.
 */
export function AddScanDialog({
  patientId,
  visitId,
  test,
  onClose,
}: {
  patientId: number
  visitId?: number
  test?: { uid: string; name: string }
  onClose: () => void
}) {
  const add = useAddScan(patientId)
  const [file, setFile] = useState<File>()
  const [kind, setKind] = useState<ScanKind>(test ? 'report' : 'prescription')
  const [title, setTitle] = useState('')
  const [documentDate, setDocumentDate] = useState('')
  const problem = file ? fileProblem(file) : null

  function save(event: FormEvent) {
    event.preventDefault()
    if (!file || problem) return
    add.mutate(
      { file, kind, title, documentDate, visitId, testUid: test?.uid },
      {
        onSuccess: () => {
          toast.success('Scan added')
          onClose()
        },
      },
    )
  }

  return (
    <Dialog open onOpenChange={(open) => !open && !add.isPending && onClose()}>
      <DialogContent className="sm:max-w-md">
        <DialogHeader>
          <DialogTitle>{test ? `Scan of the result: ${test.name}` : 'Add a scan'}</DialogTitle>
          <DialogDescription>
            A photo or a PDF, up to 10 MB. It is kept with the patient's record, marked as external.
          </DialogDescription>
        </DialogHeader>
        <form className="grid gap-3" onSubmit={save}>
          <div className="grid gap-1.5">
            <Label htmlFor="scan-file">File</Label>
            <Input
              id="scan-file"
              type="file"
              accept={ACCEPT}
              required
              aria-invalid={Boolean(problem)}
              onChange={(e) => setFile(e.target.files?.[0])}
            />
            {problem && <p className="text-xs text-destructive">{problem}</p>}
          </div>
          <DetailFields
            kind={kind}
            title={title}
            documentDate={documentDate}
            onKind={test ? undefined : setKind}
            onTitle={setTitle}
            onDate={setDocumentDate}
          />
          <DialogFooter>
            <Button type="button" variant="outline" disabled={add.isPending} onClick={onClose}>
              Cancel
            </Button>
            <Button type="submit" disabled={!file || Boolean(problem) || add.isPending}>
              {add.isPending ? 'Uploading…' : 'Add scan'}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  )
}

function ScanDetailsDialog({ scan, onClose }: { scan: Scan; onClose: () => void }) {
  const { update } = useScanActions(scan)
  const [kind, setKind] = useState<ScanKind>(scan.kind)
  const [title, setTitle] = useState(scan.title)
  const [documentDate, setDocumentDate] = useState(scan.document_date ?? '')
  const [note, setNote] = useState(scan.note)

  function save(event: FormEvent) {
    event.preventDefault()
    update.mutate(
      { kind, title, note, document_date: documentDate || null },
      { onSuccess: onClose },
    )
  }

  return (
    <Dialog open onOpenChange={(open) => !open && onClose()}>
      <DialogContent className="sm:max-w-md">
        <DialogHeader>
          <DialogTitle>Scan details</DialogTitle>
          <DialogDescription>{scan.filename}</DialogDescription>
        </DialogHeader>
        <form className="grid gap-3" onSubmit={save}>
          <DetailFields
            kind={kind}
            title={title}
            documentDate={documentDate}
            onKind={setKind}
            onTitle={setTitle}
            onDate={setDocumentDate}
          />
          <div className="grid gap-1.5">
            <Label htmlFor="scan-note">Note</Label>
            <Textarea
              id="scan-note"
              rows={3}
              placeholder="What it says, in your own words"
              value={note}
              onChange={(e) => setNote(e.target.value)}
            />
          </div>
          <DialogFooter>
            <Button type="button" variant="outline" onClick={onClose}>
              Cancel
            </Button>
            <Button type="submit" disabled={update.isPending}>
              Save
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  )
}
