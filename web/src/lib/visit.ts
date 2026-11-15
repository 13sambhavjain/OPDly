import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useCallback, useEffect, useRef, useState } from 'react'
import { toast } from 'sonner'
import { api, ApiError, type Schemas, unwrap } from '@/api/client'
import { formatDate } from '@/lib/format'
import { usePollInterval } from '@/lib/live'
import { randomUUID } from '@/lib/random'

export type Visit = Schemas['VisitOut']
// The API marks lists with defaults as optional; the server always sends them.
export type Content = Required<Schemas['VisitContent']>
export type FieldDef = Schemas['FieldDef']
export type FieldValue = Schemas['FieldValue']
export type Measurement = Schemas['Measurement']
export type Values = Record<string, FieldValue>
export type VisitForm = Schemas['VisitFormOut']
export type PatientRecord = Schemas['PatientRecordOut']
export type Condition = Schemas['ConditionOut']
export type ConditionDef = Schemas['ConditionDef']
export type Symptom = Schemas['SymptomItem']
export type Medicine = Schemas['MedicineItem']
export type Order = Schemas['OrderItem']
export type ProcedureItem = Schemas['ProcedureItem']

export const newUid = () => randomUUID()

export function useVisit(visitId: number) {
  return useQuery({
    queryKey: ['visit', visitId],
    queryFn: () =>
      unwrap(api.GET('/api/visits/{visit_id}', { params: { path: { visit_id: visitId } } })),
    // Picks up what another device wrote; useVisitDraft merges it in. A live update
    // usually says so first; this is for when none arrives (D-0016).
    refetchInterval: usePollInterval(REFRESH_MS),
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

/** Discard a visit that isn't finished (D-0011). Its token goes back to "missed". */
export function useDiscardVisit(visitId: number) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: () =>
      unwrap(api.DELETE('/api/visits/{visit_id}', { params: { path: { visit_id: visitId } } })),
    onSuccess: () => {
      queryClient.removeQueries({ queryKey: ['visit', visitId] })
      queryClient.invalidateQueries({ queryKey: ['queue'] })
    },
    onError: (error) => toast.error(error.message),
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

/** True when nothing at all is written in the visit. */
export function isEmpty(content: Content): boolean {
  const rows = [
    content.symptoms,
    content.medicines,
    content.precautions,
    content.procedures,
    content.tests,
  ]
  const notes = [
    content.notes,
    content.symptoms_note,
    content.medicines_note,
    content.precautions_note,
    content.procedures_note,
    content.tests_note,
  ]
  return (
    Object.keys(content.extra).length === 0 &&
    rows.every((r) => r.length === 0) &&
    notes.every((n) => !n.trim())
  )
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
  /** Both devices changed the same part, or the visit was finished elsewhere. Saving stops. */
  | { kind: 'conflict'; message: string }

// Wait this long after the last keystroke before saving.
const SAVE_DELAY_MS = 1000
// Without live updates, check for changes made on another device this often.
const REFRESH_MS = 10_000

/** JSON with object keys sorted, so equal content always gives equal text. */
function canonical(value: unknown): string {
  return JSON.stringify(value, (_key, v) =>
    v && typeof v === 'object' && !Array.isArray(v)
      ? Object.fromEntries(Object.entries(v).sort(([a], [b]) => a.localeCompare(b)))
      : v,
  )
}
const same = (a: unknown, b: unknown) => canonical(a) === canonical(b)

/** The parts of a visit that merge separately, named as the screen names them. */
const PARTS: { keys: (keyof Content)[]; label: string }[] = [
  { keys: ['symptoms', 'symptoms_note'], label: 'Symptoms' },
  { keys: ['notes'], label: 'Analysis and notes' },
  { keys: ['medicines', 'medicines_note'], label: 'Medicines' },
  { keys: ['precautions', 'precautions_note'], label: 'Precautions' },
  { keys: ['procedures', 'procedures_note'], label: 'Procedures' },
  { keys: ['tests', 'tests_note'], label: 'Tests' },
]

type Merge = {
  /** Puts the other device's changes into a draft. */
  apply: (draft: Content) => Content
  /** Parts both devices changed differently. */
  clashes: string[]
}

/**
 * A three-way merge (D-0009). Both copies started from the same version:
 * `sent` is it as this device sent it, `server` as the server returned it.
 * A part (each section, and each visit field) that only the other device
 * changed is taken from `theirs`. One that only this device changed is kept.
 */
function mergeVisit(
  mine: Content,
  sent: Content,
  theirs: Content,
  server: Content,
  visitFields: FieldDef[],
): Merge {
  const taken: (keyof Content)[] = []
  const takenFields: string[] = []
  const clashes = new Set<string>()
  const decide = (m: unknown, base: unknown, t: unknown, serverBase: unknown) => {
    if (same(t, serverBase)) return 'keep'
    return same(m, base) || same(m, t) ? 'take' : 'clash'
  }
  for (const part of PARTS) {
    for (const key of part.keys) {
      const choice = decide(mine[key], sent[key], theirs[key], server[key])
      if (choice === 'take') taken.push(key)
      if (choice === 'clash') clashes.add(part.label)
    }
  }
  for (const key of new Set([...Object.keys(theirs.extra), ...Object.keys(server.extra)])) {
    const choice = decide(mine.extra[key], sent.extra[key], theirs.extra[key], server.extra[key])
    if (choice === 'take') takenFields.push(key)
    if (choice === 'clash') clashes.add(visitFields.find((f) => f.key === key)?.label ?? key)
  }
  return {
    clashes: [...clashes],
    apply: (draft) => {
      const next: Content = { ...draft, extra: { ...draft.extra } }
      for (const key of taken) (next as Record<string, unknown>)[key] = theirs[key]
      for (const key of takenFields) {
        if (theirs.extra[key] === undefined) delete next.extra[key]
        else next.extra[key] = theirs.extra[key]
      }
      return next
    },
  }
}

/**
 * The working copy of a visit, saved automatically while someone types.
 *
 * `invalid` is a message about a field that can't be saved yet (or null).
 * `save()` sends any unsaved changes now and resolves to true once nothing is
 * left unsaved; use it before finishing the visit or leaving the page.
 *
 * When another device saved in between, its changes are merged in part by
 * part, and the save is tried again (D-0009).
 */
export function useVisitDraft(visit: Visit, visitFields: FieldDef[], invalid: string | null) {
  const queryClient = useQueryClient()
  const serialize = (content: Content) => canonical(toSaved(content, visitFields))
  const [draft, setDraft] = useState(() => fullContent(visit.content))
  const [savedText, setSavedText] = useState(() => serialize(fullContent(visit.content)))
  const [saving, setSaving] = useState(false)
  const [failure, setFailure] = useState<SaveStatus | null>(null)

  // Refs hold values the save code reads later, without causing a re-render.
  const latest = useRef(draft)
  const fields = useRef(visitFields)
  const version = useRef(visit.version)
  // The version both devices last agreed on: as this device sent it, and as
  // the server returned it.
  const sent = useRef(toSaved(fullContent(visit.content), visitFields))
  const server = useRef(fullContent(visit.content))
  const stopped = useRef(false)
  // Saves and merges run one after another: each waits for the previous one.
  const queue = useRef<Promise<boolean>>(Promise.resolve(true))

  const stop = useCallback((message: string) => {
    stopped.current = true
    setFailure({ kind: 'conflict', message })
  }, [])

  /** Take in a newer version saved elsewhere. False when saving has to stop. */
  const absorb = useCallback(
    (remote: Visit): boolean => {
      if (stopped.current) return false
      if (remote.version <= version.current) return true
      if (remote.status !== 'in_progress') {
        stop('This visit was finished on another device.')
        return false
      }
      const theirs = fullContent(remote.content)
      const mine = toSaved(latest.current, fields.current)
      const merge = mergeVisit(mine, sent.current, theirs, server.current, fields.current)
      if (merge.clashes.length > 0) {
        stop(
          `${merge.clashes.join(', ')} changed on another device as well. ` +
            'Reload to see the latest.',
        )
        return false
      }
      version.current = remote.version
      server.current = theirs
      sent.current = toSaved(theirs, fields.current)
      const text = canonical(sent.current)
      setSavedText(text)
      latest.current = merge.apply(latest.current)
      setDraft(merge.apply)
      queryClient.setQueryData(['visit', visit.id], remote)
      return true
    },
    [queryClient, stop, visit.id],
  )

  const save = useCallback(() => {
    queue.current = queue.current.then(async () => {
      // A save that lost to another device merges and tries again, a few times at most.
      for (let attempt = 0; attempt < 3; attempt++) {
        if (stopped.current) return false
        const content = toSaved(latest.current, fields.current)
        if (same(content, sent.current)) return true
        setSaving(true)
        try {
          const saved = await unwrap(
            api.PUT('/api/visits/{visit_id}', {
              params: { path: { visit_id: visit.id } },
              body: { ...content, version: version.current },
            }),
          )
          version.current = saved.version
          sent.current = content
          server.current = fullContent(saved.content)
          setSavedText(canonical(content))
          setFailure(null)
          queryClient.setQueryData(['visit', visit.id], saved)
          return true
        } catch (error) {
          const message = error instanceof Error ? error.message : 'Not saved.'
          if (!(error instanceof ApiError && error.status === 409)) {
            setFailure({ kind: 'error', message })
            return false
          }
          // Someone else saved first, or finished the visit: fetch it and merge.
          const remote = await unwrap(
            api.GET('/api/visits/{visit_id}', { params: { path: { visit_id: visit.id } } }),
          ).catch(() => null)
          if (!remote || !absorb(remote)) {
            if (!stopped.current) stop(message)
            return false
          }
        } finally {
          setSaving(false)
        }
      }
      return false
    })
    return queue.current
  }, [absorb, queryClient, stop, visit.id])

  // The visit is refetched when another device saves it (useVisit). A newer version
  // is merged in, after any save already under way.
  useEffect(() => {
    if (visit.version > version.current) {
      queue.current = queue.current.then(() => absorb(visit))
    }
  }, [absorb, visit])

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

  /** Stop saving for good, e.g. once the visit is discarded. */
  const halt = useCallback(() => {
    stopped.current = true
  }, [])

  return { draft, setDraft, status, dirty: dirty || saving, save, halt }
}

/** Finish the visit, sending the patient to the nurses or straight home (requirements §6). */
export function useFinishVisit(visitId: number) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (body: Schemas['FinishIn']) =>
      unwrap(
        api.POST('/api/visits/{visit_id}/finish', {
          params: { path: { visit_id: visitId } },
          body,
        }),
      ),
    onSuccess: (data) => {
      queryClient.setQueryData(['visit', visitId], data)
      queryClient.invalidateQueries({ queryKey: ['queue'] })
      queryClient.invalidateQueries({ queryKey: ['handoffs'] })
    },
    onError: (error) => toast.error(error.message),
  })
}

/** Reopen a visit finished today, e.g. when the patient is back with a report (D-0014). */
export function useReopenVisit(visitId: number) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: () =>
      unwrap(
        api.POST('/api/visits/{visit_id}/reopen', { params: { path: { visit_id: visitId } } }),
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
    deleteCondition: usePatientMutation(visitId, (id: number) =>
      unwrap(
        api.DELETE('/api/patients/{patient_id}/conditions/{condition_id}', {
          params: { path: { ...path, condition_id: id } },
        }),
      ),
    ),
    addFamilyHistory: usePatientMutation(visitId, (body: Schemas['FamilyHistoryIn']) =>
      unwrap(api.POST('/api/patients/{patient_id}/family-history', { params: { path }, body })),
    ),
    deleteFamilyHistory: usePatientMutation(visitId, (id: number) =>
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

const UNITS_KEY = 'opdly.units'

function rememberedUnits(): Record<string, string> {
  try {
    return JSON.parse(localStorage.getItem(UNITS_KEY) ?? '{}') as Record<string, string>
  } catch {
    return {}
  }
}

/**
 * The unit a new value starts in: the one last picked for this field on this
 * device, or else the clinic's default (the field's first unit).
 */
export function startingUnit(field: FieldDef): string {
  const units = (field.units ?? []).map((u) => u.unit)
  const last = rememberedUnits()[field.key]
  return last && units.includes(last) ? last : (units[0] ?? '')
}

export function rememberUnit(field: FieldDef, unit: string) {
  try {
    localStorage.setItem(UNITS_KEY, JSON.stringify({ ...rememberedUnits(), [field.key]: unit }))
  } catch {
    // Storage can be full or turned off; the default unit is used instead.
  }
}

export function isMeasurement(value: FieldValue | undefined): value is Measurement {
  return typeof value === 'object' && value !== null
}

/** A value stored without its field definition, e.g. of a field the clinic removed. */
export function plainValueText(value: FieldValue): string {
  return isMeasurement(value) ? `${value.value} ${value.unit}` : String(value)
}

/** A stored value as text: "62.5 kg", "38.2 °C", "Yes", "18 Jul 2026", "130/85 mmHg". */
export function valueText(field: FieldDef, value: FieldValue | undefined): string {
  if (value === undefined || value === '') return ''
  if (isMeasurement(value)) return plainValueText(value)
  if (field.type === 'yes_no') return value ? 'Yes' : 'No'
  if (field.type === 'date') return formatDate(String(value))
  const unit = field.units?.[0]?.unit
  return unit ? `${value} ${unit}` : String(value)
}

/** The condition's filled fields, e.g. { label: 'Allergic to', value: 'Penicillin' }. */
export function conditionDetails(condition: Condition, form: VisitForm) {
  const definition = form.conditions.find((c) => c.key === condition.key)
  return (definition?.fields ?? [])
    .filter((f) => condition.values[f.key] !== undefined)
    .map((f) => ({ label: f.label, value: valueText(f, condition.values[f.key]) }))
}
