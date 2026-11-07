import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'
import { api, type Schemas, unwrap } from '@/api/client'
import { type Content, fullContent, newUid, type Visit } from '@/lib/visit'

export type PrescriptionSet = Schemas['SetOut']
export type SetIn = Schemas['SetIn']
export type LabTest = Schemas['LabTestOut']
export type TestItem = Schemas['TestItem']
export type TestResult = Schemas['TestResultOut']

/** The rows a set adds, or a past visit's prescription. */
export type Rows = Pick<Content, 'medicines' | 'precautions' | 'procedures' | 'tests'>
// What a set stores: the same rows without their IDs.
type SetRows = Pick<Required<SetIn>, 'medicines' | 'precautions' | 'procedures' | 'tests'>

const SECTIONS = ['medicines', 'precautions', 'procedures', 'tests'] as const
// Rows from a visit, a set or a past visit: each section may be left out.
type AnyRows = Partial<Record<(typeof SECTIONS)[number], { name: string }[]>>

/** The clinic's prescription sets. They change rarely, so a minute-old copy is fine. */
export function useSets() {
  return useQuery({
    queryKey: ['sets'],
    queryFn: () => unwrap(api.GET('/api/sets')),
    staleTime: 60_000,
  })
}

export function useProcedures() {
  return useQuery({
    queryKey: ['procedures'],
    queryFn: () => unwrap(api.GET('/api/catalogue/procedures')),
    staleTime: 60_000,
  })
}

export function useLabTests() {
  return useQuery({
    queryKey: ['lab-tests'],
    queryFn: () => unwrap(api.GET('/api/catalogue/tests')),
    staleTime: 60_000,
  })
}

/** Create a set, or change it when `id` is given. Doctors only. */
export function useSaveSet() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: ({ id, body }: { id?: number; body: SetIn }) =>
      id === undefined
        ? unwrap(api.POST('/api/sets', { body }))
        : unwrap(api.PUT('/api/sets/{set_id}', { params: { path: { set_id: id } }, body })),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['sets'] }),
    onError: (error) => toast.error(error.message),
  })
}

export function useDeleteSet() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (id: number) =>
      unwrap(api.DELETE('/api/sets/{set_id}', { params: { path: { set_id: id } } })),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['sets'] }),
    onError: (error) => toast.error(error.message),
  })
}

/** Type in a test's result, or clear it with ''. Works on finished visits too. */
export function useSetTestResult(visitId: number) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: ({ uid, text }: { uid: string; text: string }) =>
      unwrap(
        api.PUT('/api/visits/{visit_id}/tests/{uid}/result', {
          params: { path: { visit_id: visitId, uid } },
          body: { text },
        }),
      ),
    onSuccess: (visit) => {
      queryClient.setQueryData(['visit', visitId], visit)
      // Later visits of the patient show it among their past visits.
      queryClient.invalidateQueries({ queryKey: ['visit'] })
    },
    onError: (error) => toast.error(error.message),
  })
}

type ListKey = 'drug_id' | 'lab_test_id' | 'procedure_id'

/**
 * Link rows to the clinic's list by name: a row whose name was just changed
 * to one on the list points at it, and one changed to anything else points
 * at nothing. `ids` maps lower-case names to IDs. Returns the rows, and the
 * IDs of rows that were just linked.
 */
export function linkByName<K extends ListKey, Row extends { uid: string; name: string } & Partial<Record<K, number | null>>>(
  next: Row[],
  previous: Row[],
  ids: Map<string, number>,
  key: K,
): { rows: Row[]; linked: string[] } {
  const before = new Map(previous.map((r) => [r.uid, r]))
  const linked: string[] = []
  const rows = next.map((row) => {
    if (before.get(row.uid)?.name === row.name) return row
    const id = ids.get(row.name.trim().toLowerCase()) ?? null
    if (id !== null && id !== row[key]) linked.push(row.uid)
    return id === (row[key] ?? null) ? row : { ...row, [key]: id }
  })
  return { rows, linked }
}

/**
 * linkByName for tests and procedures, which also copies a just-linked item's
 * instructions (such as fasting) into the row's note when the note is empty.
 */
export function linkWithInstructions<
  K extends 'lab_test_id' | 'procedure_id',
  Row extends { uid: string; name: string; note?: string } & Partial<Record<K, number | null>>,
>(
  next: Row[],
  previous: Row[],
  items: { id: number; name: string; instructions: string }[],
  key: K,
): Row[] {
  const ids = new Map(items.map((i) => [i.name.toLowerCase(), i.id]))
  const instructions = new Map(items.map((i) => [i.id, i.instructions]))
  const { rows, linked } = linkByName(next, previous, ids, key)
  const picked = new Set(linked)
  return rows.map((row) => {
    const id = row[key]
    return picked.has(row.uid) && !row.note && id != null
      ? { ...row, note: instructions.get(id) ?? '' }
      : row
  })
}

/**
 * Add rows to the visit, each with a new ID, leaving out any whose name is
 * already in its section. Returns the new content and how many rows it added.
 */
export function addRows(content: Content, rows: AnyRows): { content: Content; added: number } {
  const next = { ...content }
  let added = 0
  for (const section of SECTIONS) {
    const names = new Set(content[section].map((r) => r.name.trim().toLowerCase()))
    const fresh = (rows[section] ?? [])
      .filter((r) => !names.has(r.name.trim().toLowerCase()))
      .map((r) => ({ ...r, uid: newUid() }))
    added += fresh.length
    ;(next as Record<string, unknown>)[section] = [...content[section], ...fresh]
  }
  return { content: next, added }
}

/** The rows of a visit's prescription, without their IDs, for saving as a set. */
export function setRows(content: Rows): SetRows {
  const strip = <T extends { uid: string; name: string }>(rows: T[]) =>
    rows.filter((r) => r.name.trim()).map(({ uid: _uid, ...rest }) => rest)
  return {
    medicines: strip(content.medicines),
    precautions: strip(content.precautions),
    procedures: strip(content.procedures),
    tests: strip(content.tests),
  }
}

export function isEmptyPrescription(rows: AnyRows): boolean {
  return SECTIONS.every((section) => (rows[section] ?? []).length === 0)
}

/** The newest past visit with a prescription, for "Repeat last prescription". */
export function lastPrescription(visit: Visit) {
  for (const past of visit.past_visits) {
    const content = fullContent(past.content)
    if (!isEmptyPrescription(content)) return { startedAt: past.started_at, rows: content as Rows }
  }
  return null
}

/** Sets whose tags match any of these symptoms, the most matches first. */
export function setsForSymptoms(sets: PrescriptionSet[], symptoms: string[]) {
  const wanted = new Set(symptoms.map((s) => s.trim().toLowerCase()).filter(Boolean))
  return sets
    .map((set) => ({ set, matches: (set.tags ?? []).filter((t) => wanted.has(t.toLowerCase())) }))
    .filter((found) => found.matches.length > 0)
    .sort((a, b) => b.matches.length - a.matches.length)
}
