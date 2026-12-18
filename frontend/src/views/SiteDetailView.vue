<template>
  <a-layout class="page">
    <a-layout-header class="header">
      <a-space>
        <a-button ghost @click="router.push('/')">返回</a-button>
        <span>{{ site?.name || '网站' }}</span>
      </a-space>
    </a-layout-header>
    <a-layout-content class="content">
      <a-card :title="site?.root_path || '文件'">
        <template #extra>
          <a-space>
            <a-input v-model:value="keyword" placeholder="按路径搜索" allow-clear style="width: 220px" @pressEnter="reload" />
            <a-switch v-model:checked="modelOnly" checked-children="只看模型" un-checked-children="全部文件" @change="reload" />
            <a-upload :show-upload-list="false" :custom-request="upload" accept=".glb,.gltf,.obj,.fbx,.stl,.ply,.usdz,.onnx,.pt,.pth,.safetensors,.bin,.pkl,.gguf,.h5,.pdparams">
              <a-button type="primary" :loading="uploading">上传模型</a-button>
            </a-upload>
          </a-space>
        </template>
        <a-table
          row-key="id"
          :columns="columns"
          :data-source="records"
          :loading="loading"
          :pagination="pagination"
          @change="onTableChange"
        >
          <template #bodyCell="{ column, record }">
            <template v-if="column.key === 'is_model'">
              <a-tag :color="record.is_model ? 'green' : 'default'">{{ record.is_model ? '模型' : '其他' }}</a-tag>
            </template>
            <template v-else-if="column.key === 'size_bytes'">
              {{ formatSize(record.size_bytes) }}
            </template>
            <template v-else-if="column.key === 'action'">
              <a-popconfirm title="删除这个文件？" ok-text="删除" cancel-text="取消" @confirm="remove(record)">
                <a-button type="link" danger>删除</a-button>
              </a-popconfirm>
            </template>
          </template>
        </a-table>
      </a-card>
    </a-layout-content>
  </a-layout>
</template>

<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import { message } from 'ant-design-vue'
import { useRoute, useRouter } from 'vue-router'
import { fetchAssets, fetchSite, removeAsset, uploadModel } from '../api'
import { formatSize } from '../format'

const route = useRoute()
const router = useRouter()
const site = ref(null)
const records = ref([])
const loading = ref(false)
const uploading = ref(false)
const keyword = ref('')
const modelOnly = ref(true)
const pager = reactive({ current: 1, pageSize: 20, total: 0 })
const columns = [
  { title: '路径', dataIndex: 'rel_path', key: 'rel_path' },
  { title: '类型', key: 'is_model', width: 90 },
  { title: '大小', key: 'size_bytes', width: 120 },
  { title: '修改时间', dataIndex: 'modified_at', key: 'modified_at', width: 200 },
  { title: '操作', key: 'action', width: 90 },
]
const pagination = computed(() => ({
  current: pager.current,
  pageSize: pager.pageSize,
  total: pager.total,
  showSizeChanger: true,
  showTotal: (total) => `共 ${total} 个文件`,
}))

async function loadSite() {
  site.value = await fetchSite(route.params.id)
}

async function loadAssets() {
  loading.value = true
  try {
    const page = await fetchAssets(route.params.id, {
      keyword: keyword.value,
      model_only: modelOnly.value,
      page: pager.current,
      page_size: pager.pageSize,
    })
    records.value = page.records
    pager.total = page.total
  } catch (error) {
    message.error(error.message)
  } finally {
    loading.value = false
  }
}

function reload() {
  pager.current = 1
  loadAssets()
}

function onTableChange(page) {
  pager.current = page.current
  pager.pageSize = page.pageSize
  loadAssets()
}

async function upload(options) {
  uploading.value = true
  try {
    const result = await uploadModel(route.params.id, options.file)
    message.success(`已保存到 ${result.rel_path}`)
    options.onSuccess(result)
    await loadSite()
    await loadAssets()
  } catch (error) {
    message.error(error.message)
    options.onError(error)
  } finally {
    uploading.value = false
  }
}

async function remove(record) {
  try {
    await removeAsset(route.params.id, record.rel_path)
    message.success('已删除')
    await loadSite()
    await loadAssets()
  } catch (error) {
    message.error(error.message)
  }
}

onMounted(async () => {
  try {
    await loadSite()
    await loadAssets()
  } catch (error) {
    message.error(error.message)
  }
})
</script>

<style scoped>
.page {
  min-height: 100vh;
}
.header {
  display: flex;
  align-items: center;
  color: #fff;
  background: #1677ff;
}
.content {
  padding: 24px;
}
</style>
