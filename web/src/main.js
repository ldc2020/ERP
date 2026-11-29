import { createApp } from 'vue'
import App from './App.vue'
import router from './router'
import Antd from 'ant-design-vue';
import storage from '@/auth/storage'

const app = createApp(App)
storage.initialize()
app.use(router)
app.use(Antd)
app.mount('#app')
