import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useCallback, useEffect, useRef, useState } from 'react'
import { toast } from 'sonner'
import { api, type Schemas, unwrap } from '@/api/client'
import { screenId } from '@/lib/device'
import { SECTIONS } from '@/lib/handoffs'
import { useLiveConnected } from '@/lib/live'
import type { Content } from '@/lib/visit'

export type Claim = Schemas['ClaimOut']
export type SectionName = Claim['section']
type EditingOut = Schemas['EditingOut']

/** Which section each part of a visit belongs to. */
export const SECTION_OF: Record<keyof Content, SectionName> = {
  extra: 'details',
  symptoms: 'symptoms',
  symptoms_note: 'symptoms',
  notes: 'notes',
  medicines: 'medicines',
  medicines_note: 'medicines',
  precautions: 'precautions',
  precautions_note: 'precautions',
  procedures: 'procedures',
  procedures_note: 'procedures',
  tests: 'tests',
  tests_note: 'tests',
}

export function sectionLabel(section: SectionName): string {
  return SECTIONS.find((s) => s.value === section)?.label ?? section
}

// While typing, tell the server this often that the section is still in use. It
// must stay well under the server's ASKED_IDLE_SECONDS, or typing looks like stopping.
const RENEW_MS = 3000
const RENEW_WHEN_ASKED_MS = 1000
// Without a stream, check this often who is editing. With Redis away, there is nothing to see.
const POLL_WITHOUT_STREAM_MS = 5000
const POLL_WITHOUT_REDIS_MS = 60_000

/**
 * Who is editing which section of a visit, and asking for one (D-0016). Only a
 * courtesy: saving doesn't depend on it, and the merge still protects the record.
 */
export function useEditing(visitId: number) {
  const queryClient = useQueryClient()
  const [device] = useState(screenId)
  const connected = useLiveConnected()
  const path = { visit_id: visitId }

  const query = useQuery({
    queryKey: ['editing', visitId],
    queryFn: () => unwrap(api.GET('/api/editing/visits/{visit_id}', { params: { path } })),
    refetchInterval: (q) => {
      if (q.state.data?.available === false) return POLL_WITHOUT_REDIS_MS
      return connected ? false : POLL_WITHOUT_STREAM_MS
    },
  })
  const data = query.data
  const claims = data?.claims ?? []

  // Refs hold what the callbacks read later, without making them change.
  const latest = useRef(data)
  useEffect(() => {
    latest.current = data
  }, [data])
  const lastRenewed = useRef(new Map<SectionName, number>())
  const usedHere = useRef(false)

  const show = useCallback(
    async (call: Promise<{ data?: EditingOut; error?: unknown; response: Response }>) => {
      const answer = await unwrap(call).catch(() => null)
      if (answer) queryClient.setQueryData(['editing', visitId], answer)
    },
    [queryClient, visitId],
  )

  const claim = useCallback(
    (section: SectionName) => {
      usedHere.current = true
      return show(
        api.PUT('/api/editing/visits/{visit_id}/{section}', {
          params: { path: { visit_id: visitId, section } },
          body: { device },
        }),
      )
    },
    [device, show, visitId],
  )

  /** Someone typed here: claim the section, or say it is still in use. */
  const touch = useCallback(
    (section: SectionName) => {
      const state = latest.current
      if (state?.available === false) return
      const asked = state?.claims.some(
        (c) => c.section === section && c.device === device && c.asked_by,
      )
      const now = Date.now()
      const since = now - (lastRenewed.current.get(section) ?? 0)
      if (since < (asked ? RENEW_WHEN_ASKED_MS : RENEW_MS)) return
      lastRenewed.current.set(section, now)
      void claim(section)
    },
    [claim, device],
  )

  const answer = useCallback(
    (section: SectionName, action: 'ask' | 'pass' | 'keep') => {
      usedHere.current = true
      const params = { params: { path: { visit_id: visitId, section } }, body: { device } }
      // A section just passed over: typing here again has to claim it afresh.
      lastRenewed.current.delete(section)
      if (action === 'ask')
        return show(api.POST('/api/editing/visits/{visit_id}/{section}/ask', params))
      if (action === 'pass')
        return show(api.POST('/api/editing/visits/{visit_id}/{section}/pass', params))
      return show(api.POST('/api/editing/visits/{visit_id}/{section}/keep', params))
    },
    [device, show, visitId],
  )

  // A claim lapses by itself, with no event to say so, so look again when it should
  // have. For a section this device asked for, try to take it at that moment.
  const updatedAt = query.dataUpdatedAt
  useEffect(() => {
    const others = (data?.claims ?? []).filter((c) => c.device !== device)
    if (others.length === 0) return
    const askedHere = others.filter((c) => c.asked_by?.device === device)
    const seconds = others.map((c) =>
      c.asked_by?.device === device ? c.asked_by.passes_in : c.expires_in,
    )
    const wait = Math.max(Math.min(...seconds), 0.5) * 1000 + 100
    const timer = setTimeout(() => {
      if (askedHere.length > 0) askedHere.forEach((c) => void claim(c.section))
      else queryClient.invalidateQueries({ queryKey: ['editing', visitId] })
    }, wait)
    return () => clearTimeout(timer)
  }, [claim, data, device, queryClient, updatedAt, visitId])

  // Say what became of a section this device asked for.
  const before = useRef<Claim[]>([])
  useEffect(() => {
    const now = data?.claims ?? []
    for (const was of before.current) {
      if (was.asked_by?.device !== device) continue
      const found = now.find((c) => c.section === was.section)
      const label = sectionLabel(was.section)
      if (found?.device === device) toast.success(`${label} is yours now`)
      else if (!found) toast.info(`${label} is free now`)
      else if (found.asked_by?.device !== device) toast.info(`${was.name} is keeping ${label}`)
    }
    before.current = now
  }, [data, device])

  // Leaving gives up what this device held, at once. If the request never
  // arrives (the phone lost signal), the claims lapse by themselves.
  useEffect(() => {
    const leave = () => {
      if (!usedHere.current) return
      usedHere.current = false
      void api
        .DELETE('/api/editing/visits/{visit_id}', {
          params: { path: { visit_id: visitId }, query: { device } },
          keepalive: true,
        })
        .catch(() => undefined)
    }
    window.addEventListener('pagehide', leave)
    return () => {
      window.removeEventListener('pagehide', leave)
      leave()
    }
  }, [device, visitId])

  return {
    device,
    /** Someone else has this section. It is read-only here until they are done. */
    heldElsewhere: (section: SectionName) =>
      claims.find((c) => c.section === section && c.device !== device),
    /** This device has the section and someone is asking for it. */
    askedHere: (section: SectionName) =>
      claims.find((c) => c.section === section && c.device === device && c.asked_by),
    /** Everyone else editing this visit now. */
    otherEditors: [...new Set(claims.filter((c) => c.device !== device).map((c) => c.name))],
    touch,
    ask: (section: SectionName) => answer(section, 'ask'),
    passOver: (section: SectionName) => answer(section, 'pass'),
    keep: (section: SectionName) => answer(section, 'keep'),
  }
}

export type Editing = ReturnType<typeof useEditing>
