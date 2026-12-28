import { defineStore } from 'pinia'
import { computed, shallowRef } from 'vue'

export type ToastOptions = {
  message: string
  action?: { label: string; handler: () => void | Promise<void> }
  timeout?: number
  /** Stays until it is dismissed or used. Timed toasts, such as Undo, go first. */
  persistent?: boolean
  /** Not shown while this returns true. Tracked like any computed value. */
  hold?: () => boolean
}
type ToastEntry = ToastOptions & { id: number }

export const useToastStore = defineStore('toasts', () => {
  const queue = shallowRef<ToastEntry[]>([])
  const current = computed(() => {
    const ready = queue.value.filter(entry => !entry.hold?.())
    return ready.find(entry => !entry.persistent) ?? ready[0]
  })
  let nextId = 0

  function show(options: ToastOptions) {
    const id = ++nextId
    queue.value = [...queue.value, { ...options, id }]
    return id
  }

  function dismiss(id: number) {
    queue.value = queue.value.filter(entry => entry.id !== id)
  }

  async function runAction(id: number) {
    const entry = current.value
    if (entry?.id !== id || !entry.action) return
    dismiss(id)
    await entry.action.handler()
  }

  return { current, show, dismiss, runAction }
})
