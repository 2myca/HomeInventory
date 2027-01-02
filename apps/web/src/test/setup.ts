import { config } from '@vue/test-utils'
import { createPinia } from 'pinia'
import { transferableAbortController } from 'node:util'

// jsdom replaces AbortController but not Request. Node 24 and later refuse jsdom's signal, so use Node's own pair.
const controller = transferableAbortController()
Object.assign(globalThis, { AbortController: controller.constructor, AbortSignal: controller.signal.constructor })

// A new store container for each mounted app, not a shared test singleton.
config.global.plugins.push({ install(app) { app.use(createPinia()) } })
