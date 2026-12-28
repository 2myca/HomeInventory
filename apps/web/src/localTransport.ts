/** Shared same-origin local transport validation for v1 and candidate v2. */
import { computed, ref } from 'vue'
import type { components as Auth } from './generated/local-auth'
import type { components as Inventory } from './generated/local-inventory'

const writesInFlight = ref(0)
/** True while a change is on its way to the server or its answer is being read. */
export const writeInFlight = computed(() => writesInFlight.value > 0)

type Call = (path: string, ...options: unknown[]) => Promise<unknown>
const writeMethods = ['POST', 'PUT', 'PATCH', 'DELETE'] as const

/** Count the writes of a generated client. Its calls settle only after they have
 * read the response body, so a write counts until its receipt is in hand, not
 * just until the headers arrive. Requests, results and errors are unchanged. */
export function trackWrites<Client extends Record<typeof writeMethods[number], unknown>>(client: Client): Client {
  const tracked = { ...client }
  for (const method of writeMethods) {
    const send = client[method] as Call
    const counted: Call = async (path, ...options) => {
      // Every page opened records a recent view. Losing one is harmless, so they do not count.
      if (path.endsWith('/recent-views')) return send(path, ...options)
      ++writesInFlight.value
      try { return await send(path, ...options) }
      finally { --writesInFlight.value }
    }
    tracked[method] = counted as Client[typeof method]
  }
  return tracked
}

export type LocalProblem = Inventory['schemas']['Problem'] | Auth['schemas']['Error']

export class LocalApiError extends Error {
  constructor(
    readonly status: number,
    readonly problem: LocalProblem | undefined,
    readonly retryAfter: string | null,
  ) {
    // Stable, non-sensitive message; do not display arbitrary server input.
    super(status === 401 ? 'Sign in required.'
      : status === 412 ? 'Inventory changed. Refresh and reconcile before saving.'
      : status === 429 ? 'Too many sign-in attempts. Try again later.'
      : status === 503 ? 'Comb is temporarily unavailable.'
      : status === 409 ? 'This request conflicts with current inventory or session state.'
      : 'Comb could not complete the request.')
    this.name = 'LocalApiError'
  }
}

export function requireSuccess<T>(result: { data?: T; error?: LocalProblem; response: Response }): T {
  if (!result.response.ok || result.data === undefined) {
    throw new LocalApiError(result.response.status, result.error, result.response.headers.get('Retry-After'))
  }
  return result.data
}

export function requireLogout(result: { error?: LocalProblem; response: Response }) {
  if (result.response.status !== 204) {
    throw new LocalApiError(result.response.status, result.error, result.response.headers.get('Retry-After'))
  }
}

export function versionHeader(version: number) {
  if (!Number.isInteger(version) || version < 1 || version > 2147483647) {
    throw new RangeError('A current positive resource version is required.')
  }
  return `"${version}"`
}

export function actionKey(key: string) {
  if (!key.trim() || !/^[\x20-\x2b\x2d-\x7e]{1,64}$/.test(key)) {
    throw new RangeError('A stable action key is required.')
  }
  return key
}

/** Create once per logical action, retain with original payload/version for a retry.
 * Do not generate a replacement key when the outcome is uncertain.
 */
export function newActionKey(): string {
  return crypto.randomUUID()
}

