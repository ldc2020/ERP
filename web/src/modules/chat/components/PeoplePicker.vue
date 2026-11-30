<template>
  <a-modal
    :open="open" :title="titles[mode]" :width="520" :confirm-loading="submitting" destroy-on-close
    :ok-text="okText" :ok-button-props="{ disabled: mode !== 'direct' && !chosen.length }"
    :footer="mode === 'direct' ? null : undefined"
    @ok="confirm" @cancel="close"
  >
    <p class="picker-help">{{ helps[mode] }}</p>
    <a-input
      v-if="mode === 'group'" v-model:value="groupName" class="group-name" :maxlength="30"
      placeholder="群名称（选填，默认用前三位成员的姓名）" aria-label="群名称"
    />
    <a-input-search
      v-model:value="query" placeholder="输入员工账号或姓名" enter-button="搜索" allow-clear :maxlength="80"
      :loading="searching" aria-label="搜索员工账号或姓名" @search="search(true)"
    />
    <div v-if="chosen.length" class="chosen">
      <a-tag v-for="user in chosen" :key="user.id" closable @close.prevent="toggle(user)">{{ user.name || user.username }}</a-tag>
    </div>
    <a-alert v-if="error" class="picker-alert" type="error" :message="error" show-icon />
    <div class="results">
      <a-empty v-if="searched && !results.length && !searching" description="没有找到符合条件的员工" />
      <p v-else-if="!searched" class="placeholder">输入至少一个字开始搜索</p>
      <button
        v-for="user in results" :key="user.id" type="button" class="person"
        :class="{ chosen: isChosen(user), member: excludeIds.includes(user.id) }"
        :disabled="excludeIds.includes(user.id) || submitting"
        :aria-pressed="mode !== 'direct' ? isChosen(user) : undefined" @click="choose(user)"
      >
        <span v-if="mode !== 'direct'" class="tick" :class="{ on: isChosen(user) || excludeIds.includes(user.id) }" aria-hidden="true">
          <CheckOutlined />
        </span>
        <ChatAvatar :size="34" :name="user.name || user.username" :src="user.avatar || ''" :seed="user.id" />
        <span class="person-text">
          <span class="person-name">{{ user.name || user.username }}</span>
          <span class="person-sub">{{ user.username }}</span>
        </span>
        <span v-if="excludeIds.includes(user.id)" class="person-tag">已在群里</span>
        <span v-else-if="mode === 'direct'" class="person-tag">{{ user.is_contact ? '打开会话' : '发起聊天' }}</span>
      </button>
    </div>
  </a-modal>
</template>

<script setup>
import { computed, ref, watch } from 'vue'
import { CheckOutlined } from '@ant-design/icons-vue'
import ChatAvatar from './ChatAvatar.vue'
import { chatApi } from '../api.js'

const props = defineProps({
  open: Boolean,
  mode: { type: String, default: 'direct' },  // direct | group | invite
  excludeIds: { type: Array, default: () => [] },
  initial: { type: Array, default: () => [] },  // 预先选中的员工，例如从单聊「拉人建群」
  submitting: Boolean,
})
const emit = defineEmits(['update:open', 'pick', 'create-group', 'invite'])

const titles = { direct: '发起单聊', group: '创建群聊', invite: '邀请成员' }
const helps = {
  direct: '按账号或姓名搜索同事，点击即可开始一对一聊天。',
  group: '选择至少 1 位同事，与你一起组成群聊。',
  invite: '新成员只能看到入群之后的消息。',
}
const query = ref('')
const results = ref([])
const chosen = ref([])
const groupName = ref('')
const searching = ref(false)
const searched = ref(false)
const error = ref('')
const okText = computed(() => props.mode === 'group' ? `创建群聊（${chosen.value.length}）` : `邀请（${chosen.value.length}）`)
let version = 0
let timer

watch(() => props.open, open => {
  if (!open) return
  query.value = ''; results.value = []; chosen.value = [...props.initial]; groupName.value = ''
  searched.value = false; error.value = ''
})
watch(query, () => {
  clearTimeout(timer)
  timer = setTimeout(() => search(false), 300)
})

async function search(immediate) {
  clearTimeout(timer)
  const keyword = query.value.trim()
  const current = ++version
  if (!keyword) { results.value = []; searched.value = false; searching.value = false; return }
  searching.value = true
  error.value = ''
  try {
    const found = await chatApi.searchUsers(keyword)
    if (current === version) { results.value = found; searched.value = true }
  } catch {
    if (current === version && immediate !== undefined) error.value = '员工搜索失败，请重试'
  } finally {
    if (current === version) searching.value = false
  }
}

const isChosen = user => chosen.value.some(item => item.id === user.id)
function toggle(user) {
  chosen.value = isChosen(user) ? chosen.value.filter(item => item.id !== user.id) : [...chosen.value, user]
}
function choose(user) {
  if (props.mode === 'direct') emit('pick', user)
  else toggle(user)
}
function confirm() {
  const ids = chosen.value.map(user => user.id)
  if (!ids.length) return
  if (props.mode === 'group') emit('create-group', { name: groupName.value.trim() || null, user_ids: ids })
  else emit('invite', ids)
}
function close() {
  emit('update:open', false)
}
</script>

<style scoped>
.picker-help { color: #667085; margin: 0 0 12px; }
.group-name { margin-bottom: 10px; }
.chosen { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 10px; }
.picker-alert { margin-top: 10px; }
.results { margin-top: 10px; max-height: 340px; overflow-y: auto; }
.placeholder { color: #98a2b3; text-align: center; padding: 24px 0; margin: 0; }
.person {
  display: flex; align-items: center; gap: 10px; width: 100%; padding: 8px; border: 0; background: none;
  border-radius: 8px; cursor: pointer; text-align: left; font: inherit; color: inherit;
}
.person:hover:not(:disabled) { background: #f2f4f7; }
.person.chosen { background: #e6f4ff; }
.person:disabled { cursor: default; opacity: .6; }
.person-text { display: grid; min-width: 0; }
.tick {
  width: 18px; height: 18px; border: 1px solid #d0d5dd; border-radius: 4px; display: inline-flex; flex-shrink: 0;
  align-items: center; justify-content: center; color: transparent; font-size: 11px; background: #fff;
}
.tick.on { background: #1677ff; border-color: #1677ff; color: #fff; }
.person-name { font-weight: 500; }
.person-sub { font-size: 12px; color: #98a2b3; }
.person-tag { margin-left: auto; font-size: 12px; color: #1677ff; }
.person.member .person-tag { color: #98a2b3; }
</style>
