import createClient, { type Middleware } from 'openapi-fetch'
import type { components, paths } from './schema'

/** Every request and response shape the backend declares, e.g. Schemas['TokenOut']. */
export type Schemas = components['schemas']

function readCookie(name: string): string | undefined {
  return document.cookie
    .split('; ')
    .find((cookie) => cookie.startsWith(`${name}=`))
    ?.split('=')[1]
}

// Django rejects writes that don't echo back the CSRF cookie in a header.
const csrfHeader: Middleware = {
  onRequest({ request }) {
    if (request.method !== 'GET') {
      const token = readCookie('csrftoken')
      if (token) request.headers.set('X-CSRFToken', token)
    }
    return request
  },
}

export const api = createClient<paths>({ baseUrl: '', credentials: 'same-origin' })
api.use(csrfHeader)

export class ApiError extends Error {
  status: number

  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

function messageOf(error: unknown, status: number): string {
  const detail = (error as { detail?: unknown } | undefined)?.detail
  if (typeof detail === 'string') return detail
  // Validation errors come as a list: [{ loc, msg }, ...]
  if (Array.isArray(detail) && detail.length > 0) {
    const first = detail[0] as { msg?: string }
    return (first.msg ?? 'Invalid input').replace(/^Value error, /, '')
  }
  if (status === 429) return 'Too many tries. Please wait a few minutes.'
  return `Something went wrong (${status}).`
}

/** Turn an api call's result into its data, or throw an ApiError with the server's message. */
export async function unwrap<T>(
  call: Promise<{ data?: T; error?: unknown; response: Response }>,
): Promise<T> {
  const { data, error, response } = await call
  if (!response.ok) throw new ApiError(response.status, messageOf(error, response.status))
  return data as T
}
