<template>
  <a-config-provider :theme="{ token: { colorPrimary: '#2459da', colorText: '#172b49', borderRadius: 8, controlHeight: 36 } }">
  <a-layout class="admin-shell">
    <a-layout-sider class="admin-sider" :width="224" theme="light">
      <div class="brand">
        <PortalMark />
        <strong>服务站点</strong>
        <span>管理后台</span>
      </div>
      <a-menu mode="inline" :selected-keys="[currentPath]" aria-label="后台导航">
        <a-menu-item v-for="item in menus" :key="item.path">
          <router-link :to="item.path"><AdminIcon :name="item.icon" />{{ item.title }}</router-link>
        </a-menu-item>
      </a-menu>
      <div class="sider-foot">
        <a-button type="link" href="/"><AdminIcon name="home" />服务目录</a-button>
        <a-button type="link" @click="onLogout"><AdminIcon name="logout" />退出登录</a-button>
      </div>
    </a-layout-sider>
    <a-layout class="admin-main">
      <a-layout-header class="admin-header">
        <h1>{{ pageTitle }}</h1>
        <div v-if="username" class="identity">
          <b aria-hidden="true">{{ username.slice(0, 1).toUpperCase() }}</b>
          <span>{{ username }}</span>
          <small>{{ isAdmin ? '管理员' : '普通用户' }}</small>
        </div>
      </a-layout-header>
      <a-layout-content class="admin-content">
        <div :key="currentPath" class="workspace"><router-view /></div>
      </a-layout-content>
    </a-layout>
  </a-layout>
  </a-config-provider>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { fetchMe, logout } from '../../api'
import PortalMark from '../../PortalMark.vue'
import AdminIcon from './AdminIcon.vue'

const router = useRouter()
const route = useRoute()
const username = ref('')
const isAdmin = ref(false)

const navigation = [
  { path: '/admin', title: '监测概览', icon: 'overview' },
  { path: '/admin/services', title: '服务监测', icon: 'services' },
  { path: '/admin/assets', title: '文件监测', icon: 'assets' },
  { path: '/admin/users', title: '用户管理', icon: 'users' },
  { path: '/admin/mcp', title: 'MCP 管理', icon: 'mcp' },
]
const menus = computed(() => navigation.filter(item => isAdmin.value || item.icon === 'mcp'))
const currentPath = computed(() => route.path.replace(/\/$/, ''))
const pageTitle = computed(() => navigation.find(item => item.path === currentPath.value)?.title)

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
  --line: #e0e7f1;
  --muted: #61718b;
  --ink: #162947;
  height: 100vh;
  height: 100dvh;
  overflow: hidden;
}

.admin-shell .admin-sider {
  overflow: auto;
  background: white;
  border-right: 1px solid var(--line);
}

.admin-sider :deep(.ant-menu) { border: 0; padding: 0 10px; color: #465a76; }
.admin-sider :deep(.ant-menu-item) { height: 46px; margin-block: 6px; }
.admin-sider :deep(.ant-menu-item-selected) { background: #eaf1ff; font-weight: 600; }
.admin-sider a, .sider-foot :deep(.ant-btn) {
  display: flex;
  align-items: center;
  gap: 12px;
}

.admin-sider :deep(.ant-layout-sider-children) {
  display: flex;
  flex-direction: column;
  height: 100%;
}

.brand {
  display: grid;
  grid-template-columns: 36px minmax(0, 1fr);
  column-gap: 12px;
  align-items: center;
  padding: 24px 20px;
  color: var(--ink);
}

.brand svg { grid-row: span 2; }
.brand strong { font-size: 16px; }
.brand span { overflow: hidden; text-overflow: ellipsis; }
.brand strong,
.brand span {
  display: block;
}

.brand span {
  margin-top: 4px;
  color: var(--muted);
  font-size: 12px;
}

.sider-foot {
  border-top: 1px solid var(--line);
  margin-top: auto;
  padding: 12px 16px 20px;
  display: flex;
  flex-direction: column;
  align-items: flex-start;
}

.sider-foot :deep(.ant-btn-link) {
  padding-inline: 8px;
  color: #465a76;
}

.admin-main {
  min-width: 0;
  height: 100%;
}

.admin-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  height: 72px;
  padding: 0 32px;
  background: #fff;
  border-bottom: 1px solid var(--line);
  line-height: normal;
  font-size: 16px;
  font-weight: 600;
}

.admin-header h1 { margin: 0; font-size: 21px; color: var(--ink); }
.identity { display: flex; align-items: center; gap: 10px; font-size: 14px; }
.identity span { max-width: 20vw; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.identity b {
  display: grid;
  place-items: center;
  width: 34px;
  height: 34px;
  border-radius: 50%;
  color: #2459da;
  background: #e7efff;
}
.identity small { color: var(--muted); font-weight: 400; }
.workspace { max-width: 1440px; margin-inline: auto; }
.workspace :deep(.ant-card), .workspace :deep(.panel), .workspace :deep(.stat-card) {
  border: 1px solid var(--line);
  border-radius: 14px;
  box-shadow: 0 3px 10px #18376505;
}
.workspace :deep(.ant-table-thead > tr > th) { background: #f5f8fc; color: #50617b; }
.workspace :deep(.ant-table-content) { overflow-x: auto; }
.workspace :deep(.ant-form-inline) { row-gap: 12px; }
.workspace :deep(.page-head p), .workspace :deep(.stat-card span) { color: var(--muted); }
.workspace :deep(.ant-card-head) { border-color: var(--line); min-height: 52px; }
.workspace :deep(.ant-card-body) { padding: 20px; }

.admin-content {
  overflow: auto;
  padding: 24px 32px 36px;
  background: #f4f7fc;
}

@media (max-width: 800px) {
  .admin-shell { flex-direction: column; align-items: stretch; }
  .admin-shell .admin-sider {
    flex: none !important;
    width: 100% !important;
    min-width: 0 !important;
    max-width: none !important;
  }
  .admin-sider :deep(.ant-layout-sider-children) {
    display: grid;
    grid-template-columns: 1fr auto;
    align-items: center;
  }
  .brand { padding: 10px 12px; gap: 8px; }
  .brand span { display: none; }
  .brand svg { grid-row: auto; width: 28px; }
  .brand strong { font-size: 14px; }
  .sider-foot { grid-area: 1 / 2; padding: 0 6px 0 0; margin: 0; flex-direction: row; border: 0; }
  .sider-foot svg, .admin-sider a svg { display: none; }
  .admin-sider :deep(.ant-menu) {
    grid-column: 1 / -1;
    display: flex;
    overflow-x: auto;
    padding: 0 6px 6px;
  }
  .admin-sider :deep(.ant-menu-item) {
    flex: none;
    width: auto;
    padding-inline: 8px !important;
    height: 36px;
    font-size: 13px;
    margin: 0 2px;
  }
  /* Ant 的带侧栏布局默认将主区宽度设为 0，纵向排列时需恢复。 */
  .admin-shell > .admin-main { width: 100%; height: auto; min-height: 0; }
  .admin-header { height: 54px; padding: 0 14px; }
  .admin-header h1 { font-size: 17px; }
  .identity b { width: 28px; height: 28px; }
  .admin-content { padding: 12px; }
  .workspace :deep(.ant-card-body) { padding: 14px; }
  .workspace :deep(.ant-card-head) { padding: 0 14px; }
  .workspace :deep(.ant-table) { font-size: 13px; }
  .workspace :deep(.ant-table-cell) { padding: 12px 10px; }
  .workspace :deep(.ant-descriptions-item-content) { overflow-wrap: anywhere; }
}

@media (max-width: 560px) {
  .workspace :deep(.ant-form-inline .ant-form-item) { width: 100%; margin: 0; }
  .workspace :deep(.filters .ant-input-affix-wrapper),
  .workspace :deep(.filters .ant-select),
  .workspace :deep(.filters .ant-input),
  .workspace :deep(.filters .ant-btn-primary) { width: 100% !important; }
}
</style>
