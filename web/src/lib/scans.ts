import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'
import { api, type Schemas, unwrap } from '@/api/client'
import { usePollInterval } from '@/lib/live'

/**
 * Scans on a patient's record (requirements §9, D-0017): old prescriptions and
 * reports, photographed or uploaded. The file goes from the browser straight to
 * the file store, by a link the server signs.
 */

export type Scan = Schemas['ScanOut']
export type ScanField = Schemas['ScanFieldOut']
export type ScanKind = Scan['kind']

export const KIND_NAME: Record<ScanKind, string> = {
  prescription: 'Prescription',
  report: 'Test report',
  other: 'Other',
}

const TYPES: Record<string, string> = {
  jpg: 'image/jpeg',
  jpeg: 'image/jpeg',
  png: 'image/png',
  webp: 'image/webp',
  pdf: 'application/pdf',
}
export const ACCEPT = 'image/jpeg,image/png,image/webp,application/pdf'
const MAX_MB = 10

/** The file's type, from its name when the browser doesn't say. */
function typeOf(file: File): string {
  return file.type || TYPES[file.name.split('.').pop()?.toLowerCase() ?? ''] || ''
}

/** Why this file can't be added, or null when it can. */
export function fileProblem(file: File): string | null {
  if (!Object.values(TYPES).includes(typeOf(file))) {
    return 'Only photos (JPEG, PNG or WebP) and PDFs can be added.'
  }
  if (file.size > MAX_MB * 1024 * 1024) return `The file is larger than ${MAX_MB} MB.`
  return null
}

export const isOpenReading = (scan: Scan) =>
  scan.reading?.status === 'queued' || scan.reading?.status === 'running'

/** A patient's scans, the newest document first. */
export function useScans(patientId: number | undefined) {
  const slow = usePollInterval(10_000)
  return useQuery({
    queryKey: ['scans', patientId],
    queryFn: () =>
      unwrap(api.GET('/api/scans', { params: { query: { patient_id: patientId as number } } })),
    enabled: patientId !== undefined,
    // While one is being read, look again soon: the answer may come with no live update.
    refetchInterval: (query) => (query.state.data?.some(isOpenReading) ? 3000 : slow),
  })
}

export type NewScan = {
  file: File
  kind: ScanKind
  title: string
  documentDate: string
  visitId?: number
  /** The test this scan is the result of. */
  testUid?: string
}

/** Add a scan: announce it, send the file to the store, then confirm it arrived. */
export function useAddScan(patientId: number) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async (scan: NewScan) => {
      const announced = await unwrap(
        api.POST('/api/scans', {
          body: {
            patient_id: patientId,
            visit_id: scan.visitId ?? null,
            test_uid: scan.testUid ?? null,
            kind: scan.kind,
            title: scan.title,
            document_date: scan.documentDate || null,
            filename: scan.file.name,
            content_type: typeOf(scan.file),
            size: scan.file.size,
          },
        }),
      )
      // Not through `api`: this goes to the file store, with only the signed link.
      const sent = await fetch(announced.upload_url, {
        method: 'PUT',
        headers: announced.upload_headers,
        body: scan.file,
      }).catch(() => null)
      if (!sent?.ok) throw new Error("The file couldn't be uploaded. Check the connection and try again.")
      return unwrap(
        api.POST('/api/scans/{scan_id}/uploaded', {
          params: { path: { scan_id: announced.scan.id } },
        }),
      )
    },
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['scans', patientId] }),
    onError: (error) => toast.error(error.message),
  })
}

/** Changes to one scan. Each answers with the scan as it now is. */
export function useScanActions(scan: Scan) {
  const queryClient = useQueryClient()
  const path = { scan_id: scan.id }
  const key = ['scans', scan.patient_id]
  const options = {
    onSuccess: (updated: Scan) =>
      queryClient.setQueryData<Scan[]>(key, (scans) =>
        scans?.map((s) => (s.id === updated.id ? updated : s)),
      ),
    onError: (error: Error) => toast.error(error.message),
  }
  return {
    update: useMutation({
      mutationFn: (body: Schemas['ScanDetailsIn']) =>
        unwrap(api.PUT('/api/scans/{scan_id}', { params: { path }, body })),
      ...options,
      // The date decides the order.
      onSuccess: () => queryClient.invalidateQueries({ queryKey: key }),
    }),
    remove: useMutation({
      mutationFn: () => unwrap(api.DELETE('/api/scans/{scan_id}', { params: { path } })),
      onSuccess: () => queryClient.invalidateQueries({ queryKey: key }),
      onError: options.onError,
    }),
    readAgain: useMutation({
      mutationFn: () => unwrap(api.POST('/api/scans/{scan_id}/read', { params: { path } })),
      ...options,
    }),
    /** Confirm what was read, as it is or corrected. A doctor's. */
    confirm: useMutation({
      mutationFn: ({ fieldId, values }: { fieldId: number; values?: Record<string, string> }) =>
        unwrap(
          api.PUT('/api/scans/{scan_id}/fields/{field_id}', {
            params: { path: { ...path, field_id: fieldId } },
            body: { values: values ?? null },
          }),
        ),
      ...options,
      onSuccess: () => queryClient.invalidateQueries({ queryKey: key }),
    }),
    /** Reject what was read: it is deleted. A doctor's. */
    reject: useMutation({
      mutationFn: (fieldId: number) =>
        unwrap(
          api.DELETE('/api/scans/{scan_id}/fields/{field_id}', {
            params: { path: { ...path, field_id: fieldId } },
          }),
        ),
      ...options,
    }),
  }
}
