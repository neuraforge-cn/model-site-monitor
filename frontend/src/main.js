import { createApp } from 'vue'
import Antd from 'ant-design-vue'
import zhCN from 'ant-design-vue/es/locale/zh_CN'
import 'ant-design-vue/dist/reset.css'
import { ConfigProvider } from 'ant-design-vue'
import { h } from 'vue'
import App from './App.vue'
import { router } from './router'

const app = createApp({
  render() {
    return h(ConfigProvider, { locale: zhCN }, { default: () => h(App) })
  },
})
app.use(router)
app.use(Antd)
app.mount('#app')
