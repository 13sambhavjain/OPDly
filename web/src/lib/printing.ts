import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'
import { api, type Schemas, unwrap } from '@/api/client'

export type PrintSettings = Schemas['PrintSettingsOut']
export type PrintDetails = Schemas['PrintDetailsOut']

/** The patient's copy leaves out what the clinic hides from it; the full record has it all. */
export type PrintKind = 'patient_copy' | 'full_record'
export type Earlier = 'none' | 'last' | 'last_3' | 'all'
/** The doctor's choice on finishing: no copy, or this visit with some earlier ones. */
export type CopyChoice = 'none' | 'this' | 'last' | 'last_3' | 'all'

export interface PrintOptions {
  kind: PrintKind
  earlier: Earlier
  prescription: boolean
  receipt: boolean
}

export const EARLIER_CHOICES: { value: Earlier; label: string }[] = [
  { value: 'none', label: 'This visit only' },
  { value: 'last', label: 'With the last visit' },
  { value: 'last_3', label: 'With the last 3 visits' },
  { value: 'all', label: 'With every earlier visit' },
]

export const COPY_CHOICES: { value: CopyChoice; label: string }[] = [
  { value: 'this', label: 'This visit' },
  { value: 'last', label: 'With the last visit' },
  { value: 'last_3', label: 'With the last 3 visits' },
  { value: 'all', label: 'With every earlier visit' },
  { value: 'none', label: 'No copy' },
]

export function copyLabel(choice: string): string {
  return COPY_CHOICES.find((c) => c.value === choice)?.label ?? ''
}

/** Whether the doctor asked for a copy ('' is a visit finished before choosing was asked). */
export function wantsCopy(choice: string): choice is Exclude<CopyChoice, 'none'> {
  return choice !== '' && choice !== 'none'
}

/** The print options for the doctor's choice: the patient's copy with those earlier visits. */
export function optionsFor(choice: string): PrintOptions {
  const earlier: Earlier =
    choice === 'last' || choice === 'last_3' || choice === 'all' ? choice : 'none'
  return { kind: 'patient_copy', earlier, prescription: true, receipt: false }
}

/**
 * The PDF's address. The browser opens it with the session cookie like any
 * other request, so the link works only for staff who are logged in.
 */
export function printUrl(visitId: number, options: PrintOptions, download = false): string {
  const query = new URLSearchParams({
    kind: options.kind,
    earlier: options.earlier,
    prescription: String(options.prescription),
    receipt: String(options.receipt),
  })
  if (download) query.set('download', 'true')
  return `/api/printing/visits/${visitId}?${query}`
}

const COPY_KEY = 'opdly.patientCopy'

/** The copy last chosen when finishing on this device, so the doctor's habit is the default. */
export function rememberedCopy(): CopyChoice {
  try {
    const saved = localStorage.getItem(COPY_KEY)
    return COPY_CHOICES.some((c) => c.value === saved) ? (saved as CopyChoice) : 'this'
  } catch {
    return 'this'
  }
}

export function rememberCopy(choice: CopyChoice) {
  try {
    localStorage.setItem(COPY_KEY, choice)
  } catch {
    // Storage can be full or turned off; "This visit" is the default instead.
  }
}

/** The letterhead, the footer, and what the patient's copy shows (requirements §8). */
export function usePrintSettings() {
  return useQuery({
    queryKey: ['print-settings'],
    queryFn: () => unwrap(api.GET('/api/clinic/printing')),
  })
}

export function useSavePrintSettings() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (body: Schemas['PrintSettingsIn']) =>
      unwrap(api.PUT('/api/clinic/printing', { body })),
    onSuccess: (data) => {
      queryClient.setQueryData(['print-settings'], data)
      toast.success('Saved')
    },
    onError: (error) => toast.error(error.message),
  })
}

/** The logged-in doctor's name, qualifications and registration number on prints. */
export function usePrintDetails(enabled: boolean) {
  return useQuery({
    queryKey: ['print-details'],
    queryFn: () => unwrap(api.GET('/api/auth/me/print-details')),
    enabled,
  })
}

export function useSavePrintDetails() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (body: Schemas['PrintDetailsIn']) =>
      unwrap(api.PUT('/api/auth/me/print-details', { body })),
    onSuccess: (data) => {
      queryClient.setQueryData(['print-details'], data)
      toast.success('Saved')
    },
    onError: (error) => toast.error(error.message),
  })
}
