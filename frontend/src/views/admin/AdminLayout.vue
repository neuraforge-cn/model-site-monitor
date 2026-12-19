<template>
  <a-layout class="admin-shell">
    <a-layout-sider class="admin-sider" :width="220">
      <div class="brand">
        <strong>{{ isAdmin ? '管理后台' : 'MCP 管理' }}</strong>
        <span>{{ username }}</span>
      </div>
      <a-menu theme="dark" mode="inline" :selected-keys="selectedKeys">
        <a-menu-item v-if="isAdmin" key="/admin">
          <router-link to="/admin">监测概览</router-link>
        </a-menu-item>
        <a-menu-item v-if="isAdmin" key="/admin/services">
          <router-link to="/admin/services">服务监测</router-link>
        </a-menu-item>
        <a-menu-item v-if="isAdmin" key="/admin/assets">
          <router-link to="/admin/assets">文件监测</router-link>
        </a-menu-item>
        <a-menu-item v-if="isAdmin" key="/admin/users">
          <router-link to="/admin/users">用户管理</router-link>
        </a-menu-item>
        <a-menu-item key="/admin/mcp">
          <router-link to="/admin/mcp">MCP 管理</router-link>
        </a-menu-item>
      </a-menu>
      <div class="sider-foot">
        <a-button type="link" href="/">服务目录</a-button>
        <a-button type="link" @click="onLogout">退出登录</a-button>
      </div>
    </a-layout-sider>
    <a-layout class="admin-main">
      <a-layout-header class="admin-header">
        <span>{{ pageTitle }}</span>
        <a-tag color="blue">{{ isAdmin ? '管理员' : '普通用户' }}</a-tag>
      </a-layout-header>
      <a-layout-content class="admin-content">
        <router-view />
      </a-layout-content>
    </a-layout>
  </a-layout>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { fetchMe, logout } from '../../api'

const router = useRouter()
const route = useRoute()
const username = ref('')
const isAdmin = ref(false)

const selectedKeys = computed(() => [route.path === '/admin/' ? '/admin' : route.path])
const pageTitle = computed(() => {
  const titles = {
    '/admin': '监测概览',
    '/admin/services': '服务监测',
    '/admin/assets': '文件监测',
    '/admin/users': '用户管理',
    '/admin/mcp': 'MCP 管理',
  }
  return titles[route.path] || '管理后台'
})

onMounted(async () => {
  try {
    const me = await fetchMe()
    isAdmin.value = me.role === 'admin'
    if (!isAdmin.value && router.currentRoute.value.path !== '/admin/mcp') {
      await router.replace('/admin/mcp')
      return
    }
    username.value = me.username
  } catch (error) {
    await router.replace('/login')
  }
})

async function onLogout() {
  await logout()
  await router.replace('/login')
}
</script>

<style scoped>
.admin-shell {
  height: 100vh;
  height: 100dvh;
  overflow: hidden;
}

.admin-sider {
  overflow: auto;
}

.admin-sider :deep(.ant-layout-sider-children) {
  display: flex;
  flex-direction: column;
  height: 100%;
}

.brand {
  padding: 20px 24px 12px;
  color: #fff;
}

.brand strong,
.brand span {
  display: block;
}

.brand span {
  margin-top: 4px;
  color: rgba(255, 255, 255, 0.65);
  font-size: 12px;
}

.sider-foot {
  margin-top: auto;
  padding: 12px 16px 20px;
  display: flex;
  flex-direction: column;
  align-items: flex-start;
}

.sider-foot :deep(.ant-btn-link) {
  padding-inline: 8px;
  color: rgba(255, 255, 255, 0.85);
}

.admin-main {
  min-width: 0;
  height: 100%;
}

.admin-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  height: 56px;
  padding: 0 24px;
  background: #fff;
  border-bottom: 1px solid #f0f0f0;
  line-height: 56px;
  font-size: 16px;
  font-weight: 600;
}

.admin-content {
  overflow: auto;
  padding: 24px;
  background: #f5f5f5;
}
</style>
