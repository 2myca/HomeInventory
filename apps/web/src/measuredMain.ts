import { createApp } from 'vue'
import LocalApp from './LocalApp.vue'
import { createCandidateV2Api } from './generated/candidate-local-api'
import './style.css'
import './localStyle.css'

createApp(LocalApp, { api: createCandidateV2Api(), measuredPreview: true }).mount('#app')
