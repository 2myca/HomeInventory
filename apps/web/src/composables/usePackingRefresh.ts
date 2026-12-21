import { onBeforeUnmount, onMounted } from 'vue'

/** Live refresh for the packing screen, so partners see each other's
 * changes (#190, 3a polls; 3b may add a change feed).
 * - about every `interval` ms while the page is visible,
 * - immediately on window focus or when the page becomes visible again,
 * - never while `paused()` (a write is in flight), never while hidden,
 * - stopped for good when the screen unmounts (navigation away). */
export function usePackingRefresh(options: {
  refresh: () => Promise<unknown> | unknown
  paused: () => boolean
  interval?: number
}) {
  const interval = options.interval ?? 10_000
  let timer: ReturnType<typeof setInterval> | undefined
  let stopped = false
  let running = false

  const visible = () => typeof document === 'undefined' || document.visibilityState !== 'hidden'

  async function tick() {
    if (stopped || running || !visible() || options.paused()) return
    running = true
    try { await options.refresh() } catch { /* the screen reports its own errors */ }
    finally { running = false }
  }
  function arm() {
    if (timer === undefined && !stopped && visible()) timer = setInterval(() => { void tick() }, interval)
  }
  function disarm() {
    if (timer !== undefined) clearInterval(timer)
    timer = undefined
  }
  function visibilityChanged() {
    if (visible()) { arm(); void tick() }
    else disarm()
  }
  function focused() { void tick() }

  function start() {
    stopped = false
    arm()
    document.addEventListener('visibilitychange', visibilityChanged)
    window.addEventListener('focus', focused)
  }
  function stop() {
    stopped = true
    disarm()
    document.removeEventListener('visibilitychange', visibilityChanged)
    window.removeEventListener('focus', focused)
  }

  onMounted(start)
  onBeforeUnmount(stop)
  return { tick, stop, active: () => timer !== undefined }
}
