<template>
  <div class="login-page">
    <a-card title="模型站点监测" class="login-card">
      <a-form layout="vertical" :model="form" @finish="submit">
        <a-form-item label="账号" name="username" :rules="[{ required: true, message: '请输入账号' }]">
          <a-input v-model:value="form.username" placeholder="请输入账号" autocomplete="username" />
        </a-form-item>
        <a-form-item label="口令" name="password" :rules="[{ required: true, message: '请输入口令' }]">
          <a-input-password v-model:value="form.password" placeholder="请输入口令" autocomplete="current-password" />
        </a-form-item>
        <a-button type="primary" html-type="submit" block :loading="loading">登录</a-button>
      </a-form>
    </a-card>
  </div>
</template>

<script setup>
import { reactive, ref } from 'vue'
import { message } from 'ant-design-vue'
import { useRouter } from 'vue-router'
import { login } from '../api'

const router = useRouter()
const loading = ref(false)
const form = reactive({ username: '', password: '' })

async function submit() {
  loading.value = true
  try {
    await login(form.username.trim(), form.password)
    await router.replace('/')
  } catch (error) {
    message.error(error.message)
  } finally {
    loading.value = false
  }
}
</script>

<style scoped>
.login-page {
  min-height: 100vh;
  display: flex;
  align-items: center;
  justify-content: center;
}
.login-card {
  width: 380px;
}
</style>
