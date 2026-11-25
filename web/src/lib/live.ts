import { type QueryClient, useQueryClient } from '@tanstack/react-query'
import { useEffect, useSyncExternalStore } from 'react'
import type { Visit } from '@/lib/visit'

/**
 * Live updates (D-0016). The server sends a short event when something changes,
 * over a stream the browser keeps open (server-sent events, the EventSource API).
 * An event only says what changed, and the screen refetches it through the API.
 *
 * Screens still check on a timer, because some changes have no event: OPD hours
 * opening, a session ending, an edit in the admin panel. That timer is slow while
 * the stream is open, and as fast as it was before while it isn't.
 */

type LiveEvent =
  | { type: 'queue' }
  | { type: 'handoffs' }
  | { type: 'visit'; id: number; version: number | null }
  | { type: 'patient' }
  | { type: 'editing'; visit_id: number }
  | { type: 'settings' }
  | { type: 'scans'; patient_id: number }
  | { type: 'job'; id: number }

const SLOW_POLL_MS = 60_000
// After the server refused a stream (say, Redis is away), try again this much later.
const RETRY_MS = 30_000
// Events close together cause one refetch.
const GATHER_MS = 150

// Whether a stream is open. It lives outside React because any screen may ask, and
// useSyncExternalStore re-renders those screens when it changes.
let connected = false
const listeners = new Set<() => void>()

function setConnected(value: boolean) {
  if (connected === value) return
  connected = value
  listeners.forEach((listener) => listener())
}

function subscribe(listener: () => void) {
  listeners.add(listener)
  return () => listeners.delete(listener)
}

export function useLiveConnected(): boolean {
  return useSyncExternalStore(subscribe, () => connected)
}

/** How often a query checks by itself: rarely while live updates arrive. */
export function usePollInterval(withoutStream: number): number {
  return useLiveConnected() ? SLOW_POLL_MS : withoutStream
}

/**
 * Keep a stream open, and return how to close it. The browser reconnects by
 * itself when a stream ends; when the server refuses one, it gives up, so this
 * tries again later. A hidden tab closes its stream, which also keeps several
 * tabs within the browser's limit of six connections to a server.
 */
function openStream(url: string, onOpen: () => void, onEvent: (event: LiveEvent) => void) {
  let source: EventSource | null = null
  let retry: ReturnType<typeof setTimeout> | undefined

  function connect() {
    if (document.hidden || source) return
    source = new EventSource(url)
    source.onopen = () => {
      setConnected(true)
      onOpen()
    }
    source.onmessage = (message) => onEvent(JSON.parse(message.data) as LiveEvent)
    source.onerror = () => {
      setConnected(false)
      if (source?.readyState === EventSource.CLOSED) {
        source = null
        retry = setTimeout(connect, RETRY_MS)
      }
    }
  }

  function disconnect() {
    clearTimeout(retry)
    source?.close()
    source = null
    setConnected(false)
  }

  const onVisibility = () => (document.hidden ? disconnect() : connect())
  document.addEventListener('visibilitychange', onVisibility)
  connect()
  return () => {
    document.removeEventListener('visibilitychange', onVisibility)
    disconnect()
  }
}

/** Gathers events for a moment, then refetches what they name, once each. */
function refresher(queryClient: QueryClient) {
  const groups = new Set<string>()
  const visits = new Map<number, number | null>()
  const editing = new Set<number>()
  // Query keys named by an ID, such as one patient's scans or one job.
  const keyed = new Map<string, [string, number]>()
  let timer: ReturnType<typeof setTimeout> | undefined

  function flush() {
    timer = undefined
    for (const group of groups) queryClient.invalidateQueries({ queryKey: [group] })
    groups.clear()
    for (const [id, version] of visits) {
      // A visit already at this version (this device saved it) has nothing to fetch.
      const shown = queryClient.getQueryData<Visit>(['visit', id])
      if (version === null || !shown || shown.version < version) {
        queryClient.invalidateQueries({ queryKey: ['visit', id] })
      }
    }
    visits.clear()
    for (const id of editing) queryClient.invalidateQueries({ queryKey: ['editing', id] })
    editing.clear()
    for (const queryKey of keyed.values()) queryClient.invalidateQueries({ queryKey })
    keyed.clear()
  }

  function gather(event: LiveEvent) {
    // A change may have added to the activity log (D-0018). A visit's autosave
    // (an event with a version) never does, so it doesn't refetch the log.
    const saved = event.type === 'visit' && event.version !== null
    if (!saved && event.type !== 'editing' && event.type !== 'job') groups.add('activity')
    switch (event.type) {
      case 'queue':
      case 'handoffs':
        groups.add(event.type)
        break
      case 'visit': {
        const other = visits.get(event.id)
        // Null asks for a refetch whatever the version, so it wins.
        const known = other === null || event.version === null
        visits.set(event.id, known ? null : Math.max(other ?? 0, event.version as number))
        break
      }
      case 'patient':
        for (const group of ['queue', 'handoffs', 'visit', 'patients']) groups.add(group)
        break
      case 'editing':
        editing.add(event.visit_id)
        break
      case 'scans':
        keyed.set(`scans-${event.patient_id}`, ['scans', event.patient_id])
        break
      case 'job':
        keyed.set(`job-${event.id}`, ['job', event.id])
        break
      case 'settings':
        // Permissions and prices reach most screens.
        queryClient.invalidateQueries()
        return
    }
    timer ??= setTimeout(flush, GATHER_MS)
  }

  return {
    gather,
    /** What may have changed while no stream was open. */
    catchUp() {
      for (const group of ['queue', 'handoffs', 'visit', 'editing', 'scans', 'job']) {
        groups.add(group)
      }
      timer ??= setTimeout(flush, GATHER_MS)
    },
    stop: () => clearTimeout(timer),
  }
}

/** Keeps every staff screen up to date while someone is logged in. */
export function useStaffLive(enabled: boolean) {
  const queryClient = useQueryClient()
  useEffect(() => {
    if (!enabled) return
    const refresh = refresher(queryClient)
    const close = openStream('/api/events', refresh.catchUp, refresh.gather)
    return () => {
      close()
      refresh.stop()
    }
  }, [enabled, queryClient])
}

/** Keeps a patient's status page up to date while the token can still change. */
export function useTokenLive(statusKey: string, enabled: boolean) {
  const queryClient = useQueryClient()
  useEffect(() => {
    if (!enabled) return
    const refetch = () => queryClient.invalidateQueries({ queryKey: ['public-token', statusKey] })
    return openStream(`/api/public/tokens/${encodeURIComponent(statusKey)}/events`, refetch, refetch)
  }, [enabled, queryClient, statusKey])
}
