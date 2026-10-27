import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useCallback, useEffect, useRef, useState } from 'react'
import { toast } from 'sonner'
import { api, ApiError, type Schemas, unwrap } from '@/api/client'
import { formatDate } from '@/lib/format'

export type Visit = Schemas['VisitOut']
// The API marks lists with defaults as optional; the server always sends them.
export type Content = Required<Schemas['VisitContent']>
export type FieldDef = Schemas['FieldDef']
export type FieldValue = Schemas['FieldValue']
export type Values = Record<string, FieldValue>
export type VisitForm = Schemas['VisitFormOut']
export type PatientRecord = Schemas['PatientRecordOut']
export type Condition = Schemas['ConditionOut']
export type ConditionDef = Schemas['ConditionDef']
export type Symptom = Schemas['SymptomItem']
export type Medicine = Schemas['MedicineItem']
export type Order = Schemas['OrderItem']

export const newUid = () => crypto.randomUUID()

export function useVisit(visitId: number) {
  return useQuery({
    queryKey: ['visit', visitId],
    queryFn: () =>
      unwrap(api.GET('/api/visits/{visit_id}', { params: { path: { visit_id: visitId } } })),
  })
}

/** The clinic's fields and lists. They change rarely, so a minute-old copy is fine. */
export function useVisitForm() {
  return useQuery({
    queryKey: ['visit-form'],
    queryFn: () => unwrap(api.GET('/api/clinic/visit-form')),
    staleTime: 60_000,
  })
}

export function fullContent(content: Schemas['VisitContent']): Content {
  return {
    extra: {},
    symptoms: [],
    medicines: [],
    precautions: [],
    procedures: [],
    tests: [],
    ...content,
  }
}

/** Only the values of these fields. The server keeps values of fields the clinic removed. */
export function onlyFields(values: Values, fields: FieldDef[]): Values {
  const keys = new Set(fields.map((f) => f.key))
  return Object.fromEntries(Object.entries(values).filter(([key]) => keys.has(key)))
}

/**
 * What a save sends: values of the clinic's current visit fields, and rows that
 * have a name. Rows still without one stay on screen but aren't saved yet.
 */
function toSaved(content: Content, visitFields: FieldDef[]): Content {
  const named = <T extends { name: string }>(rows: T[]) => rows.filter((r) => r.name.trim())
  return {
    ...content,
    extra: onlyFields(content.extra, visitFields),
    symptoms: named(content.symptoms),
    medicines: named(content.medicines),
    precautions: named(content.precautions),
    procedures: named(content.procedures),
    tests: named(content.tests),
  }
}


export type SaveStatus =
  | { kind: 'saved' }
  | { kind: 'unsaved' }
  | { kind: 'saving' }
  /** A field on screen isn't valid yet, so nothing is sent until it's fixed. */
  | { kind: 'invalid'; message: string }
  /** The server refused the save. The next change tries again. */
  | { kind: 'error'; message: string }
  /** Another device saved this visit first. Saving stops until the page is reloaded. */
  | { kind: 'conflict'; message: string }

// Wait this long after the last keystroke before saving.
const SAVE_DELAY_MS = 1000

/**
 * The doctor's working copy of a visit, saved automatically while they type.
 *
 * `invalid` is a message about a field that can't be saved yet (or null).
 * `save()` sends any unsaved changes now and resolves to true once nothing is
 * left unsaved; use it before finishing the visit or leaving the page.
 */
export function useVisitDraft(visit: Visit, visitFields: FieldDef[], invalid: string | null) {
  const queryClient = useQueryClient()
  const serialize = (content: Content) => JSON.stringify(toSaved(content, visitFields))
  const [draft, setDraft] = useState(() => fullContent(visit.content))
  const [savedText, setSavedText] = useState(() => serialize(fullContent(visit.content)))
  const [saving, setSaving] = useState(false)
  const [failure, setFailure] = useState<SaveStatus | null>(null)

  // Refs hold values the save code reads later, without causing a re-render.
  const latest = useRef(draft)
  const savedRef = useRef(savedText)
  const version = useRef(visit.version)
  const stopped = useRef(false)
  const fields = useRef(visitFields)
  // Saves run one after another: each waits for the previous one to finish.
  const queue = useRef<Promise<boolean>>(Promise.resolve(true))

  const save = useCallback(() => {
    queue.current = queue.current.then(async () => {
      const content = toSaved(latest.current, fields.current)
      const text = JSON.stringify(content)
      if (text === savedRef.current) return true
      if (stopped.current) return false
      setSaving(true)
      try {
        const saved = await unwrap(
          api.PUT('/api/visits/{visit_id}', {
            params: { path: { visit_id: visit.id } },
            body: { ...content, version: version.current },
          }),
        )
        version.current = saved.version
        savedRef.current = text
        setSavedText(text)
        setFailure(null)
        queryClient.setQueryData(['visit', visit.id], saved)
        return true
      } catch (error) {
        const message = error instanceof Error ? error.message : 'Not saved.'
        if (error instanceof ApiError && error.status === 409) {
          stopped.current = true
          setFailure({ kind: 'conflict', message })
        } else {
          setFailure({ kind: 'error', message })
        }
        return false
      } finally {
        setSaving(false)
      }
    })
    return queue.current
  }, [queryClient, visit.id])

  const dirty = serialize(draft) !== savedText

  useEffect(() => {
    latest.current = draft
    fields.current = visitFields
    if (!dirty || invalid) return
    const timer = setTimeout(save, SAVE_DELAY_MS)
    // A new keystroke cancels the waiting save and starts the wait again.
    return () => clearTimeout(timer)
  }, [draft, dirty, invalid, save, visitFields])

  let status: SaveStatus
  if (failure?.kind === 'conflict') status = failure
  else if (invalid) status = { kind: 'invalid', message: invalid }
  else if (saving) status = { kind: 'saving' }
  else if (failure && dirty) status = failure
  else status = dirty ? { kind: 'unsaved' } : { kind: 'saved' }

  return { draft, setDraft, status, dirty: dirty || saving, save }
}

export function useFinishVisit(visitId: number) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: () =>
      unwrap(
        api.POST('/api/visits/{visit_id}/finish', { params: { path: { visit_id: visitId } } }),
      ),
    onSuccess: (data) => {
      queryClient.setQueryData(['visit', visitId], data)
      queryClient.invalidateQueries({ queryKey: ['queue'] })
    },
    onError: (error) => toast.error(error.message),
  })
}

/** Changes to the patient's history refetch the visit, which carries it. */
function usePatientMutation<TArgs>(visitId: number, fn: (args: TArgs) => Promise<unknown>) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: fn,
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['visit', visitId] }),
    onError: (error) => toast.error(error.message),
  })
}

export function usePatientHistory(visitId: number, patientId: number) {
  const path = { patient_id: patientId }
  return {
    saveExtra: usePatientMutation(visitId, (extra: Values) =>
      unwrap(api.PUT('/api/patients/{patient_id}/extra', { params: { path }, body: { extra } })),
    ),
    addCondition: usePatientMutation(visitId, (body: Schemas['ConditionIn']) =>
      unwrap(api.POST('/api/patients/{patient_id}/conditions', { params: { path }, body })),
    ),
    updateCondition: usePatientMutation(
      visitId,
      ({ id, ...body }: Schemas['ConditionUpdateIn'] & { id: number }) =>
        unwrap(
          api.PUT('/api/patients/{patient_id}/conditions/{condition_id}', {
            params: { path: { ...path, condition_id: id } },
            body,
          }),
        ),
    ),
    removeCondition: usePatientMutation(visitId, (id: number) =>
      unwrap(
        api.DELETE('/api/patients/{patient_id}/conditions/{condition_id}', {
          params: { path: { ...path, condition_id: id } },
        }),
      ),
    ),
    addFamilyHistory: usePatientMutation(visitId, (body: Schemas['FamilyHistoryIn']) =>
      unwrap(api.POST('/api/patients/{patient_id}/family-history', { params: { path }, body })),
    ),
    removeFamilyHistory: usePatientMutation(visitId, (id: number) =>
      unwrap(
        api.DELETE('/api/patients/{patient_id}/family-history/{entry_id}', {
          params: { path: { ...path, entry_id: id } },
        }),
      ),
    ),
  }
}

/** "14 w 2 d · due 24 Apr 2027" */
export function pregnancyText(pregnancy: NonNullable<Condition['pregnancy']>): string {
  return `${pregnancy.weeks} w ${pregnancy.days} d · due ${formatDate(pregnancy.due_date)}`
}

/** A stored value as text: "62.5 kg", "Yes", "18 Jul 2026". */
export function valueText(field: FieldDef, value: FieldValue | undefined): string {
  if (value === undefined || value === '') return ''
  if (field.type === 'yes_no') return value ? 'Yes' : 'No'
  if (field.type === 'date') return formatDate(String(value))
  return field.unit ? `${value} ${field.unit}` : String(value)
}

/** The condition's filled fields, e.g. { label: 'Allergic to', value: 'Penicillin' }. */
export function conditionDetails(condition: Condition, form: VisitForm) {
  const definition = form.conditions.find((c) => c.key === condition.key)
  return (definition?.fields ?? [])
    .filter((f) => condition.values[f.key] !== undefined)
    .map((f) => ({ label: f.label, value: valueText(f, condition.values[f.key]) }))
}
