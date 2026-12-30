<script setup lang="ts">
import { onMounted, onBeforeUnmount, ref, shallowRef } from 'vue'
import { createLocalApi, LocalApiError, type LocalSession } from './localApi'
import type { createCandidateV2Api } from './generated/candidate-local-api'
import LocalInventoryView from './components/LocalInventoryView.vue'
import LocalIcon from './components/LocalIcon.vue'
import { useAppUpdateStore } from './stores/appUpdate'
import { clearPackingAccount } from './stores/packing'

const props = defineProps<{ api?: ReturnType<typeof createLocalApi> | ReturnType<typeof createCandidateV2Api>; measuredPreview?: boolean }>()
const api = props.api ?? createLocalApi()
const session = shallowRef<LocalSession | null>(null)
const state = ref<'checking' | 'anonymous' | 'authenticated' | 'unavailable'>('checking')
const username = ref('')
const password = ref('')
const busy = ref(false)
const message = ref('')
const dev = import.meta.env.DEV
const accountOpen = ref(false)
const accountTrigger = ref<HTMLButtonElement | null>(null)
function closeAccount() {
  accountOpen.value = false
  accountTrigger.value?.focus()
}
let generation = 0

function expired() {
  ++generation
  accountOpen.value = false
  session.value = null
  password.value = ''
  busy.value = false
  state.value = 'anonymous'
  message.value = 'Your session ended. Sign in again.'
}

async function checkSession() {
  const request = ++generation
  state.value = 'checking'
  session.value = null
  message.value = ''
  try {
    const result = await api.session()
    if (request !== generation) return
    session.value = result
    state.value = 'authenticated'
  } catch (error) {
    if (request !== generation) return
    if (error instanceof LocalApiError && error.status === 401) {
      state.value = 'anonymous'
    } else {
      state.value = 'unavailable'
      message.value = 'Unable to check your session. Try again.'
    }
  }
}

async function signIn() {
  if (busy.value || state.value !== 'anonymous' || !username.value.trim() || !password.value) return
  const request = ++generation
  const credentials = { username: username.value, password: password.value }
  password.value = ''
  busy.value = true
  message.value = ''
  try {
    const result = await api.login(credentials)
    if (request !== generation) return
    session.value = result
    state.value = 'authenticated'
    username.value = ''
  } catch (error) {
    if (request !== generation) return
    message.value = error instanceof LocalApiError && error.status === 401
      ? 'Invalid username or password.'
      : error instanceof LocalApiError ? error.message : 'Unable to sign in. Check the connection.'
  } finally {
    credentials.password = ''
    if (request === generation) busy.value = false
  }
}

async function signOut() {
  if (busy.value || !session.value) return
  const accountId = session.value.accountId
  const request = ++generation
  busy.value = true
  message.value = ''
  try {
    await api.logout()
    clearPackingAccount(accountId)
    if (request !== generation) return
    session.value = null
    state.value = 'anonymous'
  } catch {
    if (request !== generation) return
    // Never claim logout succeeded on a failed or ambiguous response.
    // The workspace remains hidden until the operator retries or rechecks.
    state.value = 'unavailable'
    session.value = null
    message.value = 'Sign-out could not be confirmed. Check your session and try again.'
  } finally {
    if (request === generation) busy.value = false
  }
}

// Vite's event for a build file that did not load. Do not call preventDefault:
// the code that asked for the file must still see the failure and fall back.
const appUpdate = useAppUpdateStore()
window.addEventListener('vite:preloadError', appUpdate.report)

onMounted(checkSession)
onBeforeUnmount(() => {
  ++generation
  password.value = ''
  window.removeEventListener('vite:preloadError', appUpdate.report)
})
</script>

<template>
  <div class="shell local-shell">
    <header v-if="state !== 'authenticated' || busy" class="topbar">
      <div class="logo">
        <div class="logo-icon"><LocalIcon name="brand" /></div>
        <span>Comb</span>
      </div>
      <span v-if="measuredPreview" class="environment">SYNTHETIC MEASURED PREVIEW</span>
      <span v-else-if="dev" class="environment">LOCAL PREVIEW</span>
    </header>
    <LocalInventoryView v-if="state === 'authenticated' && session && !busy"
      :key="session.accountId + ':' + session.groupId"
      :inventory="api.forSession(session)" :group-id="session.groupId" :account-id="session.accountId" @expired="expired" @sign-out="signOut">
      <template #account>
        <div class="local-account" @keydown.esc.stop="closeAccount" @focusout="(event) => { if (!(event.currentTarget as HTMLElement).contains(event.relatedTarget as Node | null)) accountOpen = false }">
          <span v-if="measuredPreview" class="environment">SYNTHETIC MEASURED PREVIEW</span>
          <span v-else-if="dev" class="environment">LOCAL PREVIEW</span>
          <button ref="accountTrigger" class="local-avatar" type="button" aria-label="Account options" aria-controls="local-account-panel" :aria-expanded="accountOpen" @click="accountOpen = !accountOpen">{{ session.username.trim().slice(0, 1).toUpperCase() || '?' }}</button>
          <div v-if="accountOpen" id="local-account-panel" class="local-account-panel">
            <span class="local-username">{{ session.username }}</span>
            <button class="local-signout" type="button" :disabled="busy" @click="accountOpen = false; signOut()">Sign out</button>
          </div>
        </div>
      </template>
    </LocalInventoryView>
    <main v-else class="local-auth-main">
      <section class="detail local-auth-card" aria-label="Comb sign-in">
        <div class="eyebrow">YOUR INVENTORY, ONE SEARCH AWAY</div>
        <h1 v-if="busy && state === 'authenticated'">Signing out…</h1>
        <h1 v-else-if="state === 'anonymous'">Welcome to Comb.</h1>
        <h1 v-else-if="state === 'unavailable'">Connection unavailable</h1>
        <h1 v-else>Connecting to Comb…</h1>
        <p v-if="message" class="alert" role="alert">{{ message }}</p>
        <p v-if="state === 'checking' || busy" role="status">{{ state === 'authenticated' ? 'Signing out…' : 'Connecting…' }}</p>
        <form v-if="state === 'anonymous'" class="local-login" @submit.prevent="signIn">
          <p>Sign in with your local Comb account.</p>
          <label for="local-username">Username</label>
          <input id="local-username" v-model="username" autocomplete="username" maxlength="64" required :disabled="busy" />
          <label for="local-password">Password</label>
          <input id="local-password" v-model="password" type="password" autocomplete="current-password" maxlength="128" required :disabled="busy" />
          <button type="submit" class="local-primary" :disabled="busy || !username.trim() || !password">{{ busy ? 'Signing in…' : 'Sign in' }}</button>
        </form>
        <button v-if="state === 'unavailable'" class="local-primary" type="button" @click="checkSession">Check session again</button>
        <p v-if="measuredPreview" class="subtle">Synthetic measured inventory only. Do not enter real household data.</p>
        <p v-else-if="dev" class="subtle">Local authenticated preview · No changes to your existing Home Assistant inventory.</p>
      </section>
    </main>
  </div>
</template>
