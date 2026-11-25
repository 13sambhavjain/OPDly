import { Paperclip } from 'lucide-react'
import { useState } from 'react'
import { Button } from '@/components/ui/button'
import { AddScanDialog } from '@/components/visit/ScansCard'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { Textarea } from '@/components/ui/textarea'
import { type Column, RowsSection } from '@/components/visit/RowsSection'
import { formatDate } from '@/lib/format'
import {
  linkWithInstructions,
  type TestItem,
  type TestResult,
  useLabTests,
  useSetTestResult,
} from '@/lib/sets'
import { useScans } from '@/lib/scans'
import type { Visit } from '@/lib/visit'

/**
 * The tests section (requirements §5). Picking a test from the clinic's list
 * links it, and copies its instructions (such as fasting) into the note. Once
 * a test is saved, its result can be typed in, also after the visit is
 * finished (D-0013).
 */
export function TestsSection({
  visit,
  rows,
  note,
  canWriteResults,
  canAddScans,
  onRows,
  onNote,
}: {
  visit: Visit
  rows: TestItem[]
  note: string
  canWriteResults: boolean
  canAddScans: boolean
  onRows: (rows: TestItem[]) => void
  onNote: (note: string) => void
}) {
  const tests = useLabTests()
  const saved = new Set((visit.content.tests ?? []).map((t) => t.uid))
  const results = new Map(visit.test_results.map((r) => [r.uid, r]))

  function change(next: TestItem[]) {
    onRows(linkWithInstructions(next, rows, tests.data ?? [], 'lab_test_id'))
  }

  const columns: Column<TestItem>[] = [
    { key: 'name', label: 'Test', suggestions: (tests.data ?? []).map((t) => t.name) },
    { key: 'note', label: 'Note', className: 'w-full sm:w-56' },
  ]

  return (
    <RowsSection
      id="tests"
      title="Tests"
      rows={rows}
      columns={columns}
      blank={{ name: '', note: '' }}
      addLabel="Add test"
      note={note}
      onRows={change}
      onNote={onNote}
      below={(row) =>
        saved.has(row.uid) ? (
          <TestResultLine
            visitId={visit.id}
            testName={row.name}
            uid={row.uid}
            result={results.get(row.uid)}
            canWrite={canWriteResults}
            scansOf={{ patientId: visit.patient.id, visitId: visit.id, canAdd: canAddScans }}
          />
        ) : null
      }
    />
  )
}

/**
 * A test's result: typed in, attached as a scan of the report, or both
 * (requirements §5). The buttons add or change them.
 */
export function TestResultLine({
  visitId,
  testName,
  uid,
  result,
  canWrite,
  scansOf,
}: {
  visitId: number
  testName: string
  uid: string
  result: TestResult | undefined
  canWrite: boolean
  /** Whose scans to look in for this test's report, and whether one can be attached. */
  scansOf?: { patientId: number; visitId: number; canAdd: boolean }
}) {
  const [editing, setEditing] = useState(false)
  const [attaching, setAttaching] = useState(false)
  const scans = useScans(scansOf?.patientId)
  const attached = (scans.data ?? []).filter(
    (scan) => scan.test?.uid === uid && scan.test.visit_id === scansOf?.visitId,
  )
  const canAttach = Boolean(scansOf?.canAdd)
  if (!result && !canWrite && !canAttach && attached.length === 0) return null
  return (
    <div className="flex flex-wrap items-center gap-x-2 pl-1 text-xs">
      {result ? (
        <span>
          <span className="font-medium">Result:</span>{' '}
          <span className="whitespace-pre-line">{result.text}</span>{' '}
          <span className="text-muted-foreground">
            ({result.recorded_by}, {formatDate(result.recorded_at)})
          </span>
        </span>
      ) : null}
      {canWrite && (
        <Button
          variant="outline"
          size="xs"
          aria-label={`${result ? 'Change' : 'Add'} the result of ${testName}`}
          onClick={() => setEditing(true)}
        >
          {result ? 'Change result' : 'Add result'}
        </Button>
      )}
      {attached.map((scan) => (
        <a
          key={scan.id}
          href={`/api/scans/${scan.id}/file`}
          target="_blank"
          rel="noreferrer"
          className="flex items-center gap-1 underline underline-offset-2"
        >
          <Paperclip className="size-3" /> Scan of the report
        </a>
      ))}
      {canAttach && scansOf && (
        <Button
          variant="outline"
          size="xs"
          aria-label={`Attach a scan of the result of ${testName}`}
          onClick={() => setAttaching(true)}
        >
          <Paperclip /> Attach scan
        </Button>
      )}
      {attaching && scansOf && (
        <AddScanDialog
          patientId={scansOf.patientId}
          visitId={scansOf.visitId}
          test={{ uid, name: testName }}
          onClose={() => setAttaching(false)}
        />
      )}
      {editing && (
        <ResultDialog
          visitId={visitId}
          testName={testName}
          uid={uid}
          current={result?.text ?? ''}
          onClose={() => setEditing(false)}
        />
      )}
    </div>
  )
}

function ResultDialog({
  visitId,
  testName,
  uid,
  current,
  onClose,
}: {
  visitId: number
  testName: string
  uid: string
  current: string
  onClose: () => void
}) {
  const [text, setText] = useState(current)
  const save = useSetTestResult(visitId)
  return (
    <Dialog open onOpenChange={(open) => !open && onClose()}>
      <DialogContent className="sm:max-w-md">
        <DialogHeader>
          <DialogTitle>Result: {testName}</DialogTitle>
          <DialogDescription>
            As written on the report. Leave it empty to remove the result.
          </DialogDescription>
        </DialogHeader>
        <Textarea
          aria-label={`${testName} result`}
          autoFocus
          rows={4}
          value={text}
          onChange={(e) => setText(e.target.value)}
        />
        <DialogFooter>
          <Button variant="outline" onClick={onClose}>
            Cancel
          </Button>
          <Button
            disabled={save.isPending}
            onClick={() => save.mutate({ uid, text }, { onSuccess: onClose })}
          >
            Save
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
