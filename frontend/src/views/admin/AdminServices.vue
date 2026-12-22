<template>
  <section class="services-page">
    <header class="page-head">
      <p>查看静态站点与 Web 工程的运行情况、仓库文档和访问入口。</p>
      <a-button :loading="loading" @click="load">刷新</a-button>
    </header>

    <a-alert v-if="errorText" class="page-alert" type="error" :message="errorText" show-icon />

    <div class="stats">
      <button v-for="item in stats" :key="item.label" type="button" class="stat-card" :class="item.tone"
        :aria-pressed="statusFilter === item.tone" @click="statusFilter = item.tone">
        <span>{{ item.label }}</span>
        <strong>{{ item.value }}</strong>
      </button>
    </div>

    <div class="toolbar">
      <a-input
        v-model:value="keyword"
        allow-clear
        placeholder="搜索服务名称或说明"
        class="search"
      />
      <a-segmented v-model:value="statusFilter" :options="statusOptions" />
    </div>

    <section class="panel">
      <div class="panel-head">
        <div>
          <h2>静态站点</h2>
          <p>{{ sitesLoading ? '正在加载' : `${filteredSites.length} 个服务` }}</p>
        </div>
      </div>
      <div v-if="filteredSites.length" class="service-list">
        <article
          v-for="record in filteredSites"
          :key="record.id"
          class="service-card"
          :class="record.status"
        >
          <div class="service-main">
            <div class="service-title">
              <span class="status-dot" :class="record.status"></span>
              <strong>{{ record.name }}</strong>
              <span class="kind-chip">静态站点</span>
            </div>
            <p class="service-desc">{{ serviceIntro(record) }}</p>
            <p class="service-meta">
              {{ record.file_count }} 个文件 · {{ record.model_count }} 个模型 · {{ formatSize(record.total_bytes) }}
              · 最近扫描 {{ formatTime(record.scanned_at) }}
            </p>
          </div>
          <span class="status-pill" :class="record.status">{{ statusText(record.status) }}</span>
          <button
            type="button"
            class="doc-chip"
            :class="[record.agent_md, { clickable: canOpenAgentDoc(record.agent_md) }]"
            @click="openAgentDoc(record, 'site')"
          >
            AGENT.md {{ agentDocText(record.agent_md) }}
          </button>
          <div class="actions">
            <a-button size="small" @click="openDetail(record, 'site')">详情</a-button>
            <a-button
              v-if="record.status !== 'stopped'"
              size="small"
              @click="openSite(record)"
            >
              打开
            </a-button>
            <a-button
              v-if="record.status === 'stopped'"
              size="small"
              :loading="actingKey === siteKey(record)"
              @click="confirmStartSite(record)"
            >
              启动
            </a-button>
            <a-button
              v-else
              size="small"
              :loading="actingKey === siteKey(record)"
              @click="confirmStopSite(record)"
            >
              停止
            </a-button>
            <a-button
              size="small"
              danger
              :loading="actingKey === siteKey(record)"
              @click="confirmDeleteSite(record)"
            >
              删除
            </a-button>
          </div>
        </article>
      </div>
      <a-empty v-else :description="emptySiteText" />
    </section>

    <section class="panel">
      <div class="panel-head">
        <div>
          <h2>Web 工程</h2>
          <p>{{ webLoading ? '正在加载' : `${filteredWebapps.length} 个服务` }}</p>
        </div>
      </div>
      <div v-if="filteredWebapps.length" class="service-list">
        <article
          v-for="record in filteredWebapps"
          :key="record.name"
          class="service-card"
          :class="record.status"
        >
          <div class="service-main">
            <div class="service-title">
              <span class="status-dot" :class="record.status"></span>
              <strong>{{ record.name }}</strong>
              <span class="kind-chip">{{ record.runtime || 'web' }}</span>
            </div>
            <p class="service-desc">{{ serviceIntro(record) }}</p>
            <p class="service-meta">
              端口 {{ record.port }} · 最近部署 {{ formatTime(record.updated_at) }}
            </p>
          </div>
          <span class="status-pill" :class="record.status">{{ statusText(record.status) }}</span>
          <button
            type="button"
            class="doc-chip"
            :class="[record.agent_md, { clickable: canOpenAgentDoc(record.agent_md) }]"
            @click="openAgentDoc(record, 'web')"
          >
            AGENT.md {{ agentDocText(record.agent_md) }}
          </button>
          <div class="actions">
            <a-button size="small" @click="openDetail(record, 'web')">详情</a-button>
            <a-button
              v-if="record.status !== 'stopped'"
              size="small"
              @click="openWeb(record)"
            >
              打开
            </a-button>
            <a-button
              v-if="record.status === 'stopped'"
              size="small"
              :loading="actingKey === webKey(record)"
              @click="confirmStartWeb(record)"
            >
              启动
            </a-button>
            <a-button
              v-else
              size="small"
              :loading="actingKey === webKey(record)"
              @click="confirmStopWeb(record)"
            >
              停止
            </a-button>
            <a-button
              v-if="record.status !== 'stopped'"
              size="small"
              :loading="actingKey === webKey(record)"
              @click="restart(record.name)"
            >
              重启
            </a-button>
            <a-button
              size="small"
              danger
              :loading="actingKey === webKey(record)"
              @click="confirmDeleteWeb(record)"
            >
              删除
            </a-button>
          </div>
        </article>
      </div>
      <a-empty v-else :description="emptyWebText" />
    </section>

    <a-drawer
      v-model:open="detailOpen"
      :title="detailRecord ? `${detailRecord.name} 服务详情` : '服务详情'"
      width="min(720px, 100vw)"
      destroy-on-close
    >
      <template v-if="detailRecord">
        <section class="detail-block">
          <h3>服务介绍</h3>
          <p class="detail-intro">{{ serviceIntro(detailRecord) }}</p>
        </section>
        <a-descriptions :column="1" size="small" class="detail-block">
          <a-descriptions-item label="类型">{{ detailKindText }}</a-descriptions-item>
          <a-descriptions-item label="状态">{{ statusText(detailRecord.status) }}</a-descriptions-item>
          <a-descriptions-item label="访问入口">{{ detailAccessPath }}</a-descriptions-item>
          <a-descriptions-item label="GitHub">{{ detailRecord.github_url || detailRecord.git_url || '未记录' }}</a-descriptions-item>
          <a-descriptions-item label="分支">{{ detailRecord.agent_md_branch || detailRecord.branch || 'main' }}</a-descriptions-item>
          <a-descriptions-item label="AGENT 文件">{{ agentDocText(detailRecord.agent_md) }}</a-descriptions-item>
        </a-descriptions>
        <section class="detail-block">
          <div class="detail-head">
            <h3>AGENT 流程源文件</h3>
            <span v-if="agentDoc.filename">{{ agentDoc.filename }}</span>
          </div>
          <a-spin :spinning="agentDocLoading">
            <pre v-if="agentDoc.content" class="agent-source">{{ agentDoc.content }}</pre>
            <div v-else-if="canOpenAgentHelp(detailRecord.agent_md)" class="agent-missing">
              <p class="help-lead">
                如果将本工程的github代码放在别的agent中，仍然想达到一样的需求更新与实现目的，应该如何标准化流程，告诉新的agent如何做
              </p>
              <ol class="help-list">
                <li v-for="item in agentHelpSteps" :key="item">{{ item }}</li>
              </ol>
            </div>
            <p v-else-if="agentDocLoading" role="status">正在读取源文件…</p>
            <a-empty v-else :description="agentDocError || '暂时无法读取 AGENT 流程源文件'" />
          </a-spin>
        </section>
      </template>
    </a-drawer>

    <a-modal v-model:open="agentHelpOpen" title="缺少 AGENT.md" :footer="null" :width="720">
      <p class="help-lead">
        如果将本工程的github代码放在别的agent中，仍然想达到一样的需求更新与实现目的，应该如何标准化流程，告诉新的agent如何做
      </p>
      <ol class="help-list">
        <li v-for="item in agentHelpSteps" :key="item">{{ item }}</li>
      </ol>
    </a-modal>
  </section>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import { Modal } from 'ant-design-vue'
import {
  deleteSite,
  deleteWebapp,
  fetchAdminSites,
  fetchSiteAgentDoc,
  fetchWebAgentDoc,
  fetchWebapps,
  issueAccess,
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
const loading = ref(false)
const sitesLoading = ref(false)
const webLoading = ref(false)
const keyword = ref('')
const statusFilter = ref('all')
const agentHelpOpen = ref(false)
const detailOpen = ref(false)
const detailKind = ref('site')
const detailRecord = ref(null)
const agentDocLoading = ref(false)
const agentDocError = ref('')
const agentDoc = ref({ filename: '', content: '' })
const statusOptions = [
  { label: '全部', value: 'all' },
  { label: '运行中', value: 'running' },
  { label: '已停止', value: 'stopped' },
  { label: '启动失败', value: 'failed' },
  { label: '缺少 AGENT', value: 'missing' },
]
const agentHelpSteps = [
  '先阅读仓库根目录的 AGENT.md。如果没有该文件，就按本流程执行，并把本流程交给新的 Agent。',
  '接入监测站 MCP 后，先调用「列出静态项目」，确认项目名、git_url 和 branch。',
  '改代码前先「查询 GitHub 提交记录」，和本地提交号比对。工程已有分支和 Git 地址时，必须传入 branch 和 git_url。',
  '确认需要更新后，再「拉取 GitHub 项目」，按项目名、Git 地址和分支取回代码。',
  '按用户需求修改代码并完成自测。静态站点保持可直接访问的页面；Web 工程保留 app.json。Node、Java、Go 打包后把 www-web 放在源码根目录下，再对源码根目录打包上传，且需已能启动。Java 上传可运行的 jar，服务器使用 Java 17。Python 可带 requirements.txt。',
  '静态站点用「上传静态项目」发布，Web 工程用「上传 Web 工程」发布。目录不存在是新增，已存在是更新并重启。发布完成后删除本次上传用的 zip 和 base64 文件。',
  '本次变更说明写在 note 中，必须使用中文，不能全是英文。description 可写服务说明。',
  '发布后打开监测站对应入口核对结果。静态站点走 /p/项目名/，Web 工程走 /s/项目名/。',
]

const allServices = computed(() => [...sites.value, ...webapps.value])

const stats = computed(() => {
  const rows = allServices.value
  return [
    { label: '服务总数', value: rows.length, tone: 'all' },
    { label: '运行中', value: rows.filter((item) => item.status === 'running').length, tone: 'running' },
    { label: '已停止', value: rows.filter((item) => item.status === 'stopped').length, tone: 'stopped' },
    {
      label: 'AGENT.md 缺失',
      value: rows.filter((item) => item.agent_md === 'missing' || item.agent_md === 'no_repo').length,
      tone: 'missing',
    },
  ]
})

const filteredSites = computed(() => sites.value.filter((item) => matchService(item)))
const filteredWebapps = computed(() => webapps.value.filter((item) => matchService(item)))

const emptySiteText = computed(() => {
  if (sitesLoading.value) return '正在加载静态站点'
  return sites.value.length ? '没有符合条件的静态站点' : '还没有静态站点'
})
const emptyWebText = computed(() => {
  if (webLoading.value) return '正在加载 Web 工程'
  return webapps.value.length ? '没有符合条件的 Web 工程' : '还没有 Web 工程'
})

const detailKindText = computed(() => {
  if (!detailRecord.value) return ''
  if (detailKind.value === 'web') return detailRecord.value.runtime || 'Web 工程'
  return '静态站点'
})

const detailAccessPath = computed(() => {
  if (!detailRecord.value) return ''
  if (detailKind.value === 'web') return `/s/${detailRecord.value.name}/`
  return `/p/${detailRecord.value.name}/`
})

function matchService(record) {
  const text = keyword.value.trim().toLowerCase()
  const haystack = `${record.name || ''} ${record.description || ''}`.toLowerCase()
  if (text && !haystack.includes(text)) {
    return false
  }
  if (statusFilter.value === 'missing') return canOpenAgentHelp(record.agent_md)
  if (statusFilter.value !== 'all' && record.status !== statusFilter.value) {
    return false
  }
  return true
}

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

function agentDocText(status) {
  if (status === 'present') return '已有'
  if (status === 'missing') return '缺失'
  if (status === 'no_repo') return '无仓库'
  return '未核对'
}

function serviceIntro(record) {
  const text = String(record?.description || '').trim()
  return text || '暂无服务介绍'
}

function canOpenAgentHelp(status) {
  return status === 'missing' || status === 'no_repo'
}

function canOpenAgentDoc(status) {
  return status === 'present' || canOpenAgentHelp(status)
}

function openAgentHelp(record) {
  if (!canOpenAgentHelp(record.agent_md)) {
    return
  }
  agentHelpOpen.value = true
}

function openAgentDoc(record, kind) {
  if (canOpenAgentHelp(record.agent_md)) {
    openAgentHelp(record)
    return
  }
  if (record.agent_md === 'present') {
    openDetail(record, kind)
  }
}

async function openDetail(record, kind) {
  detailKind.value = kind
  detailRecord.value = record
  detailOpen.value = true
  agentDoc.value = { filename: '', content: '' }
  agentDocError.value = ''
  if (canOpenAgentHelp(record.agent_md)) {
    return
  }
  agentDocLoading.value = true
  try {
    const payload = kind === 'web'
      ? await fetchWebAgentDoc(record.name)
      : await fetchSiteAgentDoc(record.id)
    agentDoc.value = {
      filename: payload.filename || '',
      content: payload.content || '',
    }
  } catch (error) {
    agentDocError.value = error.message
  } finally {
    agentDocLoading.value = false
  }
}

function siteKey(record) {
  return `site-${record.id}`
}

function webKey(record) {
  return `web-${record.name}`
}

async function load() {
  loading.value = true
  sitesLoading.value = true
  webLoading.value = true
  errorText.value = ''
  const siteTask = fetchAdminSites()
    .then((rows) => {
      sites.value = rows.map((row) => ({ ...row, agent_md: row.agent_md || 'unknown' }))
    })
    .catch((error) => {
      errorText.value = error.message
    })
    .finally(() => {
      sitesLoading.value = false
    })
  const webTask = fetchWebapps()
    .then((rows) => {
      webapps.value = rows.map((row) => ({ ...row, agent_md: row.agent_md || 'unknown' }))
    })
    .catch((error) => {
      errorText.value = error.message
    })
    .finally(() => {
      webLoading.value = false
    })
  await Promise.all([siteTask, webTask])
  loading.value = false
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

async function openSite(record) {
  const path = `/p/${record.name}/`
  const popup = window.open('', '_blank')
  try {
    await issueAccess(path)
    if (popup) {
      popup.location.href = path
    } else {
      window.location.href = path
    }
  } catch (error) {
    popup?.close()
    errorText.value = error.message
  }
}

function openWeb(record) {
  window.open(`/s/${record.name}/`, '_blank')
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
.services-page {
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.page-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
}

.page-head p {
  margin: 0;
  color: rgba(0, 0, 0, 0.45);
}

.page-alert {
  margin: 0;
}

.stats {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 12px;
}

.stat-card {
  text-align: left;
  cursor: pointer;
  color: var(--ink);
  padding: 16px 18px;
  background: #fff;
  border: 1px solid #eef0f3;
  border-radius: 12px;
  box-shadow: 0 1px 2px rgba(15, 23, 42, 0.04);
}

.stats .stat-card:hover, .stats .stat-card[aria-pressed="true"] {
  border-color: #8eaffc;
  background: #f0f5ff;
}

.stat-card span {
  display: block;
  color: rgba(0, 0, 0, 0.45);
  font-size: 13px;
}

.stat-card strong {
  display: block;
  margin-top: 8px;
  font-size: 28px;
  line-height: 1;
  font-weight: 650;
}

.stat-card.running strong {
  color: #389e0d;
}

.stat-card.stopped strong {
  color: rgba(0, 0, 0, 0.65);
}

.stat-card.missing strong {
  color: #d46b08;
}

.toolbar {
  padding: 12px 16px;
  border: 1px solid var(--line);
  border-radius: 14px;
  background: white;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
}

.search {
  width: min(320px, 100%);
}

.panel {
  padding: 18px;
  background: #fff;
  border: 1px solid #eef0f3;
  border-radius: 12px;
  box-shadow: 0 1px 2px rgba(15, 23, 42, 0.04);
}

.panel-head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  margin-bottom: 12px;
}

.panel-head h2 {
  margin: 0;
  font-size: 16px;
  font-weight: 650;
}

.panel-head p {
  margin: 4px 0 0;
  color: rgba(0, 0, 0, 0.45);
  font-size: 13px;
}

.service-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.service-card {
  display: grid;
  grid-template-columns: minmax(240px, 1fr) 84px 148px auto;
  align-items: center;
  gap: 12px;
  padding: 14px 16px;
  border: 1px solid #f0f2f5;
  border-radius: 10px;
  background: #fafbfc;
}

.service-card:hover {
  border-color: #d6e4ff;
  background: #fff;
}

.service-card.stopped {
  background: #f7f8fa;
}

.service-title {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
}

.service-title strong {
  font-size: 15px;
}

.kind-chip {
  padding: 1px 8px;
  border-radius: 999px;
  background: #f0f2f5;
  color: rgba(0, 0, 0, 0.55);
  font-size: 12px;
}

.service-desc {
  margin: 6px 0 0 16px;
  color: rgba(0, 0, 0, 0.65);
  font-size: 13px;
}

.service-meta {
  margin: 4px 0 0 16px;
  color: rgba(0, 0, 0, 0.45);
  font-size: 13px;
}

.status-dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: #bfbfbf;
  flex: none;
}

.status-dot.running {
  background: #52c41a;
}

.status-dot.failed {
  background: #ff4d4f;
}

.status-pill,
.doc-chip {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  height: 24px;
  padding: 0 8px;
  border-radius: 999px;
  border: 0;
  font-size: 12px;
  line-height: 24px;
  white-space: nowrap;
}

.status-pill {
  background: #f5f5f5;
  color: rgba(0, 0, 0, 0.65);
}

.status-pill.running {
  background: #f6ffed;
  color: #389e0d;
}

.status-pill.failed {
  background: #fff2f0;
  color: #cf1322;
}

.doc-chip {
  background: #f5f5f5;
  color: rgba(0, 0, 0, 0.65);
}

.doc-chip.present {
  background: #f6ffed;
  color: #389e0d;
}

.doc-chip.missing,
.doc-chip.no_repo {
  background: #fff7e6;
  color: #d46b08;
}

.doc-chip.clickable {
  cursor: pointer;
}

.doc-chip.clickable:hover {
  filter: brightness(0.97);
}

.actions {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
}

.detail-block + .detail-block {
  margin-top: 20px;
}

.detail-block h3 {
  margin: 0 0 8px;
  font-size: 15px;
  font-weight: 650;
}

.detail-intro {
  margin: 0;
  color: rgba(0, 0, 0, 0.75);
  line-height: 1.7;
}

.detail-head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 12px;
}

.detail-head span {
  color: rgba(0, 0, 0, 0.45);
  font-size: 13px;
}

.agent-source {
  margin: 0;
  padding: 14px 16px;
  max-height: 52vh;
  overflow: auto;
  border: 1px solid #f0f2f5;
  border-radius: 10px;
  background: #fafbfc;
  color: rgba(0, 0, 0, 0.85);
  font-size: 13px;
  line-height: 1.7;
  white-space: pre-wrap;
  word-break: break-word;
}

.agent-missing {
  padding: 4px 0;
}

.help-lead {
  margin-bottom: 12px;
}

.help-list {
  margin: 0;
  padding-left: 20px;
}

.help-list li + li {
  margin-top: 8px;
}

@media (max-width: 1220px) {
  .service-card {
    grid-template-columns: minmax(0, 1fr) auto;
  }

  .status-pill,
  .doc-chip,
  .actions {
    grid-column: 2;
  }

  .service-main {
    grid-row: 1 / span 3;
  }
}

@media (max-width: 960px) {
  .stats {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .service-card {
    grid-template-columns: 1fr;
  }

  .status-pill,
  .doc-chip,
  .actions {
    grid-column: 1;
    justify-content: flex-start;
  }

  .service-main {
    grid-row: auto;
  }
}

@media (max-width: 600px) {
  .panel, .stat-card, .service-card { padding: 12px; }
  .service-card { grid-template-columns: auto minmax(0, 1fr); gap: 10px; }
  .service-main, .actions { grid-column: 1 / -1; }
  .doc-chip { grid-column: 2; justify-self: start; }
  .actions, .service-title { flex-wrap: wrap; }
  .actions :deep(.ant-btn) { min-height: 32px; }
  .toolbar :deep(.ant-segmented) { max-width: 100%; overflow-x: auto; }
  .search { width: 100%; }
}
</style>
