import { createApp, h } from 'vue'
import { ConfigProvider } from 'ant-design-vue'
import zhCN from 'ant-design-vue/es/locale/zh_CN'
import 'ant-design-vue/dist/reset.css'
import App from './App.vue'
import { router } from './router'

const app = createApp({
  render() {
    return h(
      ConfigProvider,
      {
        locale: zhCN,
        theme: {
          token: {
            colorPrimary: '#1677ff',
            borderRadius: 6,
            fontFamily: '"Segoe UI", "PingFang SC", "Hiragino Sans GB", "Microsoft YaHei", sans-serif',
          },
        },
      },
      { default: () => h(App) },
    )
  },
})
app.use(router)
app.mount('#app')
