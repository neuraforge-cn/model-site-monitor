<template>
  <a-layout class="page">
    <a-layout-header class="header">
      <span>模型站点监测</span>
      <a-space>
        <span class="user">{{ username }}</span>
        <a-button @click="doLogout">退出</a-button>
      </a-space>
    </a-layout-header>
    <a-layout-content class="content">
      <a-card>
        <template #title>项目</template>
        <template #extra>
          <a-space>
            <a-button :loading="scanning" @click="scan">立即扫描</a-button>
            <a-button type="primary" @click="openDeploy">上传部署</a-button>
          </a-space>
        </template>
        <a-alert
          type="info"
          show-icon
          message="只扫描固定目录 /www/wwwroot/projects。它是 Nginx 8092 端口的 root，下面每个一级子目录是一个项目。上传 zip 会直接部署到这个目录。80 端口可通过 /p/项目名/ 访问。"
          style="margin-bottom: 16px"
        />
        <a-table
          row-key="id"
          :columns="columns"
          :data-source="sites"
          :loading="loading"
          :pagination="false"
        >
          <template #bodyCell="{ column, record }">
            <template v-if="column.key === 'public_url'">
              <a :href="record.public_url" target="_blank">{{ record.public_url }}</a>
            </template>
            <template v-else-if="column.key === 'total_bytes'">
              {{ formatSize(record.total_bytes) }}
            </template>
            <template v-else-if="column.key === 'scanned_at'">
              {{ record.scanned_at || '尚未扫描' }}
            </template>
            <template v-else-if="column.key === 'action'">
              <a-button type="link" @click="openSite(record.id)">文件</a-button>
              <a-popconfirm title="删除整个项目目录？" ok-text="删除" cancel-text="取消" @confirm="remove(record)">
                <a-button type="link" danger>删除</a-button>
              </a-popconfirm>
            </template>
          </template>
          <template #emptyText>还没有项目。点击「上传部署」，把项目 zip 解压到 /www/wwwroot/projects。</template>
        </a-table>
      </a-card>
      <a-modal v-model:open="deployOpen" title="上传部署" ok-text="部署" :confirm-loading="deploying" @ok="submitDeploy">
        <a-form layout="vertical">
          <a-form-item label="项目名称" required>
            <a-input v-model:value="projectName" placeholder="部署后的目录名，例如 demo" />
          </a-form-item>
          <a-form-item label="项目压缩包" required>
            <a-upload :before-upload="pickZip" :file-list="zipList" :max-count="1" accept=".zip" @remove="clearZip">
              <a-button>选择 zip</a-button>
            </a-upload>
          </a-form-item>
          <a-form-item>
            <a-checkbox v-model:checked="overwrite">覆盖同名项目</a-checkbox>
          </a-form-item>
        </a-form>
      </a-modal>
    </a-layout-content>
  </a-layout>
</template>

<script setup>
import { onMounted, ref } from 'vue'
import { message } from 'ant-design-vue'
import { useRouter } from 'vue-router'
import { currentUser, deployProject, fetchSites, logout, removeProject, scanSites } from '../api'
import { formatSize } from '../format'

const router = useRouter()
const username = ref('')
const sites = ref([])
const loading = ref(false)
const scanning = ref(false)
const deployOpen = ref(false)
const deploying = ref(false)
const projectName = ref('')
const overwrite = ref(true)
const zipFile = ref(null)
const zipList = ref([])
const columns = [
  { title: '项目', dataIndex: 'name', key: 'name' },
  { title: '目录', dataIndex: 'root_path', key: 'root_path' },
  { title: '访问地址', key: 'public_url' },
  { title: '文件数', dataIndex: 'file_count', key: 'file_count', width: 90 },
  { title: '大小', key: 'total_bytes', width: 120 },
  { title: '最近扫描', key: 'scanned_at', width: 200 },
  { title: '操作', key: 'action', width: 150 },
]

async function load() {
  loading.value = true
  try {
    sites.value = await fetchSites()
  } catch (error) {
    message.error(error.message)
  } finally {
    loading.value = false
  }
}

async function scan() {
  scanning.value = true
  try {
    const result = await scanSites()
    message.success(`已扫描 ${result.site_count} 个网站`)
    await load()
  } catch (error) {
    message.error(error.message)
  } finally {
    scanning.value = false
  }
}

function openSite(id) {
  router.push(`/sites/${id}`)
}

function openDeploy() {
  projectName.value = ''
  overwrite.value = true
  zipFile.value = null
  zipList.value = []
  deployOpen.value = true
}

function pickZip(file) {
  zipFile.value = file
  zipList.value = [file]
  if (!projectName.value) {
    projectName.value = file.name.replace(/\.zip$/i, '')
  }
  return false
}

function clearZip() {
  zipFile.value = null
  zipList.value = []
}

async function submitDeploy() {
  if (!projectName.value.trim() || !zipFile.value) {
    message.warning('请填写项目名称并选择 zip')
    return
  }
  deploying.value = true
  try {
    await deployProject(projectName.value.trim(), zipFile.value, overwrite.value)
    message.success('项目已部署')
    deployOpen.value = false
    await load()
  } catch (error) {
    message.error(error.message)
  } finally {
    deploying.value = false
  }
}

async function remove(record) {
  try {
    await removeProject(record.id)
    message.success('已删除')
    await load()
  } catch (error) {
    message.error(error.message)
  }
}

async function doLogout() {
  await logout()
  window.location.assign('/login')
}

onMounted(async () => {
  try {
    const user = await currentUser()
    username.value = user.username
    await load()
  } catch (error) {
    if (error.message !== '请先登录') {
      message.error(error.message)
    }
  }
})
</script>

<style scoped>
.page {
  min-height: 100vh;
}
.header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  color: #fff;
  background: #1677ff;
}
.content {
  padding: 24px;
}
.user {
  color: #fff;
}
</style>
