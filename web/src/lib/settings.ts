import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'
import { api, type Schemas, unwrap } from '@/api/client'
import { randomUUID } from '@/lib/random'

export type QueueSettings = Schemas['QueueSettingsIO']
export type OpdWindow = Schemas['OpdWindow']
export type FieldDef = Schemas['FieldDef']
export type UnitDef = Schemas['UnitDef']
export type ConditionDef = Schemas['ConditionDef']
export type FieldSettings = Schemas['ExtraFieldSettings']
export type ListSettings = Schemas['ListSettings']
export type MedicineSettings = Schemas['MedicineSettingsIO']
export type SamplePatient = Schemas['SamplePatient']
export type CatalogueItem = Schemas['LabTestOut']
export type CatalogueItemIn = Schemas['CatalogueItemIn']
export type CatalogueKind = 'test' | 'procedure'

/**
 * The clinic's settings that slice 10 brought into the app: the queue, fields,
 * lists, sample patients, and the test and procedure lists. Each part is saved
 * as a whole; the server checks it before saving anything.
 */

function useSaved(keys: string[][]) {
  const queryClient = useQueryClient()
  return () => {
    for (const queryKey of keys) queryClient.invalidateQueries({ queryKey })
    toast.success('Saved')
  }
}

export function useQueueSettings() {
  return useQuery({
    queryKey: ['queue-settings'],
    queryFn: () => unwrap(api.GET('/api/clinic/queue')),
  })
}

export function useSaveQueueSettings() {
  const saved = useSaved([['queue-settings'], ['queue']])
  return useMutation({
    mutationFn: (body: QueueSettings) => unwrap(api.PUT('/api/clinic/queue', { body })),
    onSuccess: saved,
    onError: (error) => toast.error(error.message),
  })
}

export function useFieldSettings() {
  return useQuery({
    queryKey: ['field-settings'],
    queryFn: () => unwrap(api.GET('/api/clinic/fields')),
  })
}

export function useSaveFieldSettings() {
  const saved = useSaved([['field-settings'], ['visit-form'], ['drugs']])
  return useMutation({
    mutationFn: (body: FieldSettings) => unwrap(api.PUT('/api/clinic/fields', { body })),
    onSuccess: saved,
    onError: (error) => toast.error(error.message),
  })
}

export function useListSettings() {
  return useQuery({
    queryKey: ['list-settings'],
    queryFn: () => unwrap(api.GET('/api/clinic/lists')),
  })
}

export function useSaveListSettings() {
  const saved = useSaved([['list-settings'], ['visit-form'], ['drugs']])
  return useMutation({
    mutationFn: (body: ListSettings) => unwrap(api.PUT('/api/clinic/lists', { body })),
    onSuccess: saved,
    onError: (error) => toast.error(error.message),
  })
}

export function useMedicineSettings() {
  return useQuery({
    queryKey: ['medicine-settings'],
    queryFn: () => unwrap(api.GET('/api/clinic/medicines')),
  })
}

export function useSaveMedicineSettings() {
  const saved = useSaved([['medicine-settings'], ['drugs']])
  return useMutation({
    mutationFn: (body: MedicineSettings) => unwrap(api.PUT('/api/clinic/medicines', { body })),
    onSuccess: saved,
    onError: (error) => toast.error(error.message),
  })
}

/** Tests or procedures, turned-off ones included, for the Settings screen. */
export function useCatalogue(kind: CatalogueKind) {
  return useQuery({
    queryKey: [kind === 'test' ? 'lab-tests' : 'procedures', 'all'],
    queryFn: () =>
      unwrap(
        kind === 'test'
          ? api.GET('/api/catalogue/tests', { params: { query: { include_inactive: true } } })
          : api.GET('/api/catalogue/procedures', { params: { query: { include_inactive: true } } }),
      ),
  })
}

export function useSaveCatalogueItem(kind: CatalogueKind) {
  const saved = useSaved([[kind === 'test' ? 'lab-tests' : 'procedures'], ['visit']])
  return useMutation({
    mutationFn: ({ id, body }: { id: number | null; body: CatalogueItemIn }) => {
      if (kind === 'test') {
        return unwrap(
          id === null
            ? api.POST('/api/catalogue/tests', { body })
            : api.PUT('/api/catalogue/tests/{item_id}', {
                params: { path: { item_id: id } },
                body,
              }),
        )
      }
      return unwrap(
        id === null
          ? api.POST('/api/catalogue/procedures', { body })
          : api.PUT('/api/catalogue/procedures/{item_id}', {
              params: { path: { item_id: id } },
              body,
            }),
      )
    },
    onSuccess: saved,
    onError: (error) => toast.error(error.message),
  })
}

/** A key for a new field or condition, from its label: "Blood sugar" → "blood_sugar". */
export function keyFrom(label: string, taken: string[]): string {
  let base = label
    .toLowerCase()
    .normalize('NFKD')
    .replace(/[^a-z0-9]+/g, '_')
    .replace(/^[^a-z]+|_+$/g, '')
    .slice(0, 34)
  if (!base) base = 'field'
  let key = base
  for (let n = 2; taken.includes(key); n++) key = `${base}_${n}`
  return key
}

/**
 * A field being edited. Choice options are kept as typed (one per line), so a
 * new line can be started; they become a list when the field is saved. `id`
 * keeps each row's boxes with it when rows move.
 */
export type FieldDraft = { id: string; def: FieldDef; optionsText: string; isNew: boolean }

export function draftsFrom(defs: FieldDef[]): FieldDraft[] {
  return defs.map((def) => ({
    id: randomUUID(),
    def,
    optionsText: (def.options ?? []).join('\n'),
    isNew: false,
  }))
}

/** The fields as the server takes them, each cleaned for its type. */
export function defsFrom(drafts: FieldDraft[]): FieldDef[] {
  return drafts.map(({ def, optionsText }) => {
    const number = def.type === 'number'
    const units: UnitDef[] = (def.units ?? [])
      .filter((u) => u.unit.trim())
      .map((u) =>
        number
          ? { unit: u.unit.trim(), min_value: u.min_value ?? null, max_value: u.max_value ?? null }
          : { unit: u.unit.trim() },
      )
    return {
      ...def,
      label: def.label.trim(),
      units: number ? units : units.slice(0, 1),
      options:
        def.type === 'choice'
          ? optionsText
              .split('\n')
              .map((o) => o.trim())
              .filter(Boolean)
          : [],
      // A number with units has its range on each unit.
      min_value: number && units.length === 0 ? (def.min_value ?? null) : null,
      max_value: number && units.length === 0 ? (def.max_value ?? null) : null,
    }
  })
}

/** What stops the fields being saved, in a line, or ''. */
export function fieldProblem(drafts: FieldDraft[]): string {
  for (const { def, optionsText } of drafts) {
    if (!def.label.trim()) return 'Every field needs a name.'
    if (def.type === 'choice' && !optionsText.trim()) return `${def.label}: give its choices.`
  }
  return ''
}
