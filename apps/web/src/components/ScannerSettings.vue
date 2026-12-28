<script setup lang="ts">
import { useScannerPrefs } from '../scannerPrefs'
const { prefs, set } = useScannerPrefs()
</script>

<template>
  <!-- Move to Settings → Scanner when the #240 settings shell lands. -->
  <section class="detail scanner-settings" aria-label="Scanner (on this device)">
    <h2>Scanner (on this device)</h2>
    <label class="workspace-setting-row">
      <span>Beep when a code is scanned</span>
      <input type="checkbox" role="switch" class="local-switch" :checked="prefs.sound" @change="set('sound', ($event.target as HTMLInputElement).checked)" />
    </label>
    <label class="workspace-setting-row">
      <span>Vibrate when a code is scanned</span>
      <input type="checkbox" role="switch" class="local-switch" :checked="prefs.vibrate" @change="set('vibrate', ($event.target as HTMLInputElement).checked)" />
    </label>
  </section>
</template>

<style scoped>
.workspace-setting-row { min-height: 44px; }
.local-switch { height: 44px; border: 9px solid var(--color-card); width: 62px; margin: 0; }
.local-switch:focus-visible { outline: 3px solid var(--color-primary); outline-offset: 2px; }
</style>
