import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'
import { api, type Schemas, unwrap } from '@/api/client'
import { formatDate } from '@/lib/format'
import { useLiveConnected } from '@/lib/live'
import { type Content, newUid } from '@/lib/visit'

/**
 * Automatic help (D-0004, D-0017): "fill from text" in a visit, and what is read
 * from a scan. Both come from the extraction service as suggestions, each a
 * section of the visit with that section's values as text. Nothing is written
 * anywhere until someone accepts a suggestion.
 */

export type Job = Schemas['JobOut']
export type Suggestion = Schemas['JobSuggestionOut']
export type SuggestionSection = Suggestion['section']
export type AssistSwitch = Schemas['AssistSwitchOut']

export const SECTION_NAME: Record<SuggestionSection, string> = {
  symptoms: 'Symptom',
  notes: 'Note',
  medicines: 'Medicine',
  precautions: 'Precaution',
  procedures: 'Procedure',
  tests: 'Test',
  date: 'Date',
  results: 'Result',
}

/** What each value of a suggestion is called on screen. */
export function valueLabel(section: SuggestionSection, key: string): string {
  if (key === 'duration') return section === 'symptoms' ? 'Since' : 'For how long'
  if (key === 'text') return section === 'results' ? 'Result' : 'Text'
  return (
    { name: 'Name', dose: 'Dose', frequency: 'How often', timing: 'When', note: 'Note', date: 'Date' }[
      key
    ] ?? key
  )
}

/** A suggestion in one line: "Paracetamol 500 mg — 1 tab · Twice a day · 3 days". */
export function suggestionText(section: SuggestionSection, values: Record<string, string>): string {
  const v = (key: string) => values[key] ?? ''
  switch (section) {
    case 'symptoms':
      return v('duration') ? `${v('name')} (${v('duration')})` : v('name')
    case 'medicines': {
      const how = [v('dose'), v('frequency'), v('timing'), v('duration')].filter(Boolean).join(' · ')
      return [v('name'), how && ` — ${how}`, v('note') && `. ${v('note')}`].filter(Boolean).join('')
    }
    case 'notes':
      return v('text')
    case 'date':
      return v('date') ? formatDate(`${v('date')}T00:00:00`) : ''
    case 'results':
      return `${v('name')}: ${v('text')}`
    default:
      return v('note') ? `${v('name')}. ${v('note')}` : v('name')
  }
}

const sameName = (a: string, b: string) => a.trim().toLowerCase() === b.trim().toLowerCase()

/**
 * The visit with this suggestion added, or null when it is already there (a row
 * with that name, or the note's text). `instructions` is the list item's own
 * note, such as fasting for a test, used when the suggestion has none.
 */
export function withSuggestion(
  content: Content,
  suggestion: Suggestion,
  instructions = '',
): Content | null {
  const v = suggestion.values
  const has = (rows: { name: string }[]) => rows.some((row) => sameName(row.name, v.name ?? ''))
  const uid = newUid()
  switch (suggestion.section) {
    case 'symptoms':
      if (has(content.symptoms)) return null
      return {
        ...content,
        symptoms: [...content.symptoms, { uid, name: v.name, duration: v.duration ?? '' }],
      }
    case 'notes': {
      const text = (v.text ?? '').trim()
      if (!text || content.notes.includes(text)) return null
      return { ...content, notes: [content.notes.trim(), text].filter(Boolean).join('\n') }
    }
    case 'medicines':
      if (has(content.medicines)) return null
      return {
        ...content,
        medicines: [
          ...content.medicines,
          {
            uid,
            name: v.name,
            drug_id: suggestion.list_id,
            dose: v.dose ?? '',
            frequency: v.frequency ?? '',
            timing: v.timing ?? '',
            duration: v.duration ?? '',
            note: v.note ?? '',
          },
        ],
      }
    case 'precautions':
      if (has(content.precautions)) return null
      return { ...content, precautions: [...content.precautions, { uid, name: v.name, note: '' }] }
    case 'procedures':
      if (has(content.procedures)) return null
      return {
        ...content,
        procedures: [
          ...content.procedures,
          { uid, name: v.name, procedure_id: suggestion.list_id, note: v.note || instructions },
        ],
      }
    case 'tests':
      if (has(content.tests)) return null
      return {
        ...content,
        tests: [
          ...content.tests,
          { uid, name: v.name, lab_test_id: suggestion.list_id, note: v.note || instructions },
        ],
      }
    default:
      // A date or a result belongs to a scan, not to a visit.
      return null
  }
}

/** Ask for suggestions from text typed or dictated in a visit. The answer is a job. */
export function useFillFromText(visitId: number) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (text: string) =>
      unwrap(api.POST('/api/assist/fill', { body: { visit_id: visitId, text } })),
    onSuccess: (job) => queryClient.setQueryData(['job', job.id], job),
    onError: (error) => toast.error(error.message),
  })
}

const isOpen = (job: Job | undefined) => job?.status === 'queued' || job?.status === 'running'

/**
 * A job, until it is answered. A live update says when; this also checks by
 * itself, often when there is no live connection.
 */
export function useJob(jobId: number | undefined) {
  const connected = useLiveConnected()
  return useQuery({
    queryKey: ['job', jobId],
    queryFn: () =>
      unwrap(api.GET('/api/assist/jobs/{job_id}', { params: { path: { job_id: jobId as number } } })),
    enabled: jobId !== undefined,
    refetchInterval: (query) => (isOpen(query.state.data) ? (connected ? 5000 : 1500) : false),
  })
}

export function useAssistSettings() {
  return useQuery({
    queryKey: ['assist-settings'],
    queryFn: () => unwrap(api.GET('/api/clinic/assist')),
  })
}

export function useSaveAssistSettings() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (switches: Partial<Record<AssistSwitch['switch'], boolean>>) =>
      unwrap(api.PUT('/api/clinic/assist', { body: { switches } })),
    onSuccess: (data) => {
      queryClient.setQueryData(['assist-settings'], data)
      // The visit screen shows or hides "fill from text" by this.
      queryClient.invalidateQueries({ queryKey: ['visit-form'] })
      toast.success('Saved')
    },
    onError: (error) => toast.error(error.message),
  })
}
