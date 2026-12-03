<template>
  <a-drawer :open="open" title="群设置" placement="right" :width="drawerWidth" destroy-on-close @close="emit('update:open', false)">
    <template v-if="conversation">
      <a-alert v-if="conversation.dissolved" class="block" type="info" show-icon message="群聊已解散，可以查看历史消息，不能再发送或修改。" />

      <section class="block identity">
        <ChatAvatar :size="52" :name="conversation.name" :seed="`g${conversation.id}`" kind="group" />
        <div class="identity-text">
          <template v-if="editingName">
            <a-input-search v-model:value="nameDraft" :maxlength="30" enter-button="保存" :loading="busy === 'name'" @search="saveName" />
          </template>
          <template v-else>
            <div class="group-name">{{ conversation.name }}
              <a-button v-if="isOwner && !conversation.dissolved" type="link" size="small" @click="editName"><EditOutlined /></a-button>
            </div>
            <div class="sub">{{ conversation.member_count }} 位成员{{ isOwner ? ' · 你是群主' : '' }}</div>
          </template>
        </div>
      </section>

      <section class="block">
        <div class="section-head">
          <h3>群公告</h3>
          <a-button v-if="isOwner && !conversation.dissolved && !editingNotice" type="link" size="small" @click="editNotice">编辑</a-button>
        </div>
        <template v-if="editingNotice">
          <a-textarea v-model:value="noticeDraft" :maxlength="1000" :auto-size="{ minRows: 3, maxRows: 8 }" placeholder="例如：每周一上午对账" />
          <div class="actions">
            <a-button size="small" @click="editingNotice = false">取消</a-button>
            <a-button size="small" type="primary" :loading="busy === 'notice'" @click="saveNotice">保存</a-button>
          </div>
        </template>
        <p v-else class="notice">{{ conversation.announcement || '暂无公告' }}</p>
      </section>

      <section class="block">
        <div class="section-head">
          <h3>成员 <span class="count">{{ members.length }}</span></h3>
          <a-button v-if="!conversation.dissolved" size="small" @click="inviteOpen = true"><UserAddOutlined /> 邀请</a-button>
        </div>
        <a-spin :spinning="loadingMembers">
          <div class="members">
            <div v-for="member in members" :key="member.id" class="member">
              <ChatAvatar :size="34" :name="member.name || member.username" :src="member.avatar || ''" :seed="member.id" />
              <span class="member-text">
                <span class="member-name">{{ member.name || member.username }}<span v-if="member.id === currentUserId" class="me">（我）</span></span>
                <span class="member-sub">{{ member.username }}</span>
              </span>
              <span v-if="member.role === 'owner'" class="owner-tag">群主</span>
              <a-dropdown v-else-if="isOwner && !conversation.dissolved" :trigger="['click']" placement="bottomRight">
                <a-button type="text" size="small" :aria-label="`管理 ${member.name || member.username}`"><EllipsisOutlined /></a-button>
                <template #overlay>
                  <a-menu @click="({ key }) => memberAction(key, member)">
                    <a-menu-item key="transfer">设为群主</a-menu-item>
                    <a-menu-item key="remove" danger>移出群聊</a-menu-item>
                  </a-menu>
                </template>
              </a-dropdown>
            </div>
          </div>
        </a-spin>
      </section>

      <section class="block">
        <BotPanel :conversation-id="conversation.id" :dissolved="conversation.dissolved" @changed="emit('changed')" />
      </section>

      <section v-if="!conversation.dissolved" class="block danger">
        <a-button v-if="!isOwner || conversation.member_count <= 1" block danger :loading="busy === 'leave'" @click="leave">退出群聊</a-button>
        <template v-else>
          <p class="sub">群主需要先把群主转让给其他成员才能退出。</p>
          <a-button block danger :loading="busy === 'dissolve'" @click="dissolve">解散群聊</a-button>
        </template>
      </section>
    </template>

    <PeoplePicker
      v-model:open="inviteOpen" mode="invite" :exclude-ids="members.map(member => member.id)" :submitting="busy === 'invite'"
      @invite="invite"
    />
  </a-drawer>
</template>

<script setup>
import { computed, ref, watch } from 'vue'
import { Modal, message } from 'ant-design-vue'
import { EditOutlined, EllipsisOutlined, UserAddOutlined } from '@ant-design/icons-vue'
import BotPanel from './BotPanel.vue'
import ChatAvatar from './ChatAvatar.vue'
import PeoplePicker from './PeoplePicker.vue'
import { chatApi } from '../api.js'

const props = defineProps({
  open: Boolean,
  conversation: { type: Object, default: null },
  currentUserId: { type: Number, default: null },
  mobile: Boolean,
})
const emit = defineEmits(['update:open', 'updated', 'left', 'changed'])

const members = ref([])
const loadingMembers = ref(false)
const busy = ref('')
const editingName = ref(false)
const nameDraft = ref('')
const editingNotice = ref(false)
const noticeDraft = ref('')
const inviteOpen = ref(false)
const isOwner = computed(() => props.conversation?.role === 'owner')
const drawerWidth = computed(() => props.mobile ? '100%' : 380)

async function loadMembers() {
  if (!props.conversation) return
  loadingMembers.value = true
  try {
    members.value = await chatApi.members(props.conversation.id)
  } finally {
    loadingMembers.value = false
  }
}
// 分开比较 open 和群 id：轮询每次都会换一个新的会话对象，合成一个数组比较会被当成"变了"，
// 把正在编辑的群名/公告收起来，还会反复重拉成员。
watch([() => props.open, () => props.conversation?.id], ([open]) => {
  if (!open) return
  editingName.value = false
  editingNotice.value = false
  loadMembers()
}, { immediate: true })

async function run(key, action) {
  busy.value = key
  try {
    return await action()
  } finally {
    busy.value = ''
  }
}

async function apply(key, action) {
  const updated = await run(key, action)
  if (updated) emit('updated', updated)
  emit('changed')
  return updated
}

function editName() {
  nameDraft.value = props.conversation.name
  editingName.value = true
}
async function saveName() {
  const name = nameDraft.value.trim()
  if (!name) return message.warning('群名称不能为空')
  if (name !== props.conversation.name) await apply('name', () => chatApi.updateGroup(props.conversation.id, { name }))
  editingName.value = false
}
function editNotice() {
  noticeDraft.value = props.conversation.announcement || ''
  editingNotice.value = true
}
async function saveNotice() {
  await apply('notice', () => chatApi.updateGroup(props.conversation.id, { announcement: noticeDraft.value }))
  editingNotice.value = false
}
async function invite(ids) {
  await apply('invite', () => chatApi.addMembers(props.conversation.id, ids))
  inviteOpen.value = false
  await loadMembers()
}

function memberAction(key, member) {
  const name = member.name || member.username
  const id = props.conversation.id
  if (key === 'transfer') {
    Modal.confirm({
      title: `把群主转让给 ${name}？`, content: '转让后你将成为普通成员。', okText: '转让',
      onOk: async () => { await apply('transfer', () => chatApi.transferOwner(id, member.id)); await loadMembers() },
    })
  } else {
    Modal.confirm({
      title: `把 ${name} 移出群聊？`, content: '移出后 TA 将看不到这个群的消息。', okText: '移出', okType: 'danger',
      onOk: async () => { await apply('remove', () => chatApi.removeMember(id, member.id)); await loadMembers() },
    })
  }
}

function leave() {
  Modal.confirm({
    title: '退出群聊？', content: '退出后看不到这个群的消息，需要成员重新邀请才能回来。', okText: '退出', okType: 'danger',
    onOk: async () => {
      await run('leave', () => chatApi.removeMember(props.conversation.id, props.currentUserId))
      emit('left', props.conversation.id)
    },
  })
}

function dissolve() {
  Modal.confirm({
    title: '解散群聊？', content: '解散后所有成员只能查看历史消息，机器人推送地址也会失效。此操作不能撤销。',
    okText: '解散', okType: 'danger',
    onOk: () => apply('dissolve', () => chatApi.dissolveGroup(props.conversation.id)),
  })
}

defineExpose({ reloadMembers: loadMembers })
</script>

<style scoped>
.block { margin-bottom: 20px; }
.block + .block { padding-top: 16px; border-top: 1px solid #f2f4f7; }
.identity { display: flex; gap: 12px; align-items: center; }
.identity-text { flex: 1; min-width: 0; }
.group-name { font-size: 16px; font-weight: 600; display: flex; align-items: center; gap: 2px; word-break: break-all; }
.sub { color: #98a2b3; font-size: 12px; margin: 0 0 8px; }
.identity .sub { margin: 2px 0 0; }
.section-head { display: flex; align-items: center; justify-content: space-between; margin-bottom: 8px; }
h3 { margin: 0; font-size: 14px; font-weight: 600; }
.count { color: #98a2b3; font-weight: 400; margin-left: 4px; }
.notice { white-space: pre-wrap; color: #475467; margin: 0; }
.actions { display: flex; justify-content: flex-end; gap: 8px; margin-top: 8px; }
.members { display: grid; gap: 2px; }
.member { display: flex; align-items: center; gap: 10px; padding: 6px 0; }
.member-text { flex: 1; display: grid; min-width: 0; }
.member-name { font-weight: 500; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.me { color: #98a2b3; font-weight: 400; }
.member-sub { font-size: 12px; color: #98a2b3; }
.owner-tag { font-size: 12px; color: #b54708; background: #fffaeb; border-radius: 4px; padding: 0 6px; }
</style>
