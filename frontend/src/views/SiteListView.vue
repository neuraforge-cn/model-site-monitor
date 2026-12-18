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
          <a class="entry" :href="site.public_url">
            <span class="name">{{ site.name }}</span>
            <span class="url">{{ site.public_url }}</span>
          </a>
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
let timer = 0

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

onMounted(() => {
  load()
  timer = window.setInterval(load, 5000)
})

onUnmounted(() => {
  window.clearInterval(timer)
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
  gap: 6px;
  min-height: 72px;
  padding: 16px;
  border-radius: 12px;
  background: #fff;
  box-shadow: 0 1px 2px rgba(31, 35, 41, 0.08);
  text-decoration: none;
  color: inherit;
}

.entry:active {
  background: #f0f5ff;
}

.name {
  font-size: 17px;
  font-weight: 600;
  line-height: 1.4;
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
}

@media (min-width: 1100px) {
  .list {
    grid-template-columns: repeat(3, minmax(0, 1fr));
  }
}
</style>
