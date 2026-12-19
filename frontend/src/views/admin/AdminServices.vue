<template>
  <section>
    <a-typography-title :level="4">服务监测</a-typography-title>
    <a-alert v-if="errorText" class="block" type="error" :message="errorText" show-icon />
    <a-card title="静态站点" class="block">
      <a-table
        row-key="id"
        :columns="siteColumns"
        :data-source="sites"
        :pagination="false"
        :scroll="{ x: 720 }"
      >
        <template #bodyCell="{ column, record }">
          <template v-if="column.key === 'size'">{{ formatSize(record.total_bytes) }}</template>
          <template v-else-if="column.key === 'scanned_at'">{{ formatTime(record.scanned_at) }}</template>
        </template>
      </a-table>
    </a-card>
    <a-card title="Web 工程">
      <a-table
        row-key="name"
        :columns="webColumns"
        :data-source="webapps"
        :pagination="false"
        :locale="{ emptyText: '还没有 Web 工程' }"
        :scroll="{ x: 720 }"
      >
        <template #bodyCell="{ column, record }">
          <template v-if="column.key === 'status'">
            <a-tag :color="statusColor(record.status)">{{ statusText(record.status) }}</a-tag>
          </template>
          <template v-else-if="column.key === 'updated_at'">{{ formatTime(record.updated_at) }}</template>
          <template v-else-if="column.key === 'action'">
            <a-button type="link" @click="restart(record.name)">重启</a-button>
          </template>
        </template>
      </a-table>
    </a-card>
  </section>
</template>

<script setup>
import { onMounted, ref } from 'vue'
import { fetchAdminSites, fetchWebapps, restartWebapp } from '../../api'
import { formatSize } from '../../format'

const sites = ref([])
const webapps = ref([])
const errorText = ref('')

const siteColumns = [
  { title: '名称', dataIndex: 'name', key: 'name' },
  { title: '来源', dataIndex: 'source', key: 'source' },
  { title: '文件', dataIndex: 'file_count', key: 'file_count' },
  { title: '模型', dataIndex: 'model_count', key: 'model_count' },
  { title: '大小', key: 'size' },
  { title: '最近扫描', key: 'scanned_at' },
]

const webColumns = [
  { title: '名称', dataIndex: 'name', key: 'name' },
  { title: '运行类型', dataIndex: 'runtime', key: 'runtime' },
  { title: '状态', key: 'status' },
  { title: '端口', dataIndex: 'port', key: 'port' },
  { title: '最近部署', key: 'updated_at' },
  { title: '操作', key: 'action' },
]

function formatTime(value) {
  if (!value) {
    return '-'
  }
  return String(value).replace('T', ' ').slice(0, 19)
}

function statusText(status) {
  if (status === 'running') return '运行中'
  if (status === 'failed') return '启动失败'
  return '已停止'
}

function statusColor(status) {
  if (status === 'running') return 'success'
  if (status === 'failed') return 'error'
  return 'default'
}

async function load() {
  try {
    sites.value = await fetchAdminSites()
    webapps.value = await fetchWebapps()
    errorText.value = ''
  } catch (error) {
    errorText.value = error.message
  }
}

async function restart(name) {
  try {
    await restartWebapp(name)
    await load()
  } catch (error) {
    errorText.value = error.message
  }
}

onMounted(load)
</script>

<style scoped>
.block {
  margin-bottom: 16px;
}

h4 {
  margin-bottom: 16px;
}
</style>
