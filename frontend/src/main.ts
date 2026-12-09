import { VueQueryPlugin } from '@tanstack/vue-query'
import { createApp } from 'vue'

import App from './App.vue'
import { queryClient } from './lib/query'
import { router } from './router'

// 字体随构建产物本地提供（开源许可），不从外部字体服务加载：
// 拉丁字母与数字用 IBM Plex Sans，中文用思源黑体；标题不用宋体。
import '@fontsource/ibm-plex-sans/400.css'
import '@fontsource/ibm-plex-sans/500.css'
import '@fontsource/ibm-plex-sans/600.css'
import '@fontsource/noto-sans-sc/chinese-simplified-400.css'
import '@fontsource/noto-sans-sc/chinese-simplified-500.css'
import '@fontsource/noto-sans-sc/chinese-simplified-600.css'
import './app.css'

createApp(App).use(router).use(VueQueryPlugin, { queryClient }).mount('#app')
