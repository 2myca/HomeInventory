import { onBeforeUnmount, ref, shallowRef } from 'vue'
import type { LocalInventory } from './localApi'
import type { LocalInventory as V2 } from './generated/candidate-local-api'
import { isStoredBarcode, hasTypeBarcode } from './productBarcode'

export type LookupAnswer = LocalInventory['BarcodeLookup'] | V2['BarcodeLookup']
export type Suggestion = { name: string; brand: string; quantity: string; attribution: { text: string; url: string | null } | null }
type LookupClient = { lookUpBarcode(code: string, signal?: AbortSignal): Promise<{ data: LookupAnswer }> }
const normalized = (code: string) => code.length === 12 ? '0' + code : code
export function lookupMatches(item: { upc?: string | null; barcodes?: readonly string[] }, code: string) {
  const canonical = normalized(code)
  return hasTypeBarcode(item, canonical) || (canonical.length === 13 && canonical.startsWith('0') && hasTypeBarcode(item, canonical.slice(1)))
}
const clean = (value: string | null | undefined) => typeof value === 'string' ? value.trim() : ''
function safeLink(value: string) {
  try { const url = new URL(value); return url.protocol === 'https:' && !url.username && !url.password ? url.href : null }
  catch { return null }
}
export function suggestions(answer: LookupAnswer): Suggestion[] {
  if (answer.source === 'none' || answer.household.typeCount || answer.household.types.length) return []
  const credit = answer.attribution
  const rows = answer.suggestion ? [answer.suggestion] : answer.global
  return rows.flatMap(row => {
    const name = clean(row.name)
    return name ? [{ name, brand: clean(row.brand), quantity: clean(row.quantity),
      attribution: credit ? { text: clean(credit.text), url: safeLink(credit.url) } : answer.source === 'upcitemdb' ? { text: 'UPCitemdb', url: 'https://www.upcitemdb.com/' } : null }] : []
  })
}
export const suggestionName = (row: Suggestion) => [row.name, row.brand, row.quantity].filter(Boolean).join(' · ').slice(0, 200).trim()

/** Each lookup belongs to the user's current barcode interaction. Abort on
 * typing, navigation or close; the timeout also protects against a stalled
 * transport that ignores abort. No background retries or persisted cache. */
export function useBarcodeSuggestions() {
  const loading = ref(false)
  const cards = shallowRef<Suggestion[]>([])
  let controller: AbortController | null = null
  let timer: ReturnType<typeof setTimeout> | undefined
  let wake: (() => void) | undefined
  function cancel() {
    controller?.abort()
    controller = null
    clearTimeout(timer)
    wake?.()
    wake = undefined
    cards.value = []
    loading.value = false
  }
  async function lookup(client: LookupClient, code: string): Promise<LookupAnswer | null> {
    cancel()
    if (!isStoredBarcode(code)) return null
    const current = controller = new AbortController()
    loading.value = true
    try {
      const answer = await Promise.race([
        client.lookUpBarcode(code, current.signal).then(result => result.data),
        new Promise<null>(resolve => {
          wake = () => resolve(null)
          timer = setTimeout(() => { current.abort(); resolve(null) }, 4200)
        }),
      ])
      if (controller !== current || current.signal.aborted || !answer || answer.code !== normalized(code)) return null
      cards.value = suggestions(answer)
      return answer
    } catch { return null }
    finally {
      if (controller === current) {
        clearTimeout(timer)
        wake = undefined
        controller = null
        loading.value = false
      }
    }
  }
  onBeforeUnmount(cancel)
  return { loading, cards, lookup, cancel }
}
