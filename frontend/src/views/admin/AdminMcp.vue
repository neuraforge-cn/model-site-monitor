<template>
  <section>
    <div class="page-head">
      <p>管理访问令牌、查看可用工具和调用记录。</p>
      <a-button type="primary" @click="openConfig()">MCP 配置</a-button>
    </div>
    <a-alert v-if="errorText" class="block" type="error" :message="errorText" show-icon />

    <a-tabs v-model:activeKey="pageTab" @change="onPageTabChange">
      <a-tab-pane key="manage" tab="接入管理">
        <a-card class="block" title="接入信息">
          <a-descriptions v-if="info" :column="1" size="small">
            <a-descriptions-item label="接入地址">{{ info.endpoint }}</a-descriptions-item>
            <a-descriptions-item label="访问令牌">按用户签发</a-descriptions-item>
            <a-descriptions-item v-if="isAdmin" label="GitHub 组织">{{ info.github_org }}</a-descriptions-item>
            <a-descriptions-item v-if="isAdmin" label="GitHub 令牌">{{ info.github_configured ? '已配置' : '未配置' }}</a-descriptions-item>
            <a-descriptions-item v-if="isAdmin" label="JSON 写入">{{ info.json_write_path }}，无需登录</a-descriptions-item>
          </a-descriptions>
        </a-card>

        <a-card class="block" :title="isAdmin ? '用户令牌' : '我的令牌'">
          <a-typography-paragraph type="secondary">{{ tokenHint }}</a-typography-paragraph>
          <a-table
            v-if="info"
            row-key="user_id"
            :columns="tokenColumns"
            :data-source="info.users"
            :pagination="false"
            :scroll="{ x: 760 }"
          >
            <template #bodyCell="{ column, record }">
              <template v-if="column.key === 'role'">
                {{ record.role === 'admin' ? '管理员' : '普通用户' }}
              </template>
              <template v-else-if="column.key === 'token'">
                {{ record.issued ? record.token_prefix + '…' : '未签发' }}{{ record.locked ? '（固定）' : '' }}
              </template>
              <template v-else-if="column.key === 'created_at'">{{ formatTime(record.created_at) }}</template>
              <template v-else-if="column.key === 'last_used_at'">{{ formatTime(record.last_used_at) }}</template>
              <template v-else-if="column.key === 'action'">
                <span v-if="record.locked">不可变更</span>
                <a-space v-else>
                  <a-button type="link" @click="issue(record)">{{ record.issued ? '轮换' : '签发' }}</a-button>
                  <a-popconfirm
                    v-if="record.issued"
                    :title="`确认吊销 ${record.username} 的 MCP 令牌？`"
                    ok-text="吊销"
                    cancel-text="取消"
                    @confirm="revoke(record)"
                  >
                    <a-button type="link" danger>吊销</a-button>
                  </a-popconfirm>
                </a-space>
              </template>
            </template>
          </a-table>
        </a-card>
      </a-tab-pane>

      <a-tab-pane key="tools" tab="工具清单">
        <a-typography-paragraph type="secondary">
          平台工具可直接调用。代理工具来自已接入的 Web 工程，调用名以 web__ 或 webx__ 开头。
        </a-typography-paragraph>
        <a-table
          v-if="info"
          row-key="name"
          :columns="toolColumns"
          :data-source="info.tools"
          :pagination="false"
          :locale="{ emptyText: '还没有可用工具' }"
        >
          <template #bodyCell="{ column, record }">
            <template v-if="column.key === 'action'">
              <a-button type="link" @click="openTool(record)">详情</a-button>
            </template>
          </template>
        </a-table>
      </a-tab-pane>

      <a-tab-pane key="logs" tab="调用记录">
        <a-typography-paragraph type="secondary">{{ logHint }}</a-typography-paragraph>
        <a-form v-if="isAdmin" layout="inline" class="filters" @finish="searchLogs">
          <a-form-item>
            <a-input v-model:value="logUser" allow-clear placeholder="请输入账号" style="width: 200px" />
          </a-form-item>
          <a-form-item>
            <a-button type="primary" html-type="submit" @click="searchLogs">查询</a-button>
          </a-form-item>
        </a-form>
        <a-table
          row-key="id"
          :columns="logColumns"
          :data-source="logs.records"
          :pagination="logPagination"
          :locale="{ emptyText: '还没有调用记录' }"
          :scroll="{ x: 860 }"
          @change="onLogTableChange"
        >
          <template #bodyCell="{ column, record }">
            <template v-if="column.key === 'created_at'">{{ formatTime(record.created_at) }}</template>
            <template v-else-if="column.key === 'username'">{{ record.username || '未授权' }}</template>
            <template v-else-if="column.key === 'rpc_method'">{{ record.rpc_method || '-' }}</template>
            <template v-else-if="column.key === 'tool_name'">{{ record.tool_name || '-' }}</template>
            <template v-else-if="column.key === 'project_name'">{{ record.project_name || '-' }}</template>
            <template v-else-if="column.key === 'result'">
              <a-tag :color="resultColor(record)">{{ resultText(record) }}</a-tag>
            </template>
            <template v-else-if="column.key === 'client_ip'">{{ record.client_ip || '-' }}</template>
          </template>
        </a-table>
      </a-tab-pane>
    </a-tabs>

    <a-modal
      v-model:open="toolOpen"
      :title="toolDetail ? toolDetail.name : '工具详情'"
      :footer="null"
      width="760px"
    >
      <a-descriptions v-if="toolDetail" :column="1" size="small" class="tool-detail">
        <a-descriptions-item label="来源">{{ toolDetail.source || '平台' }}</a-descriptions-item>
        <a-descriptions-item v-if="toolDetail.original_name" label="原始工具">{{ toolDetail.original_name }}</a-descriptions-item>
        <a-descriptions-item label="说明">
          <pre class="tool-desc">{{ toolDetail.description || toolDetail.title }}</pre>
        </a-descriptions-item>
      </a-descriptions>
      <h4>参数</h4>
      <a-table
        v-if="toolDetail"
        row-key="name"
        size="small"
        :columns="fieldColumns"
        :data-source="toolDetail.parameters || []"
        :pagination="false"
        :locale="{ emptyText: '这个工具没有参数' }"
      >
        <template #bodyCell="{ column, record }">
          <template v-if="column.key === 'required'">{{ record.required ? '是' : '否' }}</template>
          <template v-else-if="column.key === 'description'">{{ record.description || '-' }}</template>
        </template>
      </a-table>
      <h4>返回字段</h4>
      <a-table
        v-if="toolDetail"
        row-key="name"
        size="small"
        :columns="outputColumns"
        :data-source="toolDetail.outputs || []"
        :pagination="false"
        :locale="{ emptyText: '未声明固定返回字段' }"
      >
        <template #bodyCell="{ column, record }">
          <template v-if="column.key === 'description'">{{ record.description || '-' }}</template>
        </template>
      </a-table>
    </a-modal>
    <a-modal
      v-model:open="configOpen"
      title="MCP 配置"
      :footer="null"
      width="720px"
    >
      <a-typography-paragraph type="secondary">
        复制下面的配置，粘贴到 Cursor 或其他 MCP 客户端即可使用。
      </a-typography-paragraph>
      <a-form v-if="!configTokenReady" layout="vertical">
        <a-form-item label="MCP 令牌">
          <a-input-password v-model:value="configToken" placeholder="请输入 MCP 令牌" />
        </a-form-item>
      </a-form>
      <a-textarea ref="configArea" :value="configText" :rows="12" readonly />
      <a-alert v-if="copyMessage" class="copy-alert" :type="copyOk ? 'success' : 'error'" :message="copyMessage" show-icon />
      <div class="modal-actions">
        <a-button type="primary" :disabled="!configTokenReady && !configToken.trim()" @click="copyConfig">
          复制配置
        </a-button>
      </div>
    </a-modal>
  </section>
</template>

<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import { message } from 'ant-design-vue'
import { fetchMe, fetchMcpConfig, fetchMcpInfo, fetchMcpLogs, issueMcpToken, revokeMcpToken } from '../../api'

const info = ref(null)
const errorText = ref('')
const isAdmin = ref(false)
const pageTab = ref('manage')
const logUser = ref('')
const logs = reactive({ total: 0, page: 1, page_size: 20, records: [] })
const toolOpen = ref(false)
const toolDetail = ref(null)
const configOpen = ref(false)
const configEndpoint = ref('')
const configToken = ref('')
const configTokenReady = ref(false)
const configArea = ref(null)
const copyMessage = ref('')
const copyOk = ref(false)

const tokenHint = computed(() => {
  if (isAdmin.value) {
    return '每个用户单独签发。管理员沿用原来的 MCP 令牌，不允许变更。其他用户的完整令牌只在签发时显示一次。'
  }
  return '这里只显示你自己的令牌状态。完整令牌由管理员签发，页面不会再次显示。'
})
const logHint = computed(() => {
  if (isAdmin.value) {
    return '管理员可以查看全部用户的调用记录。'
  }
  return '这里只显示你自己的调用记录。'
})
const tokenColumns = computed(() => {
  const columns = [
    { title: '账号', dataIndex: 'username', key: 'username' },
    { title: '角色', key: 'role' },
    { title: '令牌', key: 'token' },
    { title: '签发时间', key: 'created_at' },
    { title: '最近调用', key: 'last_used_at' },
  ]
  if (isAdmin.value) {
    columns.push({ title: '操作', key: 'action' })
  }
  return columns
})
const toolColumns = [
  { title: '工具', dataIndex: 'name', key: 'name', width: 320 },
  { title: '来源', dataIndex: 'source', key: 'source', width: 160 },
  { title: '说明', dataIndex: 'title', key: 'title' },
  { title: '操作', key: 'action', width: 88 },
]
const fieldColumns = [
  { title: '参数', dataIndex: 'name', key: 'name', width: 160 },
  { title: '类型', dataIndex: 'type', key: 'type', width: 120 },
  { title: '必填', key: 'required', width: 72 },
  { title: '说明', key: 'description' },
]
const outputColumns = [
  { title: '字段', dataIndex: 'name', key: 'name', width: 160 },
  { title: '类型', dataIndex: 'type', key: 'type', width: 120 },
  { title: '说明', key: 'description' },
]
const logColumns = computed(() => {
  const columns = [{ title: '时间', key: 'created_at', width: 180 }]
  if (isAdmin.value) {
    columns.push({ title: '账号', key: 'username', width: 120 })
  }
  columns.push(
    { title: '方法', key: 'rpc_method' },
    { title: '工具', key: 'tool_name' },
    { title: '项目', key: 'project_name' },
    { title: '结果', key: 'result', width: 100 },
    { title: 'IP', key: 'client_ip', width: 140 },
  )
  return columns
})
const logPagination = computed(() => ({
  current: logs.page,
  pageSize: logs.page_size,
  total: logs.total,
  showSizeChanger: false,
  showTotal: (total) => `共 ${total} 条`,
}))
const configText = computed(() => {
  const token = configToken.value.trim() || '<token>'
  return JSON.stringify(
    {
      mcpServers: {
        'model-site-monitor': {
          url: configEndpoint.value,
          headers: {
            Authorization: `Bearer ${token}`,
          },
        },
      },
    },
    null,
    2,
  )
})

function formatTime(value) {
  if (!value) {
    return '-'
  }
  return String(value).replace('T', ' ').slice(0, 19)
}

function resultText(item) {
  if (item.result === 'ok') {
    return '成功'
  }
  if (item.result === 'unauthorized') {
    return '未授权'
  }
  return item.message || '失败'
}

function resultColor(item) {
  if (item.result === 'ok') {
    return 'success'
  }
  if (item.result === 'unauthorized') {
    return 'warning'
  }
  return 'error'
}

async function loadInfo() {
  info.value = await fetchMcpInfo()
}

async function loadLogs() {
  const data = await fetchMcpLogs({
    username: isAdmin.value ? logUser.value : '',
    page: logs.page,
    page_size: logs.page_size,
  })
  logs.total = data.total
  logs.page = data.page
  logs.page_size = data.page_size
  logs.records = data.records
}

async function issue(user) {
  errorText.value = ''
  try {
    const data = await issueMcpToken(user.user_id)
    await loadInfo()
    await openConfig({
      token: data.token,
      endpoint: info.value?.endpoint,
    })
  } catch (error) {
    errorText.value = error.message
  }
}

async function revoke(user) {
  errorText.value = ''
  try {
    await revokeMcpToken(user.user_id)
    await loadInfo()
  } catch (error) {
    errorText.value = error.message
  }
}

async function searchLogs() {
  logs.page = 1
  errorText.value = ''
  try {
    await loadLogs()
  } catch (error) {
    errorText.value = error.message
  }
}

async function onLogTableChange(pager) {
  logs.page = pager.current
  try {
    await loadLogs()
  } catch (error) {
    errorText.value = error.message
  }
}

async function onPageTabChange(key) {
  errorText.value = ''
  try {
    if (key === 'logs') {
      await loadLogs()
      return
    }
    if (key === 'tools') {
      await loadInfo()
    }
  } catch (error) {
    errorText.value = error.message
  }
}

function openTool(record) {
  toolDetail.value = record
  toolOpen.value = true
}

async function openConfig(preset) {
  errorText.value = ''
  try {
    if (preset?.token) {
      configEndpoint.value = preset.endpoint || info.value?.endpoint || ''
      configToken.value = preset.token
      configTokenReady.value = true
      copyMessage.value = ''
      configOpen.value = true
      return
    }
    const data = await fetchMcpConfig()
    configEndpoint.value = data.endpoint
    configToken.value = data.token || ''
    configTokenReady.value = Boolean(data.token_ready)
    copyMessage.value = ''
    configOpen.value = true
  } catch (error) {
    errorText.value = error.message
  }
}

function copyWithTextarea(text) {
  const area = configArea.value?.resizableTextArea?.textArea || configArea.value?.$el?.querySelector?.('textarea')
  if (area) {
    area.focus()
    area.select()
    area.setSelectionRange(0, text.length)
    if (document.execCommand('copy')) {
      return
    }
  }
  const input = document.createElement('textarea')
  input.value = text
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

async function copyConfig() {
  copyMessage.value = ''
  try {
    if (navigator.clipboard && window.isSecureContext) {
      await navigator.clipboard.writeText(configText.value)
    } else {
      copyWithTextarea(configText.value)
    }
    copyOk.value = true
    copyMessage.value = '配置已复制'
    message.success('配置已复制')
  } catch (error) {
    try {
      copyWithTextarea(configText.value)
      copyOk.value = true
      copyMessage.value = '配置已复制'
      message.success('配置已复制')
    } catch (fallbackError) {
      copyOk.value = false
      copyMessage.value = '复制失败，请选中上方配置后手动复制'
    }
  }
}

onMounted(async () => {
  try {
    const me = await fetchMe()
    isAdmin.value = me.role === 'admin'
    await loadInfo()
  } catch (error) {
    errorText.value = error.message
  }
})
</script>

<style scoped>
.page-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  margin-bottom: 16px;
}

.page-head p {
  margin: 0;
  color: var(--muted);
}

.block {
  margin-bottom: 16px;
}

.filters {
  margin-bottom: 16px;
}

.copy-alert {
  margin-top: 12px;
}

.modal-actions {
  display: flex;
  justify-content: flex-end;
  margin-top: 16px;
}

.tool-detail {
  margin-bottom: 8px;
}

.tool-desc {
  margin: 0;
  white-space: pre-wrap;
  font-family: inherit;
}

h4 {
  margin: 16px 0 8px;
  font-size: 14px;
}
</style>
