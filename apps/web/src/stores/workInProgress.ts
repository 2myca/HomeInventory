import { defineStore } from 'pinia'
import { computed, shallowRef } from 'vue'

/** Saves that take more than one request, such as stock first and its photo
 * afterwards. `trackWrites` sees single requests, so it misses the reads and
 * pauses between them; a reload there would lose what is not yet sent (#248).
 */
export const useWorkStore = defineStore('work-in-progress', () => {
  const tokens = shallowRef<ReadonlySet<symbol>>(new Set())
  const active = computed(() => tokens.value.size > 0)

  function begin() {
    const token = Symbol('work')
    tokens.value = new Set(tokens.value).add(token)
    return token
  }

  /** Safe to call twice, and never ends anyone else's work. */
  function end(token: symbol) {
    tokens.value = new Set([...tokens.value].filter(entry => entry !== token))
  }

  return { active, begin, end }
})
