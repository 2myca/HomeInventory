import { isLabelCode } from './labelCode'

export interface CameraDependencies {
  acquire: () => Promise<MediaStream>
  decode: (video: HTMLVideoElement) => Promise<string | null>
  schedule: (callback: () => void) => number
  cancel: (id: number) => void
  acceptCode?: (code: string) => boolean
}

/** One-shot scanner. All async operations belong to a single generation. */
export function createCameraScanner(
  video: HTMLVideoElement, deps: CameraDependencies,
  found: (code: string) => void, failed: () => void,
) {
  let generation = 0
  let stream: MediaStream | null = null
  let frame: number | null = null

  function release(value: MediaStream) {
    for (const track of value.getTracks()) track.stop()
  }

  function stop() {
    ++generation
    if (frame !== null) deps.cancel(frame)
    frame = null
    if (stream) release(stream)
    stream = null
    video.pause()
    video.srcObject = null
  }

  async function start() {
    stop()
    const current = generation
    function schedule() {
      frame = deps.schedule(() => {
        frame = null
        void scan()
      })
    }
    async function scan() {
      if (current !== generation) return
      try {
        const value = await deps.decode(video)
        if (current !== generation) return
        if (value && (deps.acceptCode ?? isLabelCode)(value)) {
          stop()
          found(value)
        } else schedule()
      } catch {
        if (current !== generation) return
        stop()
        failed()
      }
    }
    try {
      const acquired = await deps.acquire()
      if (current !== generation) {
        release(acquired)
        return
      }
      stream = acquired
      video.srcObject = stream
      await video.play()
      if (current === generation) schedule()
    } catch {
      if (current !== generation) return
      stop()
      failed()
    }
  }
  return { start, stop }
}
