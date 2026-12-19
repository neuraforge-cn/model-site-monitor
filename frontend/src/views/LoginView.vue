<template>
  <div class="login">
    <a-card class="card">
      <a-typography-text type="secondary">服务站点</a-typography-text>
      <a-typography-title :level="3">登录</a-typography-title>
      <a-form layout="vertical" @finish="submit">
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
        <a-button type="primary" html-type="submit" block :loading="submitting" @click="submit">登录</a-button>
      </a-form>
    </a-card>
  </div>
</template>

<script setup>
import { ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { login } from '../api'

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
  background: #f5f5f5;
}

.card {
  width: min(400px, 100%);
}

h3 {
  margin: 8px 0 24px;
}

.error {
  margin-bottom: 16px;
}
</style>
