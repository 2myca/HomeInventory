import { onBeforeUnmount } from 'vue'
import { useWorkStore } from '../stores/workInProgress'

/** Returns a function that runs a whole save as one piece of work. The work
 * ends when the save succeeds or fails, or when the component unmounts. */
export function useWorkInProgress() {
  const store = useWorkStore()
  const own = new Set<symbol>()
  let mounted = true
  onBeforeUnmount(() => {
    mounted = false
    own.forEach(store.end)
  })

  return async function wholeSave<T>(save: () => Promise<T>): Promise<T> {
    // A toast can outlive its screen. Nothing would end the work after that.
    if (!mounted) return save()
    const token = store.begin()
    own.add(token)
    try { return await save() }
    finally { own.delete(token); store.end(token) }
  }
}
