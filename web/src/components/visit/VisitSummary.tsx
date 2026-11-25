import type { ReactNode } from 'react'
import type { Schemas } from '@/api/client'
import { TestResultLine } from '@/components/visit/TestsSection'
import type { TestResult } from '@/lib/sets'
import {
  type FieldDef,
  fullContent,
  isEmpty,
  type Medicine,
  plainValueText,
  valueText,
} from '@/lib/visit'

/** "Paracetamol 500 mg — 1 tab · 1-0-1 · After food · 3 days. Note" */
function medicineLine(m: Medicine): string {
  const how = [m.dose, m.frequency, m.timing, m.duration].filter(Boolean).join(' · ')
  return [m.name, how && ` — ${how}`, m.note && `. ${m.note}`].filter(Boolean).join('')
}

function Part({ title, note, children }: { title: string; note?: string; children?: ReactNode }) {
  if (!children && !note) return null
  return (
    <div className="grid gap-0.5">
      <p className="text-xs font-medium tracking-wide text-muted-foreground uppercase">{title}</p>
      {children}
      {note && <p className="text-sm whitespace-pre-line text-muted-foreground">{note}</p>}
    </div>
  )
}

/** A list of lines, or nothing when there are none (so its section can hide). */
function list(items: string[]) {
  if (items.length === 0) return null
  return (
    <ul className="grid gap-0.5 text-sm">
      {items.map((item, i) => (
        <li key={i}>{item}</li>
      ))}
    </ul>
  )
}

/** A visit as text: for past visits, for nurses, and once a visit is finished. */
export function VisitSummary({
  content: partial,
  visitFields,
  results = [],
  resultsFor,
  scansOf,
}: {
  content: Schemas['VisitContent']
  visitFields: FieldDef[]
  results?: TestResult[]
  /** The visit whose test results can be typed in here, when the user may write in it. */
  resultsFor?: number
  /** Whose scans to show under the tests, and whether one can be attached here. */
  scansOf?: { patientId: number; visitId: number; canAdd: boolean }
}) {
  const content = fullContent(partial)
  const known = new Set(visitFields.map((f) => f.key))
  const values = [
    ...visitFields
      .filter((f) => content.extra[f.key] !== undefined)
      .map((f) => `${f.label} ${valueText(f, content.extra[f.key])}`),
    // Fields the clinic has since removed still show what was recorded.
    ...Object.entries(content.extra)
      .filter(([key]) => !known.has(key))
      .map(([key, value]) => `${key} ${plainValueText(value)}`),
  ]
  const named = (rows: { name: string; note?: string }[]) =>
    rows.map((r) => (r.note ? `${r.name}. ${r.note}` : r.name))

  const parts = [
    values.length > 0 && (
      <Part key="extra" title="Visit details">
        <p className="text-sm">{values.join(' · ')}</p>
      </Part>
    ),
    <Part key="symptoms" title="Symptoms" note={content.symptoms_note}>
      {content.symptoms.length > 0 && (
        <p className="text-sm">
          {content.symptoms
            .map((s) => (s.duration ? `${s.name} (${s.duration})` : s.name))
            .join(', ')}
        </p>
      )}
    </Part>,
    content.notes && (
      <Part key="notes" title="Analysis and notes">
        <p className="text-sm whitespace-pre-line">{content.notes}</p>
      </Part>
    ),
    <Part key="medicines" title="Medicines" note={content.medicines_note}>
      {list(content.medicines.map(medicineLine))}
    </Part>,
    <Part key="precautions" title="Precautions" note={content.precautions_note}>
      {list(named(content.precautions))}
    </Part>,
    <Part key="procedures" title="Procedures" note={content.procedures_note}>
      {list(named(content.procedures))}
    </Part>,
    <Part key="tests" title="Tests" note={content.tests_note}>
      {content.tests.length > 0 && (
        <ul className="grid gap-1 text-sm">
          {content.tests.map((test) => (
            <li key={test.uid} className="grid gap-0.5">
              <span>{test.note ? `${test.name}. ${test.note}` : test.name}</span>
              <TestResultLine
                visitId={resultsFor ?? 0}
                testName={test.name}
                uid={test.uid}
                result={results.find((r) => r.uid === test.uid)}
                canWrite={resultsFor !== undefined}
                scansOf={scansOf}
              />
            </li>
          ))}
        </ul>
      )}
    </Part>,
  ]

  if (isEmpty(content)) return <p className="text-sm text-muted-foreground">Nothing was written.</p>
  return <div className="grid gap-3">{parts}</div>
}
