import { ref } from 'vue'

export interface ScannerPrefs { sound: boolean; vibrate: boolean }
export const SCANNER_PREFS_KEY = 'comb.scanner.prefs.v1'
const defaults = (): ScannerPrefs => ({ sound: false, vibrate: true })

export function readScannerPrefs(): ScannerPrefs {
  try {
    const value = JSON.parse(localStorage.getItem(SCANNER_PREFS_KEY) ?? 'null')
    return {
      sound: typeof value?.sound === 'boolean' ? value.sound : false,
      vibrate: typeof value?.vibrate === 'boolean' ? value.vibrate : true,
    }
  } catch { return defaults() }
}
export function useScannerPrefs() {
  const prefs = ref(readScannerPrefs())
  function set(key: keyof ScannerPrefs, value: boolean) {
    prefs.value = { ...prefs.value, [key]: value }
    try { localStorage.setItem(SCANNER_PREFS_KEY, JSON.stringify(prefs.value)) } catch { /* Device storage unavailable. */ }
  }
  return { prefs, set }
}

/** Optional feedback must never interrupt the accepted-code flow. */
export function createScannerFeedback(prefs: ScannerPrefs) {
  let audio: AudioContext | undefined
  function arm() {
    if (!prefs.sound || audio) return
    try {
      const Context = globalThis.AudioContext ?? (globalThis as typeof globalThis & { webkitAudioContext?: typeof AudioContext }).webkitAudioContext
      if (Context) {
        audio = new Context()
        void audio.resume().catch(() => undefined)
      }
    } catch { /* Unsupported or blocked audio. */ }
  }
  function play() {
    if (prefs.vibrate) {
      try { navigator.vibrate?.(40) } catch { /* Optional hardware. */ }
    }
    if (!prefs.sound || !audio || audio.state !== 'running') return
    try {
      const tone = audio.createOscillator(), volume = audio.createGain(), at = audio.currentTime
      tone.frequency.value = 880
      volume.gain.setValueAtTime(0, at)
      volume.gain.linearRampToValueAtTime(0.12, at + .008)
      volume.gain.linearRampToValueAtTime(0, at + .08)
      tone.connect(volume)
      volume.connect(audio.destination)
      tone.onended = () => { tone.disconnect(); volume.disconnect() }
      tone.start(at)
      tone.stop(at + .08)
    } catch { /* Optional audio. */ }
  }
  function close() {
    if (audio) void audio.close().catch(() => undefined)
    audio = undefined
  }
  return { arm, play, close }
}
