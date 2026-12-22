<template>
  <div v-if="viewerSrc" class="viewer">
    <aside class="viewer-rail">
      <button class="home" type="button" aria-label="返回首页" @click="closeViewer">
        <svg viewBox="0 0 24 24" aria-hidden="true">
          <path d="M4 11.5 12 4l8 7.5" fill="none" stroke="currentColor" stroke-width="1.8" />
          <path d="M7 10.5V20h10v-9.5" fill="none" stroke="currentColor" stroke-width="1.8" />
        </svg>
      </button>
    </aside>
    <iframe class="frame" :src="viewerSrc" :title="viewerTitle || '服务页面'"></iframe>
  </div>
  <div v-else class="shell">
    <header class="rail">
      <div class="brand">
        <PortalMark />
        <strong>服务站点</strong>
      </div>
      <div class="rail-foot">
        <a v-if="me && me.role !== 'admin'" class="admin-link" href="/admin/mcp">MCP 管理</a>
        <a v-if="me && me.role === 'admin'" class="admin-link" href="/admin">管理后台</a>
        <span v-if="me" class="account">{{ me.username }}</span>
        <button v-if="me" type="button" class="logout" @click="onLogout">退出登录</button>
      </div>
    </header>

    <main class="canvas">
      <header class="intro">
        <h1>服务目录</h1>
        <a-input v-model:value="keyword" class="search" size="large" allow-clear
          aria-label="搜索服务" placeholder="搜索服务名称、说明或入口">
          <template #prefix>
            <svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="10" cy="10" r="7"/><path d="m15 15 6 6"/></svg>
          </template>
        </a-input>
      </header>

      <div class="filters">
        <nav class="nav" aria-label="服务类型">
          <button v-for="tab in tabs" :key="tab.key" type="button" :aria-pressed="kind === tab.key"
            @click="kind = tab.key">{{ tab.label }} <em>{{ tab.count }}</em></button>
        </nav>
        <select v-model="sort" aria-label="服务排序">
          <option value="default">默认排序</option>
          <option value="latest">最近发布</option>
          <option value="name">名称排序</option>
        </select>
      </div>
      <p v-if="errorText" class="state error" role="alert">{{ errorText }}</p>
      <p v-else-if="!loaded" class="state" role="status">正在加载服务…</p>
      <p v-else-if="loaded && sites.length === 0" class="state">还没有发布的服务</p>
      <p v-else-if="!visibleSites.length" class="state" role="status">
        没有匹配的服务 <a-button type="link" @click="keyword = ''; kind = 'all'">清除筛选</a-button>
      </p>

      <section v-for="site in visibleSites" :id="'site-' + site.id" :key="site.id" class="project" :class="{ web: site.kind === 'web' }">
        <header class="project-head">
          <svg class="service-icon" viewBox="0 0 24 24" aria-hidden="true">
            <path v-if="site.kind === 'web'" d="m7 7-5 5 5 5m10-10 5 5-5 5m-3-14-4 18"/>
            <g v-else><rect x="2" y="4" width="20" height="16" rx="3"/><path d="M2 9h20M6 6.5h.1M9 6.5h.1M7 13h10M7 16h6"/></g>
          </svg>
          <span class="code">{{ site.kind === 'web' ? 'Web 工程' : '静态站点' }}</span>
          <span v-if="site.status && site.status !== 'running'" class="error">未就绪</span>
          <span class="count">{{ site.entries.length }} 个入口</span>
        </header>
        <h2>{{ present(site).title }}</h2>
        <p v-if="catalog(site)" class="slug">{{ catalog(site) }}</p>
        <p v-if="present(site).subtitle" class="subtitle">{{ present(site).subtitle }}</p>
        <p class="published">{{ publishedText(site) }}</p>

        <ol class="directory">
          <li v-for="(entry, index) in site.entries" :key="entry.url">
            <span class="index">{{ site.entries.length > 1 ? pad(index) : '→' }}</span>
            <a class="meta" :href="entry.url" @click="openEntry($event, site, entry)">
              <span class="entry-name">{{ entryLabel(entry, site.entries) }}</span>
              <span class="path" :title="entry.url">{{ entryPath(entry.url) }}</span>
            </a>
            <button type="button" class="copy" :aria-label="`分享 ${site.name} ${entry.name}`" @click="openShare(entry.url)">
              <svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="6" cy="12" r="3"/><circle cx="18" cy="5" r="3"/><circle cx="18" cy="19" r="3"/><path d="m9 10.5 6-4m-6 7 6 4"/></svg>
              {{ copiedKey === entry.url ? '已分享' : '分享' }}
            </button>
          </li>
        </ol>
      </section>
    </main>

    <a-modal v-model:open="shareOpen" title="分享链接" :footer="null" :width="560">
      <p class="share-lead">选择分享有效期后生成链接并复制。</p>
      <a-radio-group v-model:value="shareTtl" class="share-ttl">
        <a-radio v-for="item in shareOptions" :key="item.value" :value="item.value">{{ item.label }}</a-radio>
      </a-radio-group>
      <a-alert
        v-if="shareMessage"
        class="share-alert"
        :type="shareCopied ? 'success' : shareUrl ? 'info' : 'error'"
        :message="shareMessage"
        show-icon
      />
      <a-input v-if="shareUrl" class="share-url" :value="shareUrl" readonly />
      <div class="share-actions">
        <a-button @click="shareOpen = false">取消</a-button>
        <a-button type="primary" :loading="shareSubmitting" @click="confirmShare">生成并复制</a-button>
      </div>
    </a-modal>
  </div>
</template>

<script setup>
import { computed, onMounted, onUnmounted, ref } from 'vue'
import PortalMark from '../PortalMark.vue'
import { useRouter } from 'vue-router'
import { fetchMe, fetchSites, issueAccess, logout } from '../api'
import { isMobileClient, servicePath } from '../open'

const router = useRouter()
const me = ref(null)
const sites = ref([])
const loaded = ref(false)
const errorText = ref('')
const keyword = ref('')
const kind = ref('all')
const sort = ref('default')
const matches = computed(() => {
  const term = keyword.value.trim().toLowerCase()
  return sites.value.filter(site => !term || [
    site.name, site.description, site.runtime,
    ...site.entries.flatMap(entry => [entryLabel(entry, site.entries), entryPath(entry.url)]),
  ].some(value => value?.toLowerCase().includes(term)))
})
const tabs = computed(() => {
  const total = matches.value.length
  const web = matches.value.filter(site => site.kind === 'web').length
  return [
    { key: 'all', label: '全部', count: total },
    { key: 'static', label: '静态站点', count: total - web },
    { key: 'web', label: 'Web 工程', count: web },
  ]
})
const visibleSites = computed(() => {
  const rows = matches.value.filter(site =>
    kind.value === 'all' || (site.kind === 'web' ? 'web' : 'static') === kind.value)
  if (sort.value === 'latest') {
    rows.sort((a, b) => (Date.parse(b.published_at) || 0) - (Date.parse(a.published_at) || 0))
  } else if (sort.value === 'name') {
    rows.sort((a, b) => present(a).title.localeCompare(present(b).title, 'zh-CN'))
  }
  return rows
})
const copiedKey = ref('')
const shareOpen = ref(false)
const shareSubmitting = ref(false)
const shareTarget = ref('')
const shareTtl = ref(7200)
const shareUrl = ref('')
const shareMessage = ref('')
const shareCopied = ref(false)
const viewerSrc = ref('')
const viewerTitle = ref('')
const shareOptions = [
  { value: 3600, label: '1 小时' },
  { value: 7200, label: '2 小时' },
  { value: 28800, label: '8 小时' },
  { value: 86400, label: '24 小时' },
  { value: 604800, label: '7 天' },
]
let timer = 0
let copiedTimer = 0

function present(site) {
  const description = (site.description || '').trim()
  const code = site.name || ''
  if (!description || description === code) {
    return { title: code, subtitle: '', code: '' }
  }
  const matched = description.match(/^(.{2,18})[:：]\s*(.+)$/)
  if (matched) {
    return { title: matched[1].trim(), subtitle: matched[2].trim(), code }
  }
  if ([...description].length <= 18) {
    return { title: description, subtitle: '', code }
  }
  return { title: code, subtitle: description, code: '' }
}

function publishedText(site) {
  const raw = site.published_at
  if (!raw) {
    return ''
  }
  const date = new Date(raw)
  if (Number.isNaN(date.getTime())) {
    return ''
  }
  const pad = (value) => String(value).padStart(2, '0')
  return `发布于 ${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())} ${pad(date.getHours())}:${pad(date.getMinutes())}`
}

function catalog(site) {
  const parts = []
  if (site.runtime === 'node') parts.push('Node')
  if (site.runtime === 'go') parts.push('Go')
  if (site.runtime === 'java') parts.push('Java')
  if (site.runtime === 'python') parts.push('Python')
  if (present(site).code) parts.push(present(site).code)
  return parts.join(' · ')
}

function entryLabel(entry, entries) {
  if (entry.name !== '进入') {
    return entry.name
  }
  return entries.length === 1 ? '首页' : '页面'
}

function pad(index) {
  return String(index + 1).padStart(2, '0')
}

function entryPath(url) {
  try {
    return new URL(url).pathname
  } catch (error) {
    return url
  }
}

async function openEntry(event, site, entry) {
  if (event.button !== 0 && event.button !== 1) {
    return
  }
  const path = servicePath(entry.url)
  if (!path.startsWith('/p/') && !path.startsWith('/s/')) {
    return
  }
  event.preventDefault()
  try {
    if (path.startsWith('/p/')) {
      await issueAccess(path)
    }
    if (event.metaKey || event.ctrlKey || event.shiftKey) {
      window.open(path, '_blank')
      return
    }
    if (isMobileClient()) {
      window.location.href = path
      return
    }
    viewerTitle.value = present(site).title
    viewerSrc.value = path
  } catch (error) {
    errorText.value = error.message
  }
}

function closeViewer() {
  viewerSrc.value = ''
  viewerTitle.value = ''
}

async function load() {
  try {
    sites.value = await fetchSites()
    errorText.value = ''
  } catch (error) {
    errorText.value = error.message
  } finally {
    loaded.value = true
  }
}

function openShare(url) {
  shareTarget.value = url
  shareTtl.value = 7200
  shareUrl.value = ''
  shareMessage.value = ''
  shareCopied.value = false
  shareOpen.value = true
}

async function confirmShare() {
  shareSubmitting.value = true
  shareMessage.value = ''
  shareCopied.value = false
  try {
    const path = servicePath(shareTarget.value)
    if (!path.startsWith('/p/') && !path.startsWith('/s/')) {
      throw new Error('入口地址不完整')
    }
    const access = await issueAccess(path, shareTtl.value, false)
    shareUrl.value = access.url
    try {
      if (navigator.clipboard && window.isSecureContext) {
        await navigator.clipboard.writeText(access.url)
      } else {
        copyWithInput(access.url)
      }
      shareCopied.value = true
      shareMessage.value = '链接已复制'
      copiedKey.value = shareTarget.value
      window.clearTimeout(copiedTimer)
      copiedTimer = window.setTimeout(() => {
        copiedKey.value = ''
      }, 2000)
    } catch (error) {
      shareMessage.value = '链接已生成，请手动复制'
    }
  } catch (error) {
    shareMessage.value = error.message || '分享失败，请稍后重试'
  } finally {
    shareSubmitting.value = false
  }
}

function copyWithInput(url) {
  const input = document.createElement('textarea')
  input.value = url
  input.setAttribute('readonly', 'readonly')
  input.style.position = 'fixed'
  input.style.left = '-9999px'
  document.body.appendChild(input)
  input.select()
  const copied = document.execCommand('copy')
  document.body.removeChild(input)
  if (!copied) {
    throw new Error('copy failed')
  }
}

async function onLogout() {
  await logout()
  await router.replace('/login')
}

onMounted(async () => {
  try {
    me.value = await fetchMe()
  } catch (error) {
    await router.replace('/login')
    return
  }
  load()
  timer = window.setInterval(load, 5000)
})

onUnmounted(() => {
  window.clearInterval(timer)
  window.clearTimeout(copiedTimer)
})
</script>

<style scoped>
.viewer {
  height: 100vh;
  height: 100dvh;
  display: grid;
  grid-template-columns: 56px minmax(0, 1fr);
  background: #12181f;
}

.viewer-rail {
  display: flex;
  justify-content: center;
  padding-top: 12px;
}

.home {
  width: 36px;
  height: 36px;
  border: 0;
  border-radius: 8px;
  background: transparent;
  color: #f3eee6;
  cursor: pointer;
}

.home:hover {
  background: rgba(243, 238, 230, 0.12);
}

.home svg {
  width: 22px;
  height: 22px;
}

.frame {
  width: 100%;
  height: 100%;
  border: 0;
  background: #fff;
}

.shell {
  min-height: 100vh;
  min-height: 100dvh;
  background: #f4f7fc;
  color: #162644;
  font-size: 14px;
}

.rail {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 15px max(5vw, (100vw - 1240px) / 2);
  background: white;
  border-bottom: 1px solid #dfe6f1;
}

.brand, .rail-foot, .filters, .project-head, .copy, .intro {
  display: flex;
  align-items: center;
  gap: 12px;
}

.brand strong {
  font-size: 18px;
  letter-spacing: 0.04em;
}

.account {
  max-width: 140px;
  overflow: hidden;
  text-overflow: ellipsis;
  border-left: 1px solid #dde3ee;
  padding-left: 20px;
  margin-left: 8px;
}

.nav { display: flex; gap: 28px; }
.filters {
  justify-content: space-between;
  border-bottom: 1px solid #dae2ee;
  margin-bottom: 22px;
}

.nav button, select, .logout, .admin-link, .copy {
  border: 0;
  padding: 8px 0;
  font: inherit;
  background: transparent;
  color: #52627c;
  cursor: pointer;
  text-decoration: none;
}

.nav button {
  padding: 15px 0;
  border-bottom: 3px solid transparent;
  margin-bottom: -1px;
  font-weight: 600;
}

.nav [aria-pressed="true"] {
  color: #2459da;
  border-color: currentColor;
}

.nav em {
  background: #e6ebf4;
  padding: 2px 7px;
  border-radius: 10px;
  font-style: normal;
  font-size: 12px;
}

.nav [aria-pressed="true"] em { background: #dce7ff; }
.admin-link { color: #2459da; font-weight: 600; }
.search { width: min(360px, 100%); border-radius: 10px; font-size: 14px; }
.search svg, .copy svg, .service-icon {
  width: 17px;
  height: 17px;
  fill: none;
  stroke: currentColor;
  stroke-width: 1.8;
  stroke-linecap: round;
  stroke-linejoin: round;
}
.search svg { color: #61728e; margin-right: 6px; }
.canvas {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 20px;
  width: min(1240px, 90%);
  margin: 0 auto;
  padding: 38px 0 72px;
}

@media (min-width: 800px) {
  .canvas {
    grid-template-columns: repeat(auto-fill, minmax(346px, 1fr));
    /* 标题和筛选栏按内容定高，仅卡片行共享高度。 */
    grid-template-rows: auto auto;
    grid-auto-rows: 1fr;
  }

  .canvas:has(> .state) { grid-template-rows: auto auto auto; }
  .project { display: flex; flex-direction: column; }
  .project .published { margin-top: auto; padding-top: 16px; }
}

.intro, .filters, .state {
  grid-column: 1 / -1;
  margin-bottom: 0;
}

.intro {
  justify-content: space-between;
}

h1 {
  margin: 0;
  font-size: 28px;
  font-weight: 700;
}

.project {
  --accent: #2459da;
  --tint: #eaf1ff;
  background: white;
  border: 1px solid #dfe6f1;
  border-radius: 16px;
  padding: 20px 22px 6px;
  box-shadow: 0 4px 14px #20396006;
  min-width: 0;
  overflow-wrap: anywhere;
  transition: box-shadow .2s, border-color .2s;
}

.project.web { --accent: #08796e; --tint: #dcf7f2; }
.project:hover, .project:focus-within {
  border-color: #b6c9ed;
  box-shadow: 0 8px 24px #20396010;
}

.service-icon {
  box-sizing: content-box;
  width: 22px;
  height: 22px;
  padding: 9px;
  border-radius: 12px;
  color: var(--accent);
  background: var(--tint);
}

.code { color: var(--accent); font-size: 13px; font-weight: 600; }
.slug { margin: 5px 0 0; color: #5d708e; font: 13px/1.5 Consolas, monospace; }

.project h2 {
  margin: 16px 0 0;
  font-size: 19px;
  font-weight: 650;
  letter-spacing: -0.02em;
  line-height: 1.35;
}

.count {
  flex: none;
  margin-left: auto;
  color: #63738c;
  font-size: 12px;
}

.subtitle {
  margin: 8px 0 0;
  color: #52627c;
  font-size: 14px;
  line-height: 1.6;
}

.published {
  margin: 16px 0 0;
  color: #697991;
  font-size: 12px;
  line-height: 1.4;
}

.directory {
  list-style: none;
  margin: 14px 0 0;
  padding: 0;
}

.directory li {
  display: grid;
  grid-template-columns: 22px minmax(0, 1fr) auto;
  gap: 8px;
  align-items: center;
  margin: 0 -8px;
  padding: 14px 8px;
  border-top: 1px solid #e8edf5;
}

.directory li:hover {
  background: #f7faff;
}

.index {
  color: var(--accent);
  font-size: 15px;
  font-variant-numeric: tabular-nums;
  letter-spacing: 0.08em;
}

.meta {
  min-width: 0;
  color: inherit;
  text-decoration: none;
}

.entry-name {
  display: block;
  color: #17202a;
  font-size: 16px;
  font-weight: 630;
  line-height: 1.4;
}

.path {
  display: block;
  margin-top: 2px;
  overflow: hidden;
  color: #63738c;
  font-family: Consolas, "Cascadia Mono", "Sarasa Mono SC", monospace;
  font-size: 12px;
  line-height: 1.4;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.copy {
  gap: 5px;
  font-size: 13px;
}

.share-lead {
  margin: 0 0 12px;
  color: #595959;
}

.share-ttl {
  display: grid;
  grid-template-columns: repeat(5, minmax(0, 1fr));
  gap: 8px;
  width: 100%;
}

.share-ttl :deep(.ant-radio-wrapper) {
  margin: 0;
  display: flex;
  align-items: center;
  justify-content: center;
  min-height: 40px;
  padding: 8px 6px;
  border: 1px solid #d9d9d9;
  border-radius: 8px;
  background: #fafafa;
  color: #262626;
  white-space: nowrap;
}

.share-ttl :deep(.ant-radio-wrapper:hover) {
  border-color: #91caff;
  background: #f0f7ff;
}

.share-ttl :deep(.ant-radio-wrapper-checked) {
  border-color: #1677ff;
  background: #e6f4ff;
  color: #1677ff;
}

.share-ttl :deep(.ant-radio) {
  display: none;
}

.share-alert,
.share-url {
  margin-top: 16px;
}

.share-actions {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
  margin-top: 20px;
}

.directory li:hover .entry-name, .logout:hover, .nav button:hover,
.copy:hover {
  color: #2459da;
}

a:focus-visible,
button:focus-visible {
  outline: 2px solid #17202a;
  outline-offset: 3px;
}

.state {
  margin: 0 0 16px;
  color: #6f695f;
  font-size: 15px;
}

.error {
  color: #9f2d2d;
}

@media (max-width: 640px) {
  .account { display: none; }
  .brand, .rail-foot { gap: 8px; }
  .brand strong { font-size: 16px; }
  .intro { flex-direction: column; align-items: stretch; }
  .search { width: 100%; }
  .filters { flex-wrap: wrap; font-size: 13px; gap: 6px; }
  .nav { gap: 12px; }
  .nav em { padding: 2px 4px; }
  .canvas { padding-top: 20px; }
  .project { padding: 16px 16px 4px; }
  h1 { font-size: 24px; }

  .share-ttl {
    grid-template-columns: repeat(3, minmax(0, 1fr));
  }
}
</style>
