import { config } from '@vue/test-utils'
import { createPinia } from 'pinia'

// A new store container for each mounted app, not a shared test singleton.
config.global.plugins.push({ install(app) { app.use(createPinia()) } })
