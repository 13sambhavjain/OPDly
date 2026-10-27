const KEY = 'opdly.tokens'
// Tokens last one session at most, so a day is long enough to keep a name.
const KEEP_MS = 24 * 60 * 60 * 1000

type Saved = Record<string, { name: string; savedAt: number }>

function read(): Saved {
  try {
    return JSON.parse(localStorage.getItem(KEY) ?? '{}') as Saved
  } catch {
    return {}
  }
}

/**
 * Remember the name typed for a token, on this phone only.
 *
 * The server never sends a patient's name to the status page, because the
 * link can be forwarded (requirements §1). The phone that filled in the form
 * already knows the name, so it can show it, which helps a parent who
 * registered several children tell their tokens apart.
 */
export function rememberTokenName(statusKey: string, name: string) {
  const now = Date.now()
  const kept = Object.fromEntries(
    Object.entries(read()).filter(([, entry]) => now - entry.savedAt < KEEP_MS),
  )
  kept[statusKey] = { name, savedAt: now }
  try {
    localStorage.setItem(KEY, JSON.stringify(kept))
  } catch {
    // Storage can be full or turned off; the page works without the name.
  }
}

/** The name this phone typed for a token, or null if it wasn't this phone. */
export function tokenName(statusKey: string): string | null {
  const entry = read()[statusKey]
  return entry && Date.now() - entry.savedAt < KEEP_MS ? entry.name : null
}
