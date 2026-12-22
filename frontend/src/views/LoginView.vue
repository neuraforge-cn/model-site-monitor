<template>
  <div class="login">
    <a-card class="card">
      <div class="brand"><PortalMark />服务站点</div>
      <h1>账号登录</h1>
      <a-form layout="vertical" size="large" :model="{ username, password }" @finish="submit">
        <a-form-item label="账号">
          <a-input v-model:value="username" name="username" autocomplete="username" placeholder="请输入账号" />
        </a-form-item>
        <a-form-item label="密码">
          <a-input-password
            v-model:value="password"
            name="password"
            autocomplete="current-password"
            placeholder="请输入密码"
          />
        </a-form-item>
        <a-alert v-if="errorText" class="error" type="error" :message="errorText" show-icon />
        <a-button type="primary" html-type="submit" block :loading="submitting">登录</a-button>
      </a-form>
    </a-card>
  </div>
</template>

<script setup>
import { ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { login } from '../api'
import PortalMark from '../PortalMark.vue'

const route = useRoute()
const router = useRouter()
const username = ref('')
const password = ref('')
const errorText = ref('')
const submitting = ref(false)

async function submit() {
  errorText.value = ''
  if (!username.value) {
    errorText.value = '请输入账号'
    return
  }
  if (!password.value) {
    errorText.value = '请输入密码'
    return
  }
  if (submitting.value) {
    return
  }
  submitting.value = true
  try {
    await login(username.value, password.value)
    const redirect = typeof route.query.redirect === 'string' ? route.query.redirect : '/'
    const safe = redirect.startsWith('/') && !redirect.startsWith('//') ? redirect : '/'
    await router.replace(safe)
  } catch (error) {
    errorText.value = error.message
  } finally {
    submitting.value = false
  }
}
</script>

<style scoped>
.login {
  min-height: 100vh;
  min-height: 100dvh;
  display: grid;
  place-items: center;
  padding: 24px;
  box-sizing: border-box;
  grid-template-columns: minmax(0, 1fr);
  background: radial-gradient(ellipse at 18% 0%, #dae7ff, transparent 60%),
    radial-gradient(ellipse at 95% 100%, #d9f4f2, transparent 55%), #f4f7fc;
}

.card {
  width: min(420px, 100%);
  border-radius: 20px;
  padding: clamp(0px, 3vw, 16px);
  box-shadow: 0 20px 70px #183b7214;
}

.brand {
  display: flex;
  align-items: center;
  gap: 10px;
  font-size: 17px;
  font-weight: 600;
  color: #2459da;
}

h1 { margin: 32px 0 22px; color: #162644; font-size: 24px; }
.card :deep(.ant-btn-primary) { background: #2459da; height: 44px; }
.error {
  margin-bottom: 16px;
}
</style>
