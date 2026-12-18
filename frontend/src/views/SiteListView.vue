<template>
  <div class="page">
    <header class="header">
      <h1>模型站点</h1>
    </header>
    <main class="content">
      <p v-if="errorText" class="hint error">{{ errorText }}</p>
      <p v-else-if="loaded && sites.length === 0" class="hint">还没有可访问的项目</p>
      <ul v-else class="list">
        <li v-for="site in sites" :key="site.id">
          <article class="entry">
            <h2 class="name">{{ site.name }}</h2>
            <p class="desc">{{ site.description || '暂无描述' }}</p>
            <div v-for="entry in site.entries" :key="entry.url" class="link">
              <a class="url" :href="entry.url">{{ entry.url }}</a>
              <div class="actions">
                <a class="open" :href="entry.url">{{ entry.name }}</a>
                <button type="button" class="copy" @click="copyLink(entry.url)">
                  {{ copiedKey === entry.url ? '已复制' : '复制链接' }}
                </button>
              </div>
            </div>
          </article>
        </li>
      </ul>
    </main>
  </div>
</template>

<script setup>
import { onMounted, onUnmounted, ref } from 'vue'
import { fetchSites } from '../api'

const sites = ref([])
const loaded = ref(false)
const errorText = ref('')
const copiedKey = ref('')
let timer = 0
let copiedTimer = 0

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
    errorText.value = '复制失败，请长按链接手动复制'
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
.page {
  min-height: 100vh;
  min-height: 100dvh;
  padding-bottom: env(safe-area-inset-bottom);
}

.header {
  padding: calc(14px + env(safe-area-inset-top)) 16px 14px;
  background: #1677ff;
  color: #fff;
}

.header h1 {
  margin: 0;
  font-size: 18px;
  font-weight: 600;
  line-height: 1.4;
}

.content {
  width: min(960px, 100%);
  margin: 0 auto;
  padding: 12px;
  box-sizing: border-box;
}

.list {
  list-style: none;
  margin: 0;
  padding: 0;
  display: grid;
  grid-template-columns: 1fr;
  gap: 12px;
}

.entry {
  display: flex;
  flex-direction: column;
  gap: 8px;
  min-height: 72px;
  padding: 16px;
  border-radius: 12px;
  background: #fff;
  box-shadow: 0 1px 2px rgba(31, 35, 41, 0.08);
}

.name {
  margin: 0;
  font-size: 17px;
  font-weight: 600;
  line-height: 1.4;
  color: #1f2329;
  overflow-wrap: anywhere;
}

.link {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.open,
.copy {
  min-height: 44px;
  border: 0;
  border-radius: 8px;
  padding: 0 16px;
  font-size: 15px;
  line-height: 44px;
  text-align: center;
  text-decoration: none;
}

.open {
  flex: 1;
  background: #1677ff;
  color: #fff;
}

.copy {
  background: #e8f1ff;
  color: #1677ff;
}

.desc {
  margin: 0;
  color: #5c6370;
  font-size: 14px;
  line-height: 1.5;
  display: -webkit-box;
  -webkit-line-clamp: 3;
  -webkit-box-orient: vertical;
  overflow: hidden;
  overflow-wrap: anywhere;
}

.url {
  font-size: 13px;
  line-height: 1.5;
  color: #1677ff;
  overflow-wrap: anywhere;
}

.hint {
  margin: 48px 8px;
  text-align: center;
  font-size: 15px;
  line-height: 1.6;
  color: #8c8c8c;
}

.error {
  color: #cf1322;
}

@media (min-width: 768px) {
  .content {
    padding: 24px;
  }

  .list {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .open,
  .copy {
    flex: 0 0 auto;
    min-width: 112px;
  }
}

@media (min-width: 1100px) {
  .list {
    grid-template-columns: repeat(3, minmax(0, 1fr));
  }
}
</style>
