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
        :scroll="{ x: 960 }"
      >
        <template #bodyCell="{ column, record }">
          <template v-if="column.key === 'size'">{{ formatSize(record.total_bytes) }}</template>
          <template v-else-if="column.key === 'status'">
            <a-tag :color="statusColor(record.status)">{{ statusText(record.status) }}</a-tag>
          </template>
          <template v-else-if="column.key === 'scanned_at'">{{ formatTime(record.scanned_at) }}</template>
          <template v-else-if="column.key === 'action'">
            <a-space>
              <a-button v-if="record.status === 'stopped'" type="link" :loading="actingKey === siteKey(record)" @click="confirmStartSite(record)">启动</a-button>
              <a-button v-else type="link" :loading="actingKey === siteKey(record)" @click="confirmStopSite(record)">停止</a-button>
              <a-button type="link" danger :loading="actingKey === siteKey(record)" @click="confirmDeleteSite(record)">删除</a-button>
            </a-space>
          </template>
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
        :scroll="{ x: 960 }"
      >
        <template #bodyCell="{ column, record }">
          <template v-if="column.key === 'status'">
            <a-tag :color="statusColor(record.status)">{{ statusText(record.status) }}</a-tag>
          </template>
          <template v-else-if="column.key === 'updated_at'">{{ formatTime(record.updated_at) }}</template>
          <template v-else-if="column.key === 'action'">
            <a-space>
              <a-button v-if="record.status === 'stopped'" type="link" :loading="actingKey === webKey(record)" @click="confirmStartWeb(record)">启动</a-button>
              <a-button v-else type="link" :loading="actingKey === webKey(record)" @click="confirmStopWeb(record)">停止</a-button>
              <a-button v-if="record.status !== 'stopped'" type="link" :loading="actingKey === webKey(record)" @click="restart(record.name)">重启</a-button>
              <a-button type="link" danger :loading="actingKey === webKey(record)" @click="confirmDeleteWeb(record)">删除</a-button>
            </a-space>
          </template>
        </template>
      </a-table>
    </a-card>
  </section>
</template>

<script setup>
import { onMounted, ref } from 'vue'
import { Modal } from 'ant-design-vue'
import {
  deleteSite,
  deleteWebapp,
  fetchAdminSites,
  fetchWebapps,
  restartWebapp,
  startSite,
  startWebapp,
  stopSite,
  stopWebapp,
} from '../../api'
import { formatSize } from '../../format'

const sites = ref([])
const webapps = ref([])
const errorText = ref('')
const actingKey = ref('')

const siteColumns = [
  { title: '名称', dataIndex: 'name', key: 'name' },
  { title: '来源', dataIndex: 'source', key: 'source' },
  { title: '状态', key: 'status' },
  { title: '文件', dataIndex: 'file_count', key: 'file_count' },
  { title: '模型', dataIndex: 'model_count', key: 'model_count' },
  { title: '大小', key: 'size' },
  { title: '最近扫描', key: 'scanned_at' },
  { title: '操作', key: 'action' },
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

function siteKey(record) {
  return `site-${record.id}`
}

function webKey(record) {
  return `web-${record.name}`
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

async function runAction(key, action) {
  actingKey.value = key
  try {
    await action()
    await load()
  } catch (error) {
    errorText.value = error.message
  } finally {
    actingKey.value = ''
  }
}

function confirmStopSite(record) {
  Modal.confirm({
    title: '确认停止',
    content: `停止后将关闭 ${record.name} 的访问入口。`,
    okText: '停止',
    cancelText: '取消',
    onOk: () => runAction(siteKey(record), () => stopSite(record.id)),
  })
}

function confirmStartSite(record) {
  Modal.confirm({
    title: '确认启动',
    content: `启动后将重新开放 ${record.name} 的访问入口。`,
    okText: '启动',
    cancelText: '取消',
    onOk: () => runAction(siteKey(record), () => startSite(record.id)),
  })
}

function confirmDeleteSite(record) {
  Modal.confirm({
    title: '确认删除',
    content: `删除后将移除 ${record.name} 的项目文件，且无法恢复。`,
    okText: '删除',
    okType: 'danger',
    cancelText: '取消',
    onOk: () => runAction(siteKey(record), () => deleteSite(record.id)),
  })
}

function confirmStopWeb(record) {
  Modal.confirm({
    title: '确认停止',
    content: `停止后将关闭 ${record.name} 的访问入口。`,
    okText: '停止',
    cancelText: '取消',
    onOk: () => runAction(webKey(record), () => stopWebapp(record.name)),
  })
}

function confirmStartWeb(record) {
  Modal.confirm({
    title: '确认启动',
    content: `启动后将重新开放 ${record.name} 的访问入口。`,
    okText: '启动',
    cancelText: '取消',
    onOk: () => runAction(webKey(record), () => startWebapp(record.name)),
  })
}

function confirmDeleteWeb(record) {
  Modal.confirm({
    title: '确认删除',
    content: `删除后将移除 ${record.name} 的项目文件和运行进程，且无法恢复。`,
    okText: '删除',
    okType: 'danger',
    cancelText: '取消',
    onOk: () => runAction(webKey(record), () => deleteWebapp(record.name)),
  })
}

async function restart(name) {
  await runAction(`web-${name}`, () => restartWebapp(name))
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
