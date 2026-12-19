<template>
  <section>
    <div class="page-head">
      <a-typography-title :level="4">监测概览</a-typography-title>
      <a-button type="primary" :loading="scanning" @click="scan">立即扫描</a-button>
    </div>
    <a-alert v-if="errorText" class="block" type="error" :message="errorText" show-icon />
    <a-alert v-if="message" class="block" type="success" :message="message" show-icon />
    <a-row v-if="overview" :gutter="[16, 16]">
      <a-col v-for="item in cards" :key="item.title" :xs="24" :sm="12" :lg="8">
        <a-card>
          <a-statistic :title="item.title" :value="item.value" />
        </a-card>
      </a-col>
    </a-row>
    <a-typography-paragraph v-if="overview" class="meta" type="secondary">
      最近扫描：{{ formatTime(overview.last_scan_at) }} · 间隔 {{ overview.scan_interval_seconds }} 秒
    </a-typography-paragraph>
  </section>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import { fetchOverview, scanNow } from '../../api'
import { formatSize } from '../../format'

const overview = ref(null)
const errorText = ref('')
const message = ref('')
const scanning = ref(false)

const cards = computed(() => {
  if (!overview.value) {
    return []
  }
  return [
    { title: '静态站点', value: overview.value.site_count },
    { title: 'Web 工程', value: overview.value.web_count },
    { title: '运行中 Web', value: overview.value.running_web },
    { title: '文件数', value: overview.value.file_count },
    { title: '模型文件', value: overview.value.model_count },
    { title: '占用空间', value: formatSize(overview.value.total_bytes) },
  ]
})

function formatTime(value) {
  if (!value) {
    return '尚未扫描'
  }
  return String(value).replace('T', ' ').slice(0, 19)
}

async function load() {
  try {
    overview.value = await fetchOverview()
    errorText.value = ''
  } catch (error) {
    errorText.value = error.message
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
.page-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  margin-bottom: 16px;
}

.page-head :deep(h4) {
  margin: 0;
}

.block {
  margin-bottom: 16px;
}

.meta {
  margin-top: 16px;
}
</style>
