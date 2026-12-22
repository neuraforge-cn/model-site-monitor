<template>
  <section class="dashboard">
    <div class="page-head">
      <div class="scan-time" v-if="overview">
        <span>最近扫描 {{ formatTime(overview.last_scan_at) }}</span>
        <span>自动扫描间隔 {{ overview.scan_interval_seconds }} 秒</span>
      </div>
      <span v-else>静态站点扫描</span>
      <a-button type="primary" :loading="scanning" @click="scan">
        <template #icon><AdminIcon v-if="!scanning" name="scan" /></template>立即扫描
      </a-button>
    </div>
    <a-alert v-if="errorText" class="block" type="error" :message="errorText" show-icon />
    <a-alert v-if="message" class="block" type="success" :message="message" show-icon />
    <a-skeleton v-if="!overview && !errorText" active />
    <template v-if="overview">
      <div class="metrics">
        <router-link v-for="item in cards" :key="item.title" class="metric surface" :to="item.to">
          <span class="symbol" :class="item.icon"><AdminIcon :name="item.icon" /></span>
          <span>{{ item.title }}</span>
          <strong>{{ item.value }}</strong>
          <small>{{ item.note }}</small>
        </router-link>
      </div>
      <a-alert v-if="detailError" type="warning" :message="detailError" show-icon />
      <div v-else class="breakdown">
        <article class="surface">
          <header><h2>服务运行状态</h2><router-link to="/admin/services">管理服务 →</router-link></header>
          <div class="distribution">
            <div class="donut" :style="{ background: ring }">
              <div><strong>{{ services.length }}</strong>全部服务</div>
            </div>
            <ul>
              <li v-for="state in states" :key="state.label">
                <i :style="{ background: state.color }"></i>{{ state.label }}<b>{{ state.count }}</b>
              </li>
            </ul>
          </div>
        </article>
        <article class="surface">
          <header><h2>静态站点空间占用</h2><router-link to="/admin/assets">查看文件 →</router-link></header>
          <div v-if="largest.length" class="ranking">
            <router-link v-for="site in largest" :key="site.id" :to="{path:'/admin/assets',query:{site:site.id}}">
              <span>{{ site.name }}</span><b>{{ formatSize(site.total_bytes) }}</b>
              <div class="track"><div :style="{ width: `${100 * site.total_bytes / (largest[0].total_bytes || 1)}%` }"></div></div>
            </router-link>
          </div>
          <a-empty v-else description="暂无静态站点" />
        </article>
      </div>
      <article v-if="!detailError" class="surface">
        <header><h2>服务一览</h2><router-link to="/admin/services">查看详情 →</router-link></header>
        <div v-if="services.length" class="service-grid">
          <div v-for="row in services" :key="row.key" class="service">
            <AdminIcon :name="row.runtime ? 'services' : 'web'" />
            <span>{{ row.name }}<small>{{ row.runtime || '静态站点' }}</small></span>
            <span class="status"><i :style="{background: row.state.color}"></i>{{ row.state.label }}</span>
          </div>
        </div>
        <a-empty v-else description="暂无服务" />
      </article>
    </template>
  </section>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import { fetchAdminSites, fetchOverview, fetchWebapps, scanNow } from '../../api'
import { formatSize } from '../../format'
import AdminIcon from './AdminIcon.vue'

const overview = ref(null)
const errorText = ref('')
const message = ref('')
const scanning = ref(false)
const sites = ref([])
const apps = ref([])
const detailError = ref('')
const statuses = {
  running: { label: '运行中', color: '#0d9984' },
  stopped: { label: '已停止', color: '#94a5bf' },
  failed: { label: '启动失败', color: '#e35353' },
}
const services = computed(() => [...sites.value, ...apps.value].map(row => ({
  ...row,
  key: row.runtime ? `web-${row.name}` : `site-${row.id}`,
  state: statuses[row.status] || statuses.failed,
})))
const states = computed(() => Object.values(statuses).map(state => ({
  ...state, count: services.value.filter(row => row.state === state).length,
})))
const ring = computed(() => {
  if (!services.value.length) return '#edf1f7'
  let end = 0
  const stops = states.value.map(state => {
    const start = end
    end += state.count * 100 / services.value.length
    return `${state.color} ${start}% ${end}%`
  })
  return `conic-gradient(${stops.join(',')})`
})
const largest = computed(() => [...sites.value].sort((a, b) => b.total_bytes - a.total_bytes).slice(0, 5))

const cards = computed(() => {
  if (!overview.value) {
    return []
  }
  const data = overview.value
  return [
    { title: '静态站点', value: data.site_count, icon: 'web', note: '查看站点 →', to: '/admin/services' },
    { title: 'Web 工程', value: data.web_count, icon: 'services', note: `${data.running_web} 个运行中`, to: '/admin/services' },
    { title: '静态文件', value: data.file_count, icon: 'assets', note: `含 ${data.model_count} 个模型文件`, to: '/admin/assets' },
    { title: '占用空间', value: formatSize(data.total_bytes), icon: 'storage', note: '静态站点合计', to: '/admin/assets' },
  ]
})

function formatTime(value) {
  if (!value) {
    return '尚未扫描'
  }
  return String(value).replace('T', ' ').slice(0, 19)
}

async function load() {
  const [summary, details] = await Promise.allSettled([
    fetchOverview(), Promise.all([fetchAdminSites(), fetchWebapps()]),
  ])
  errorText.value = summary.status === 'rejected' ? summary.reason.message : ''
  if (summary.status === 'fulfilled') overview.value = summary.value
  detailError.value = details.status === 'rejected' ? `服务明细加载失败：${details.reason.message}` : ''
  if (details.status === 'fulfilled') {
    sites.value = details.value[0]
    apps.value = details.value[1]
  }
}

async function scan() {
  message.value = ''
  scanning.value = true
  try {
    const result = await scanNow()
    message.value = `扫描完成，识别到 ${result.site_count} 个站点`
    await load()
  } catch (error) {
    errorText.value = error.message
  } finally {
    scanning.value = false
  }
}

onMounted(load)
</script>

<style scoped>
.dashboard { display: grid; gap: 20px; grid-template-columns: minmax(0, 1fr); color: var(--ink); }
.surface {
  background: white;
  border: 1px solid var(--line);
  border-radius: 14px;
  padding: 22px;
  min-width: 0;
  box-shadow: 0 3px 10px #18376505;
}
.metrics, .breakdown, .service-grid { display: grid; gap: 16px; }
.metrics { grid-template-columns: repeat(4, minmax(0, 1fr)); }
.metric { display: grid; position: relative; color: var(--muted); gap: 8px; }
.metric:hover { border-color: #a1bbff; box-shadow: 0 6px 20px #2459da0d; }
.symbol {
  position: absolute;
  top: 18px;
  right: 18px;
  padding: 9px;
  display: flex;
  border-radius: 11px;
  color: #2459da;
  background: #eaf1ff;
}
.services { background: #ddf7f1; color: #08796e; }
.assets { background: #f0ebff; color: #7652cd; }
.storage { background: #fff2dc; color: #af6612; }
strong { color: var(--ink); font-size: clamp(24px, 2vw, 32px); font-variant-numeric: tabular-nums; }
small { display: block; color: var(--muted); font-size: 12px; }
.breakdown { grid-template-columns: 4fr 5fr; }
header, .page-head { display: flex; justify-content: space-between; align-items: center; gap: 10px; }
h2 { margin: 0; font-size: 16px; }
header a { font-size: 13px; }
.distribution {
  display: flex;
  align-items: center;
  justify-content: space-around;
  gap: 24px;
  min-height: 216px;
}
.donut { width: min(44%, 166px); aspect-ratio: 1; border-radius: 50%; padding: 16px; }
.donut div {
  height: 100%;
  background: white;
  border-radius: 50%;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  color: var(--muted);
  font-size: 12px;
}
ul { flex: 1; max-width: 190px; margin: 0; padding: 0; }
li, .status, .service { display: flex; align-items: center; gap: 9px; }
li { padding: 12px 0; }
li + li { border-top: 1px solid #edf1f7; }
li b, .status { margin-left: auto; white-space: nowrap; }
i { display: inline-block; width: 8px; height: 8px; border-radius: 50%; }
.ranking { display: grid; gap: 12px; margin-top: 20px; }
.ranking a { display: grid; grid-template-columns: 1fr auto; gap: 5px; color: var(--ink); font-size: 13px; }
.ranking a:hover { color: #2459da; }
.ranking b { font-weight: 500; color: var(--muted); }
.track { grid-column: 1/-1; background: #eef3fa; border-radius: 4px; }
.track div { height: 6px; background: #4878ee; border-radius: inherit; }
.service-grid { grid-template-columns: repeat(auto-fit, minmax(min(100%, 310px), 1fr)); gap: 0 26px; margin-top: 14px; }
.service { border-top: 1px solid #edf1f7; padding: 14px 0; }
.service svg { flex: none; color: #647996; }
.status { font-size: 13px; }
.ranking span, .service span { overflow-wrap: anywhere; }
.page-head {
  color: var(--muted);
  font-size: 13px;
}
.scan-time { display: flex; flex-wrap: wrap; gap: 6px 24px; }
.page-head :deep(button) { display: inline-flex; align-items: center; gap: 6px; }
@media (max-width: 1120px) {
  .metrics { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .breakdown { grid-template-columns: minmax(0, 1fr); }
  .distribution { justify-content: center; gap: 10%; min-height: 190px; }
}
@media (max-width: 600px) {
  .dashboard, .metrics, .breakdown { gap: 12px; }
  .surface { padding: 15px; }
  .metric { gap: 5px; }
  .symbol { padding: 4px; right: 10px; top: 12px; }
  .symbol svg { width: 16px; height: 16px; }
  .scan-time { font-size: 12px; }
  .distribution { min-height: 156px; gap: 6%; }
  .donut { padding: 11px; }
  strong { font-size: 21px; }
}
</style>
