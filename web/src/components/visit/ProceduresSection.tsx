import { type Column, RowsSection } from '@/components/visit/RowsSection'
import { linkWithInstructions, useProcedures } from '@/lib/sets'
import type { ProcedureItem } from '@/lib/visit'

/**
 * The procedures section. Picking a procedure from the clinic's list links it,
 * so its price goes on the bill, and copies its instructions into the note.
 */
export function ProceduresSection({
  rows,
  note,
  onRows,
  onNote,
}: {
  rows: ProcedureItem[]
  note: string
  onRows: (rows: ProcedureItem[]) => void
  onNote: (note: string) => void
}) {
  const procedures = useProcedures()
  const columns: Column<ProcedureItem>[] = [
    {
      key: 'name',
      label: 'Procedure',
      suggestions: (procedures.data ?? []).map((p) => p.name),
    },
    { key: 'note', label: 'Note', className: 'w-full sm:w-56' },
  ]
  return (
    <RowsSection
      id="procedures"
      title="Procedures"
      rows={rows}
      columns={columns}
      blank={{ name: '', note: '' }}
      addLabel="Add procedure"
      note={note}
      onRows={(next) =>
        onRows(linkWithInstructions(next, rows, procedures.data ?? [], 'procedure_id'))
      }
      onNote={onNote}
    />
  )
}
