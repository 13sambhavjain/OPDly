import { Plus, X } from 'lucide-react'
import { type ReactNode, useState } from 'react'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Textarea } from '@/components/ui/textarea'
import { newUid } from '@/lib/visit'
import { cn } from '@/lib/utils'

type BaseRow = { uid: string; name: string }

export type Column<Row> = {
  key: keyof Row & string
  label: string
  placeholder?: string
  /** Offered while typing. Anything else can still be typed. */
  suggestions?: string[]
  /** Tailwind width classes; the name column fills the rest. */
  className?: string
}

type Props<Row extends BaseRow> = {
  id: string
  title: string
  rows: Row[]
  columns: Column<Row>[]
  /** The section's own note. Left out with onNote, there is none (as in a prescription set). */
  note?: string
  /** A blank row, minus its uid. */
  blank: Omit<Row, 'uid'>
  addLabel: string
  onRows: (rows: Row[]) => void
  onNote?: (note: string) => void
  /** Shown under a row, e.g. the medicine's suggested dose. */
  below?: (row: Row) => ReactNode
}

/**
 * One section of the visit: a list of rows the doctor types into, and the
 * section's own free-text note (requirements, principle 2).
 *
 * `<Row extends BaseRow>` makes this a generic component: the same code works
 * for symptoms, medicines and the other sections, and TypeScript still knows
 * which fields each kind of row has.
 */
export function RowsSection<Row extends BaseRow>({
  id,
  title,
  rows,
  columns,
  note,
  blank,
  addLabel,
  onRows,
  onNote,
  below,
}: Props<Row>) {
  // The row just added, so its first box can take the cursor.
  const [focusUid, setFocusUid] = useState<string | null>(null)

  function update(uid: string, key: keyof Row, value: string) {
    onRows(rows.map((row) => (row.uid === uid ? { ...row, [key]: value } : row)))
  }

  function add() {
    const uid = newUid()
    onRows([...rows, { ...blank, uid } as Row])
    setFocusUid(uid)
  }

  return (
    // The id lets a link open the visit at this section, e.g. from the Tasks screen.
    <Card id={id} className="scroll-mt-20">
      <CardHeader>
        <CardTitle>{title}</CardTitle>
      </CardHeader>
      <CardContent className="grid gap-3">
        {columns.map(
          (column) =>
            column.suggestions && (
              <datalist key={column.key} id={`${id}-${column.key}`}>
                {column.suggestions.map((s) => (
                  <option key={s} value={s} />
                ))}
              </datalist>
            ),
        )}

        {rows.map((row) => {
          const unnamed =
            !row.name.trim() && columns.some((c) => c.key !== 'name' && String(row[c.key] ?? ''))
          return (
            <div key={row.uid} className="grid gap-1">
              <div className="flex items-start gap-2">
                <div className="flex flex-1 flex-wrap gap-2">
                  {columns.map((column, index) => (
                    <Input
                      key={column.key}
                      aria-label={column.label}
                      placeholder={column.placeholder ?? column.label}
                      list={column.suggestions ? `${id}-${column.key}` : undefined}
                      autoFocus={index === 0 && row.uid === focusUid}
                      aria-invalid={column.key === 'name' && unnamed}
                      className={cn(column.key === 'name' ? 'min-w-48 flex-1' : column.className)}
                      value={String(row[column.key] ?? '')}
                      onChange={(e) => update(row.uid, column.key, e.target.value)}
                    />
                  ))}
                </div>
                <Button
                  variant="ghost"
                  size="icon"
                  aria-label={`Remove ${row.name || 'row'}`}
                  onClick={() => onRows(rows.filter((r) => r.uid !== row.uid))}
                >
                  <X />
                </Button>
              </div>
              {unnamed && (
                <p className="text-xs text-destructive">Add a name, or this row won't be saved.</p>
              )}
              {below?.(row)}
            </div>
          )
        })}

        <div>
          <Button variant="outline" size="sm" onClick={add}>
            <Plus /> {addLabel}
          </Button>
        </div>
        {onNote && (
          <Textarea
            aria-label={`${title} note`}
            rows={2}
            placeholder="Note"
            value={note}
            onChange={(e) => onNote(e.target.value)}
          />
        )}
      </CardContent>
    </Card>
  )
}
