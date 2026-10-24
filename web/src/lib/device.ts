const KEY = 'opdly.device'

/**
 * A random ID kept on this phone. The backend uses it to spot the same person
 * joining twice; it identifies the device, not the person.
 */
export function deviceKey(): string {
  let key = localStorage.getItem(KEY)
  if (!key) {
    key = crypto.randomUUID()
    localStorage.setItem(KEY, key)
  }
  return key
}
