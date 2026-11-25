<template>
  <a-card title="我的待办">
    <template #extra><a-button type="link" size="small" :disabled="busy" @click="load">刷新</a-button></template>
    <form class="task-form" @submit.prevent="create">
      <a-input v-model:value="draft" aria-label="新待办" placeholder="输入待办事项" :maxlength="160" :disabled="busy" />
      <a-button html-type="submit" type="primary" :disabled="busy || !draft.trim()">添加</a-button>
    </form>
    <a-alert v-if="error" type="error" :message="error" show-icon />
    <a-spin :spinning="busy">
      <a-list v-if="tasks.length" :data-source="tasks" :pagination="tasks.length > 8 ? { pageSize: 8 } : false">
        <template #renderItem="{ item }">
          <a-list-item>
            <a-checkbox :checked="item.completed" :disabled="busy" @change="setStatus(item, $event.target.checked)">
              <span :class="{ completed: item.completed }">{{ item.title }}</span>
            </a-checkbox>
            <template #actions>
              <a-popconfirm title="删除这条待办？" ok-text="删除" cancel-text="取消" @confirm="remove(item)">
                <a-button size="small" type="link" danger :disabled="busy">删除</a-button>
              </a-popconfirm>
            </template>
          </a-list-item>
        </template>
      </a-list>
      <a-empty v-else-if="!busy && !error" description="暂无待办" />
    </a-spin>
  </a-card>
</template>

<script setup>
import { onMounted, ref } from 'vue'
import request from '@/utils/axios'

const base = '/api/workplace/tasks'
const tasks = ref([])
const draft = ref('')
const busy = ref(false)
const error = ref('')
let pendingCreate

async function run(action, failure) {
  if (busy.value) return
  busy.value = true
  error.value = ''
  try {
    await action()
  } catch {
    error.value = failure
  } finally {
    busy.value = false
  }
}

function load() {
  return run(async () => {
    const { data } = await request.get(base, { silent: true })
    tasks.value = data.data
  }, '待办加载失败，请刷新重试')
}

function create() {
  const title = draft.value.trim()
  if (!title) return
  return run(async () => {
    if (pendingCreate?.title !== title) {
      // getRandomValues is also available on intranet HTTP deployments.
      const bytes = crypto.getRandomValues(new Uint8Array(16))
      bytes[6] = (bytes[6] & 15) | 64
      bytes[8] = (bytes[8] & 63) | 128
      const hex = Array.from(bytes, byte => byte.toString(16).padStart(2, '0')).join('')
      pendingCreate = { id: hex, title }
    }
    const { data } = await request.put(base + '/' + pendingCreate.id, { title }, { silent: true })
    tasks.value = [data.data, ...tasks.value.filter(task => task.id !== data.data.id)]
    pendingCreate = null
    draft.value = ''
  }, '添加失败，请重试')
}

function setStatus(item, completed) {
  return run(async () => {
    await request.patch(base + '/' + item.id, { completed }, { silent: true })
    item.completed = completed
  }, '状态更新失败，请刷新或重试')
}

function remove(item) {
  return run(async () => {
    await request.delete(base + '/' + item.id, { silent: true })
    tasks.value = tasks.value.filter(task => task.id !== item.id)
  }, '删除失败，请刷新或重试')
}

onMounted(load)
</script>

<style scoped>
.task-form { display: flex; gap: 8px; margin-bottom: 16px; }
.completed { text-decoration: line-through; color: #707880; }
.ant-checkbox-wrapper { overflow-wrap: anywhere; }
</style>
