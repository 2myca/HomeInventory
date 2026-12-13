import { createApp } from 'vue'
import { createPinia } from 'pinia'
import LocalApp from './LocalApp.vue'
import '@fontsource-variable/fredoka/wght.css'
import './style.css'
import './localStyle.css'

createApp(LocalApp).use(createPinia()).mount('#app')
