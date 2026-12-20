<template>
  <section>
    <a-typography-title :level="4">用户管理</a-typography-title>
    <a-card class="block">
      <a-form layout="inline" class="filters" @finish="addUser">
        <a-form-item>
          <a-input v-model:value="username" placeholder="请输入账号" style="width: 180px" />
        </a-form-item>
        <a-form-item>
          <a-input-password v-model:value="password" placeholder="请输入密码" style="width: 180px" />
        </a-form-item>
        <a-form-item>
          <a-select v-model:value="role" style="width: 140px" :options="roleOptions" />
        </a-form-item>
        <a-form-item>
          <a-button type="primary" html-type="submit" @click="addUser">新增用户</a-button>
        </a-form-item>
      </a-form>
    </a-card>
    <a-alert v-if="errorText" class="block" type="error" :message="errorText" show-icon />
    <a-card>
      <a-table row-key="id" :columns="columns" :data-source="users" :pagination="false">
        <template #bodyCell="{ column, record }">
          <template v-if="column.key === 'role'">
            <a-tag :color="record.role === 'admin' ? 'blue' : 'default'">
              {{ record.role === 'admin' ? '管理员' : '普通用户' }}
            </a-tag>
          </template>
          <template v-else-if="column.key === 'created_at'">{{ formatTime(record.created_at) }}</template>
          <template v-else-if="column.key === 'last_login_at'">{{ formatTime(record.last_login_at) }}</template>
          <template v-else-if="column.key === 'action'">
            <a-space>
              <a-button type="link" @click="openReset(record)">重置密码</a-button>
              <a-popconfirm :title="`确认删除用户 ${record.username}？`" ok-text="删除" cancel-text="取消" @confirm="removeUser(record)">
                <a-button type="link" danger>删除</a-button>
              </a-popconfirm>
            </a-space>
          </template>
        </template>
      </a-table>
    </a-card>

    <a-modal
      v-model:open="resetOpen"
      title="重置密码"
      ok-text="保存"
      cancel-text="取消"
      :confirm-loading="resetting"
      @ok="submitReset"
    >
      <a-form layout="vertical">
        <a-form-item :label="resetUser ? `${resetUser.username} 的新密码` : '新密码'">
          <a-input-password v-model:value="resetPasswordValue" placeholder="请输入密码" />
        </a-form-item>
      </a-form>
    </a-modal>
  </section>
</template>

<script setup>
import { onMounted, ref } from 'vue'
import { message } from 'ant-design-vue'
import { createUser, deleteUser, fetchUsers, resetUserPassword } from '../../api'

const users = ref([])
const username = ref('')
const password = ref('')
const role = ref('user')
const errorText = ref('')
const creating = ref(false)
const resetOpen = ref(false)
const resetting = ref(false)
const resetUser = ref(null)
const resetPasswordValue = ref('')
const roleOptions = [
  { value: 'user', label: '普通用户' },
  { value: 'admin', label: '管理员' },
]
const columns = [
  { title: '账号', dataIndex: 'username', key: 'username' },
  { title: '角色', key: 'role' },
  { title: '创建时间', key: 'created_at' },
  { title: '最近登录时间', key: 'last_login_at' },
  { title: '操作', key: 'action' },
]

function formatTime(value) {
  if (!value) {
    return '-'
  }
  return String(value).replace('T', ' ').slice(0, 19)
}

async function load() {
  users.value = await fetchUsers()
}

async function addUser() {
  if (creating.value) {
    return
  }
  errorText.value = ''
  if (!username.value) {
    errorText.value = '请输入账号'
    return
  }
  if (!password.value) {
    errorText.value = '请输入密码'
    return
  }
  creating.value = true
  try {
    await createUser(username.value, password.value, role.value)
    username.value = ''
    password.value = ''
    role.value = 'user'
    message.success('用户已新增')
    await load()
  } catch (error) {
    errorText.value = error.message
  } finally {
    creating.value = false
  }
}

function openReset(user) {
  resetUser.value = user
  resetPasswordValue.value = ''
  resetOpen.value = true
}

async function submitReset() {
  if (!resetPasswordValue.value) {
    errorText.value = '请输入密码'
    return
  }
  resetting.value = true
  try {
    await resetUserPassword(resetUser.value.id, resetPasswordValue.value)
    resetOpen.value = false
    errorText.value = ''
    message.success('密码已重置')
  } catch (error) {
    errorText.value = error.message
  } finally {
    resetting.value = false
  }
}

async function removeUser(user) {
  try {
    await deleteUser(user.id)
    message.success('用户已删除')
    await load()
  } catch (error) {
    errorText.value = error.message
  }
}

onMounted(async () => {
  try {
    await load()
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

h4 {
  margin-bottom: 16px;
}
</style>
