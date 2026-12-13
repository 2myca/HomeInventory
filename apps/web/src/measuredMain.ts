import { createApp } from 'vue'
import { createPinia } from 'pinia'
import LocalApp from './LocalApp.vue'
import { createCandidateV2Api } from './generated/candidate-local-api'
import '@fontsource-variable/fredoka/wght.css'
import './style.css'
import './localStyle.css'

createApp(LocalApp, { api: createCandidateV2Api(), measuredPreview: true }).use(createPinia()).mount('#app')
