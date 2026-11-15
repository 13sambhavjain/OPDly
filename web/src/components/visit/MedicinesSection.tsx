import { AlertTriangle } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { Button } from '@/components/ui/button'
import { type Column, RowsSection } from '@/components/visit/RowsSection'
import { type DoseSuggestion, useDoseSuggestions, useDrugs } from '@/lib/medicines'
import { linkByName } from '@/lib/sets'
import type { Medicine, Values } from '@/lib/visit'

const FREQUENCIES = ['1-0-1', '1-0-0', '0-0-1', '1-1-1', '0-1-0', 'SOS']
const TIMINGS = ['After food', 'Before food', 'With food', 'At bedtime', 'Empty stomach']
// Wait this long after the visit fields stop changing before asking for doses again.
const SETTLE_MS = 600

/** The value, once it has stopped changing for `ms`. Compared as JSON. */
function useSettled<T>(value: T, ms: number): T {
  const text = JSON.stringify(value)
  const [settled, setSettled] = useState(text)
  useEffect(() => {
    const timer = setTimeout(() => setSettled(text), ms)
    return () => clearTimeout(timer)
  }, [text, ms])
  return JSON.parse(settled) as T
}

/**
 * The medicines section (requirements §4). Picking a medicine from the
 * clinic's list fills in its dose, from its live rules or its usual dose, and
 * the rest; everything stays editable. The dose is filled in only when the
 * medicine is picked. Later, if the rules suggest something else (say the
 * weight was typed after), the row offers it and the doctor chooses.
 */
export function MedicinesSection({
  visitId,
  rows,
  savedUids,
  extra,
  note,
  onRows,
  onNote,
}: {
  visitId: number
  rows: Medicine[]
  /** Rows the server already has, so another device may have added them. */
  savedUids: Set<string>
  /** The visit fields on screen, such as the weight. */
  extra: Values
  note: string
  onRows: (rows: Medicine[]) => void
  onNote: (note: string) => void
}) {
  const drugs = useDrugs()
  const settled = useSettled(extra, SETTLE_MS)
  const suggestions = useDoseSuggestions(visitId, rows, settled)
  // Rows just picked from the list, waiting for their first suggestion.
  const waiting = useRef(new Set<string>())
  const ids = new Map((drugs.data ?? []).map((d) => [d.name.toLowerCase(), d.id]))

  // Rows added from a prescription set or a past visit are filled in like a
  // picked medicine, in the boxes they leave empty. A row that arrives from
  // another device is that device's to fill: filling it here too would be two
  // devices changing one section.
  const known = useRef(new Set(rows.map((r) => r.uid)))
  useEffect(() => {
    for (const row of rows) {
      if (known.current.has(row.uid)) continue
      known.current.add(row.uid)
      if (row.drug_id != null && !savedUids.has(row.uid)) waiting.current.add(row.uid)
    }
  }, [rows, savedUids])

  // Fill in a picked row once the suggestion is for the fields as they are now.
  const ready = suggestions.current && JSON.stringify(settled) === JSON.stringify(extra)
  useEffect(() => {
    if (!ready || waiting.current.size === 0) return
    const picked = waiting.current
    waiting.current = new Set()
    const fill = (row: Medicine): Medicine => {
      const found = row.drug_id != null && suggestions.byDrug.get(row.drug_id)
      if (!picked.has(row.uid) || !found) return row
      return {
        ...row,
        dose: row.dose || found.dose,
        frequency: row.frequency || found.frequency,
        timing: row.timing || found.timing,
        duration: row.duration || found.duration,
        note: row.note || found.note,
      }
    }
    onRows(rows.map(fill))
  }, [ready, suggestions.byDrug, rows, onRows])

  /** Typing a name that is on the list picks that medicine; changing it again unpicks it. */
  function change(next: Medicine[]) {
    const { rows: updated, linked } = linkByName(next, rows, ids, 'drug_id')
    for (const uid of updated.map((r) => r.uid)) known.current.add(uid)
    for (const uid of linked) waiting.current.add(uid)
    onRows(updated)
  }

  const columns: Column<Medicine>[] = [
    { key: 'name', label: 'Medicine', suggestions: (drugs.data ?? []).map((d) => d.name) },
    { key: 'dose', label: 'Dose', className: 'w-20' },
    { key: 'frequency', label: 'How often', suggestions: FREQUENCIES, className: 'w-24' },
    { key: 'timing', label: 'When', suggestions: TIMINGS, className: 'w-32' },
    { key: 'duration', label: 'For how long', className: 'w-28' },
    { key: 'note', label: 'Note', className: 'w-full' },
  ]

  return (
    <RowsSection
      id="medicines"
      title="Medicines"
      rows={rows}
      columns={columns}
      blank={{ name: '', dose: '', frequency: '', timing: '', duration: '', note: '' }}
      addLabel="Add medicine"
      note={note}
      onRows={change}
      onNote={onNote}
      below={(row) => {
        const found = row.drug_id != null ? suggestions.byDrug.get(row.drug_id) : undefined
        if (!found) return null
        return (
          <DoseHint
            row={row}
            suggestion={found}
            onUse={() =>
              onRows(rows.map((r) => (r.uid === row.uid ? { ...r, dose: found.dose } : r)))
            }
          />
        )
      }}
    />
  )
}

/** Under a medicine: its warnings, how the dose was worked out, or what is missing. */
function DoseHint({
  row,
  suggestion,
  onUse,
}: {
  row: Medicine
  suggestion: DoseSuggestion
  onUse: () => void
}) {
  const warnings = [suggestion.warning, suggestion.banned_warning].filter(Boolean)
  const differs = suggestion.dose !== '' && suggestion.dose !== row.dose.trim()
  return (
    <div className="grid gap-0.5 pl-1 text-xs">
      {warnings.map((warning) => (
        <p key={warning} role="alert" className="flex items-center gap-1 font-medium text-destructive">
          <AlertTriangle className="size-3.5 shrink-0" /> {warning}
        </p>
      ))}
      {differs && (
        <p className="flex flex-wrap items-center gap-x-2 text-muted-foreground">
          <span>
            Rules suggest <span className="font-medium text-foreground">{suggestion.dose}</span>
            {suggestion.explanation && `: ${suggestion.explanation}`}
          </span>
          <Button variant="outline" size="xs" onClick={onUse}>
            Use {suggestion.dose}
          </Button>
        </p>
      )}
      {!differs && suggestion.explanation && (
        <p className="text-muted-foreground">{suggestion.explanation}</p>
      )}
      {suggestion.message && <p className="text-amber-700">{suggestion.message}</p>}
    </div>
  )
}
