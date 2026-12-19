<template>
  <div class="shell">
    <aside class="rail">
      <div class="brand">
        <svg class="mark" viewBox="0 0 36 36" aria-hidden="true">
          <rect x="5" y="7" width="26" height="22" stroke="currentColor" stroke-width="1.5" />
          <path d="M18 7v22" stroke="currentColor" stroke-width="1.5" />
        </svg>
        <div>
          <strong>服务站点</strong>
          <span>服务门户</span>
        </div>
      </div>
      <nav v-if="sites.length" class="nav" aria-label="服务">
        <a v-for="site in sites" :key="site.id" :href="'#site-' + site.id">
          <span>{{ present(site).title }}</span>
          <em>{{ site.entries.length }}</em>
        </a>
      </nav>
    </aside>

    <main class="canvas">
      <header class="intro">
        <h1>服务目录</h1>
        <p v-if="loaded && !errorText" class="lead">{{ sites.length }} 个已发布服务</p>
      </header>

      <p v-if="errorText" class="state error">{{ errorText }}</p>
      <p v-else-if="loaded && sites.length === 0" class="state">还没有发布的服务</p>
      <p v-if="copyError" class="state error">{{ copyError }}</p>

      <section v-for="site in sites" :id="'site-' + site.id" :key="site.id" class="project">
        <header class="project-head">
          <div>
            <p v-if="catalog(site)" class="code">{{ catalog(site) }}</p>
            <div class="title-row">
              <h2>{{ present(site).title }}</h2>
              <p class="count">{{ site.entries.length }} 个入口</p>
            </div>
            <p v-if="present(site).subtitle" class="subtitle">{{ present(site).subtitle }}</p>
            <p v-if="publishedText(site)" class="published">{{ publishedText(site) }}</p>
          </div>
        </header>

        <ol class="directory">
          <li v-for="(entry, index) in site.entries" :key="entry.url">
            <span class="index">{{ pad(index) }}</span>
            <a class="meta" :href="entry.url">
              <span class="entry-name">{{ entryLabel(entry, site.entries) }}</span>
              <span class="path" :title="entry.url">{{ entryPath(entry.url) }}</span>
            </a>
            <button type="button" class="copy" @click="copyLink(entry.url)">
              {{ copiedKey === entry.url ? '已复制' : '复制链接' }}
            </button>
          </li>
        </ol>
      </section>
    </main>
  </div>
</template>

<script setup>
import { onMounted, onUnmounted, ref } from 'vue'
import { fetchSites } from '../api'

const sites = ref([])
const loaded = ref(false)
const errorText = ref('')
const copyError = ref('')
const copiedKey = ref('')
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
  if (site.status && site.status !== 'running') parts.push('未就绪')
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

async function copyLink(url) {
  copyError.value = ''
  try {
    if (navigator.clipboard && window.isSecureContext) {
      await navigator.clipboard.writeText(url)
    } else {
      copyWithInput(url)
    }
    copiedKey.value = url
    window.clearTimeout(copiedTimer)
    copiedTimer = window.setTimeout(() => {
      copiedKey.value = ''
    }, 2000)
  } catch (error) {
    copyError.value = '复制失败，请长按链接手动复制'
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

onMounted(() => {
  load()
  timer = window.setInterval(load, 5000)
})

onUnmounted(() => {
  window.clearInterval(timer)
  window.clearTimeout(copiedTimer)
})
</script>

<style scoped>
.shell {
  min-height: 100vh;
  min-height: 100dvh;
  display: grid;
  grid-template-columns: 248px minmax(0, 1fr);
}

.rail {
  position: sticky;
  top: 0;
  display: flex;
  flex-direction: column;
  gap: 28px;
  box-sizing: border-box;
  height: 100vh;
  height: 100dvh;
  padding: 28px 20px;
  background: #12181f;
  color: #f3eee6;
}

.brand {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 0 8px;
}

.mark {
  width: 36px;
  height: 36px;
  flex: none;
  color: #c6a36a;
}

.brand strong,
.brand span {
  display: block;
}

.brand strong {
  font-size: 16px;
  font-weight: 650;
  letter-spacing: 0.04em;
  line-height: 1.3;
}

.brand span {
  margin-top: 2px;
  color: rgba(243, 238, 230, 0.62);
  font-size: 12px;
  letter-spacing: 0.16em;
}

.nav {
  display: flex;
  flex-direction: column;
  min-height: 0;
  overflow: auto;
}

.nav a {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 11px 8px;
  border-top: 1px solid rgba(243, 238, 230, 0.08);
  color: rgba(243, 238, 230, 0.78);
  font-size: 13px;
  line-height: 1.4;
  text-decoration: none;
}

.nav a:hover {
  color: #f3eee6;
}

.nav span {
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.nav em {
  flex: none;
  color: #c6a36a;
  font-style: normal;
  font-size: 12px;
  font-variant-numeric: tabular-nums;
}

.canvas {
  box-sizing: border-box;
  width: min(920px, 100%);
  padding: 36px 48px 72px;
}

.intro {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 16px;
  margin-bottom: 20px;
}

h1 {
  margin: 0;
  color: #17202a;
  font-size: 22px;
  font-weight: 650;
  letter-spacing: 0.02em;
  line-height: 1.3;
}

.lead {
  margin: 0;
  color: #8d867c;
  font-size: 13px;
}

.project {
  scroll-margin-top: 24px;
  background: #fffdfb;
  border: 1px solid #e5ddd2;
  border-radius: 2px;
  padding: 22px 28px 8px;
}

.project + .project {
  margin-top: 16px;
}

.code {
  margin: 0;
  color: #8a6232;
  font-size: 12px;
  font-weight: 650;
  letter-spacing: 0.14em;
  text-transform: uppercase;
}

.title-row {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 16px;
  margin-top: 4px;
}

.project-head h2 {
  margin: 0;
  font-size: 24px;
  font-weight: 650;
  letter-spacing: -0.02em;
  line-height: 1.35;
}

.count {
  flex: none;
  margin: 0;
  color: #8d867c;
  font-size: 12px;
}

.subtitle {
  display: -webkit-box;
  margin: 8px 0 0;
  overflow: hidden;
  color: #5e584f;
  font-size: 14px;
  line-height: 1.6;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
}

.published {
  margin: 8px 0 0;
  color: #8d867c;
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
  grid-template-columns: 36px minmax(0, 1fr) auto;
  gap: 8px 12px;
  align-items: center;
  margin: 0 -8px;
  padding: 14px 8px;
  border-top: 1px solid #eee7de;
}

.directory li:hover {
  background: #faf6f0;
}

.index {
  color: #c6a36a;
  font-size: 13px;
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
  color: #8a847b;
  font-family: Consolas, "Cascadia Mono", "Sarasa Mono SC", monospace;
  font-size: 12px;
  line-height: 1.4;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.copy {
  border: 0;
  padding: 8px 0;
  background: transparent;
  color: #6f695f;
  font: inherit;
  font-size: 13px;
  line-height: 1;
  cursor: pointer;
}

.directory li:hover .entry-name,
.copy:hover {
  color: #8a6232;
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

@media (max-width: 860px) {
  .shell {
    grid-template-columns: 1fr;
  }

  .rail {
    position: sticky;
    z-index: 2;
    gap: 14px;
    height: auto;
    padding: calc(14px + env(safe-area-inset-top)) 16px 12px;
  }

  .nav {
    flex-direction: row;
    overflow-x: auto;
    border-top: 1px solid rgba(243, 238, 230, 0.08);
  }

  .nav a {
    flex: none;
    max-width: 180px;
    border-top: 0;
    border-right: 1px solid rgba(243, 238, 230, 0.08);
  }

  .canvas {
    width: 100%;
    padding: 20px 16px calc(28px + env(safe-area-inset-bottom));
  }

  .project {
    scroll-margin-top: 132px;
    padding: 18px 16px 8px;
  }

  .project-head h2 {
    font-size: 20px;
  }

  .directory li {
    grid-template-columns: 28px minmax(0, 1fr) auto;
    padding: 12px 4px;
  }

  .copy {
    min-height: 32px;
    padding: 0;
    line-height: 32px;
  }
}
</style>
