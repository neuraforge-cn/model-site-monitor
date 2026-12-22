<template>
  <section>
    <a-card class="block" title="筛选文件">
      <a-form layout="inline" class="filters" :model="{ siteId, keyword, modelOnly }" @finish="search">
        <a-form-item>
          <a-select
            v-model:value="siteId"
            placeholder="请选择站点"
            style="width: 200px"
            :options="siteOptions"
          />
        </a-form-item>
        <a-form-item>
          <a-input v-model:value="keyword" allow-clear placeholder="请输入文件路径关键字" style="width: 240px" />
        </a-form-item>
        <a-form-item>
          <a-checkbox v-model:checked="modelOnly">只看模型文件</a-checkbox>
        </a-form-item>
        <a-form-item>
          <a-button type="primary" html-type="submit" :loading="loading">查询</a-button>
        </a-form-item>
      </a-form>
    </a-card>
    <a-alert v-if="errorText" class="block" type="error" :message="errorText" show-icon />
    <a-card title="站点文件">
      <a-table
        row-key="id"
        :columns="columns"
        :data-source="page.records"
        :loading="loading"
        :pagination="pagination"
        :locale="{ emptyText: '没有符合条件的文件' }"
        :scroll="{ x: 720 }"
        @change="onTableChange"
      >
        <template #bodyCell="{ column, record }">
          <template v-if="column.key === 'type'">
            <a-tag :color="record.is_model ? 'blue' : 'default'">{{ record.is_model ? '模型' : '文件' }}</a-tag>
          </template>
          <template v-else-if="column.key === 'size'">{{ formatSize(record.size_bytes) }}</template>
          <template v-else-if="column.key === 'modified_at'">{{ formatTime(record.modified_at) }}</template>
        </template>
      </a-table>
    </a-card>
  </section>
</template>

<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import { useRoute } from 'vue-router'
import { fetchAdminAssets, fetchAdminSites } from '../../api'
import { formatSize } from '../../format'

const route = useRoute()
const sites = ref([])
const siteId = ref(undefined)
const keyword = ref('')
const modelOnly = ref(false)
const loading = ref(false)
const errorText = ref('')
const page = reactive({ total: 0, page: 1, page_size: 20, records: [] })

const siteOptions = computed(() => sites.value.map((site) => ({ value: String(site.id), label: site.name })))
const columns = [
  { title: '路径', dataIndex: 'rel_path', key: 'rel_path', ellipsis: true },
  { title: '类型', key: 'type', width: 100 },
  { title: '大小', key: 'size', width: 120 },
  { title: '修改时间', key: 'modified_at', width: 180 },
]
const pagination = computed(() => ({
  current: page.page,
  pageSize: page.page_size,
  total: page.total,
  showSizeChanger: false,
  showTotal: (total) => `共 ${total} 条`,
}))

function formatTime(value) {
  return String(value || '').replace('T', ' ').slice(0, 19)
}

async function loadSites() {
  sites.value = await fetchAdminSites()
  if (!siteId.value && sites.value.length) {
    const selected = sites.value.find(site => String(site.id) === route.query.site)
    siteId.value = String((selected || sites.value[0]).id)
  }
}

async function loadAssets() {
  if (!siteId.value) {
    return
  }
  loading.value = true
  try {
    const data = await fetchAdminAssets(siteId.value, {
      keyword: keyword.value,
      model_only: modelOnly.value,
      page: page.page,
      page_size: page.page_size,
    })
    page.total = data.total
    page.page = data.page
    page.page_size = data.page_size
    page.records = data.records
  } finally {
    loading.value = false
  }
}

async function search() {
  page.page = 1
  errorText.value = ''
  try {
    await loadAssets()
  } catch (error) {
    errorText.value = error.message
  }
}

async function onTableChange(pager) {
  page.page = pager.current
  try {
    await loadAssets()
  } catch (error) {
    errorText.value = error.message
  }
}

onMounted(async () => {
  try {
    await loadSites()
    await loadAssets()
  } catch (error) {
    errorText.value = error.message
  }
})
</script>

<style scoped>
.block {
  margin-bottom: 16px;
}

.filters {
  row-gap: 12px;
}

</style>
