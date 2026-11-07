import { useState } from 'react'
import { Button } from '@/components/ui/button'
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
  linkByName,
  type TestItem,
  type TestResult,
  useLabTests,
  useSetTestResult,
} from '@/lib/sets'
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
  onRows,
  onNote,
}: {
  visit: Visit
  rows: TestItem[]
  note: string
  canWriteResults: boolean
  onRows: (rows: TestItem[]) => void
  onNote: (note: string) => void
}) {
  const tests = useLabTests()
  const ids = new Map((tests.data ?? []).map((t) => [t.name.toLowerCase(), t.id]))
  const instructions = new Map((tests.data ?? []).map((t) => [t.id, t.instructions]))
  const saved = new Set((visit.content.tests ?? []).map((t) => t.uid))
  const results = new Map(visit.test_results.map((r) => [r.uid, r]))

  function change(next: TestItem[]) {
    const { rows: updated, linked } = linkByName(next, rows, ids, 'lab_test_id')
    const picked = new Set(linked)
    onRows(
      updated.map((row) =>
        picked.has(row.uid) && !row.note && row.lab_test_id != null
          ? { ...row, note: instructions.get(row.lab_test_id) ?? '' }
          : row,
      ),
    )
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
          />
        ) : null
      }
    />
  )
}

/** A test's result, with a button to type it in or change it. */
export function TestResultLine({
  visitId,
  testName,
  uid,
  result,
  canWrite,
}: {
  visitId: number
  testName: string
  uid: string
  result: TestResult | undefined
  canWrite: boolean
}) {
  const [editing, setEditing] = useState(false)
  if (!result && !canWrite) return null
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
