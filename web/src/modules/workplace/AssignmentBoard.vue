<template>
  <a-card class="assignment-board" title="任务分配">
    <template #extra>
      <a-button type="primary" @click="open = true">分配任务</a-button>
    </template>
    <div class="toolbar">
      <a-radio-group v-model:value="view" :disabled="busy" @change="load">
        <a-radio-button value="received">分配给我</a-radio-button>
        <a-radio-button value="sent">我发出的</a-radio-button>
      </a-radio-group>
      <a-button type="link" :disabled="busy" @click="load">刷新</a-button>
    </div>
    <a-alert v-if="error" :message="error" type="error" show-icon />
    <a-spin :spinning="busy">
      <div v-if="!error" class="columns">
        <section v-for="column in columns" :key="column.value">
          <h3>{{ column.label }} <small>{{ column.items.length }}</small></h3>
          <p v-if="!column.items.length" class="empty">暂无任务</p>
          <article v-for="task in column.items" :key="task.id">
            <strong>{{ task.title }}</strong>
            <p>{{ view === 'sent' ? '负责人' : '发起人' }} · {{ task.peer }}</p>
            <p v-if="task.due_date">截止 {{ task.due_date }}</p>
            <a-select v-if="view === 'received'" aria-label="更新任务状态" size="small"
              :value="task.status" :options="statuses" :disabled="busy"
              @change="value => updateStatus(task, value)" />
          </article>
        </section>
      </div>
    </a-spin>
    <a-modal v-model:open="open" title="分配任务" ok-text="分配" cancel-text="取消"
      :confirm-loading="saving" :ok-button-props="{ disabled: !title.trim() || !assignee || busy }"
      :closable="!saving" :mask-closable="!saving" :keyboard="!saving" @ok="create">
      <a-form layout="vertical" :disabled="saving">
        <a-form-item label="任务名称" required>
          <a-input v-model:value="title" :maxlength="160" />
        </a-form-item>
        <a-form-item label="负责人" required>
          <a-select v-model:value="assignee" show-search :filter-option="false" :options="people"
            placeholder="输入员工姓名或账号" :not-found-content="searchHint" @search="search" />
        </a-form-item>
        <a-form-item label="截止日期"><a-input v-model:value="due" type="date" /></a-form-item>
      </a-form>
      <a-alert v-if="saveError" :message="saveError" type="error" show-icon />
    </a-modal>
  </a-card>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import request from '@/utils/axios'
import { chatApi } from '@/modules/chat/api'

const base = '/api/workplace/assignments'
const statuses = [
  { value: 'pending', label: '待处理' },
  { value: 'active', label: '进行中' },
  { value: 'done', label: '已完成' },
]
const view = ref('received')
const tasks = ref([])
const columns = computed(() => statuses.map(column => ({
  ...column, items: tasks.value.filter(task => task.status === column.value),
})))
const busy = ref(false)
const error = ref('')
const open = ref(false)
const saving = ref(false)
const saveError = ref('')
const title = ref('')
const assignee = ref()
const due = ref('')
const people = ref([])
const searchHint = ref('输入姓名或账号搜索')
let searchId = 0
let pending

async function search(query) {
  const id = ++searchId
  people.value = []
  searchHint.value = query.trim() ? '正在搜索…' : '输入姓名或账号搜索'
  if (!query.trim()) return
  try {
    const results = await chatApi.searchUsers(query)
    if (id !== searchId) return
    people.value = results.map(user => ({ value: user.id, label: user.name + '（' + user.username + '）' }))
    searchHint.value = '没有匹配的员工'
  } catch {
    if (id === searchId) searchHint.value = '搜索失败，请重新输入'
  }
}

async function load() {
  busy.value = true
  error.value = ''
  tasks.value = []
  try {
    const { data } = await request.get(base, { params: { view: view.value }, silent: true })
    tasks.value = data.data
  } catch {
    error.value = '任务加载失败，请刷新重试'
  } finally {
    busy.value = false
  }
}

async function create() {
  if (busy.value || saving.value || !title.value.trim() || !assignee.value) return
  saving.value = true
  saveError.value = ''
  const body = { title: title.value.trim(), assignee_id: assignee.value, due_date: due.value || null }
  try {
    const key = JSON.stringify(body)
    if (pending?.key !== key) {
      const bytes = crypto.getRandomValues(new Uint8Array(16))
      pending = { key, id: Array.from(bytes, b => b.toString(16).padStart(2, '0')).join('') }
    }
    await request.put(base + '/' + pending.id, body, { silent: true })
    pending = null
    open.value = false
    title.value = due.value = ''
    assignee.value = undefined
    view.value = 'sent'
    await load()
  } catch (err) {
    saveError.value = err.response?.data?.message || '分配失败，请重试'
  } finally {
    saving.value = false
  }
}

async function updateStatus(task, status) {
  busy.value = true
  try {
    await request.patch(base + '/' + task.id, { status }, { silent: true })
    task.status = status
  } catch {
    error.value = '状态更新失败，请刷新后重试'
  } finally {
    busy.value = false
  }
}

onMounted(load)
</script>

<style scoped>
.assignment-board { margin-bottom: 16px; }
.toolbar { display: flex; flex-wrap: wrap; gap: 6px; justify-content: space-between; margin-bottom: 16px; }
.columns { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 12px; }
section { padding: 12px; border-radius: 8px; background: #f4f6f8; }
h3 { font-size: 15px; margin: 0 0 10px; }
small, .empty, article p { color: #536476; }
small { margin-left: 4px; }
article { padding: 12px; background: white; border-radius: 6px; overflow-wrap: anywhere; }
article + article { margin-top: 8px; }
article p { margin: 4px 0; }
@media (max-width: 760px) { .columns { grid-template-columns: 1fr; } }
</style>
