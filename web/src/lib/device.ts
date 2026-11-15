import { randomUUID } from '@/lib/random'

const KEY = 'opdly.device'

/**
 * A random ID kept on this phone. The backend uses it to spot the same person
 * joining twice; it identifies the device, not the person.
 */
export function deviceKey(): string {
  let key = localStorage.getItem(KEY)
  if (!key) {
    key = randomUUID()
    localStorage.setItem(KEY, key)
  }
  return key
}

const SCREEN_KEY = 'opdly.screen'
let screenInMemory: string | undefined

/**
 * A random ID for this open tab, which survives a reload. Two tabs on one computer
 * count as two screens when someone is editing a visit (D-0016).
 */
export function screenId(): string {
  try {
    let id = sessionStorage.getItem(SCREEN_KEY)
    if (!id) {
      id = randomUUID()
      sessionStorage.setItem(SCREEN_KEY, id)
    }
    return id
  } catch {
    // Storage can be turned off. Then a reload counts as a new screen.
    screenInMemory ??= randomUUID()
    return screenInMemory
  }
}
