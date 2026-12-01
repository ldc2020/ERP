<template>
  <section class="chat-shell" :class="{ mobile, 'show-pane': mobile && paneOpen }">
    <ConversationList
      class="chat-side"
      :conversations="conversations" :selected-id="mobile && !paneOpen ? null : selectedId"
      :current-user-id="currentUser.id" :loading="loadingContacts"
      @select="openConversation" @new-direct="openPicker('direct')" @new-group="openPicker('group')"
      @second-login="openSecondLogin"
      @push-enable="onPushEnable" @push-test="onPushTest" @push-disable="onPushDisable"
    />

    <main class="chat-pane" aria-label="聊天窗口">
      <template v-if="selected">
        <header class="pane-head">
          <a-button
            v-if="mobile" type="text" class="back" @click="paneOpen = false"
            :aria-label="otherUnread ? `返回会话列表，其他会话 ${otherUnread} 条未读` : '返回会话列表'"
          ><LeftOutlined /><span v-if="otherUnread" class="back-count">{{ otherUnread > 99 ? '99+' : otherUnread }}</span></a-button>
          <div class="pane-title">
            <span class="title-text">{{ selected.name }}</span>
            <span v-if="selected.kind === 'group'" class="title-count">（{{ selected.member_count }}）</span>
            <span v-if="selected.dissolved" class="title-flag">已解散</span>
            <span v-else-if="selected.peer && !selected.peer.available" class="title-flag">已停用</span>
          </div>
          <span v-if="selected.peer" class="title-sub">{{ selected.peer.username }}</span>
          <a-tooltip v-if="selected.kind === 'group'" title="群设置">
            <a-button type="text" aria-label="群设置" @click="drawerOpen = true"><SettingOutlined /></a-button>
          </a-tooltip>
          <a-tooltip v-else title="拉人建群">
            <a-button type="text" aria-label="拉人建群" @click="openPicker('group', [selected.peer])"><UsergroupAddOutlined /></a-button>
          </a-tooltip>
        </header>
        <button v-if="selected.announcement" type="button" class="announcement" @click="drawerOpen = true">
          <NotificationOutlined /> <span>{{ selected.announcement }}</span>
        </button>
        <a-alert v-if="syncError" class="pane-alert" type="warning" banner :message="`消息同步暂时中断，正在自动重试：${syncError}`">
          <template #action><a-button size="small" type="link" @click="poll">立即重试</a-button></template>
        </a-alert>
        <a-alert v-if="actionError" class="pane-alert" type="error" banner closable :message="actionError" @close="actionError = ''" />

        <MessageList
          ref="messageList"
          :conversation-id="selectedId" :messages="messages" :current-user-id="currentUser.id"
          :is-group="selected.kind === 'group'" :has-older="hasOlder" :loading-older="loadingOlder"
          :loading-messages="loadingMessages" :mention-names="mentionNames"
          @load-older="loadOlder" @retry="retryMessage" @at-bottom="value => { atBottom = value; maybeMarkRead() }"
        />
        <Composer
          v-model="draft" :candidates="candidates" :focus-key="selectedId"
          :disabled="!canSendTo(selected) || loadingMessages" :disabled-reason="disabledReason"
          :placeholder="selected.kind === 'group' ? '输入消息，@ 提及成员或机器人' : '输入消息'"
          @send="submit"
        />
      </template>
      <div v-else class="pane-empty">
        <MessageOutlined class="empty-icon" />
        <p>选择一个会话开始聊天</p>
        <a-space>
          <a-button @click="openPicker('direct')"><UserOutlined /> 发起单聊</a-button>
          <a-button type="primary" @click="openPicker('group')"><TeamOutlined /> 创建群聊</a-button>
        </a-space>
      </div>
    </main>

    <PeoplePicker
      v-model:open="pickerOpen" :mode="pickerMode" :initial="pickerInitial" :submitting="pickerBusy"
      @pick="startDirect" @create-group="createGroup"
    />
    <GroupDrawer
      v-model:open="drawerOpen" :conversation="selected?.kind === 'group' ? selected : null"
      :current-user-id="currentUser.id" :mobile="mobile"
      @updated="conversation => { upsertConversation(conversation); refreshGroupContext() }"
      @changed="poll(); refreshGroupContext()" @left="onLeft"
    />
  </section>
</template>

<script setup>
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { message } from 'ant-design-vue'
import {
  LeftOutlined, MessageOutlined, NotificationOutlined, SettingOutlined, TeamOutlined, UserOutlined,
  UsergroupAddOutlined,
} from '@ant-design/icons-vue'
import store from '@/store'
import { createUuid } from '@/utils/uuid'
import { chatApi } from './api.js'
import { useChat } from './useChat.js'
import { setChatUnread } from './unread.js'
import { closeNotifications, disablePush, enablePush, sendTestPush } from './push.js'
import ConversationList from './components/ConversationList.vue'
import MessageList from './components/MessageList.vue'
import Composer from './components/Composer.vue'
import PeoplePicker from './components/PeoplePicker.vue'
import GroupDrawer from './components/GroupDrawer.vue'

const router = useRouter()
const route = useRoute()
const currentUser = computed(() => store.state.user.basicInfo)
const mobileQuery = window.matchMedia('(max-width: 760px)')
const mobile = ref(mobileQuery.matches)
const paneOpen = ref(false)
const {
  conversations, selectedId, selected, messages, hasOlder, unreadTotal,
  loadingContacts, loadingMessages, loadingOlder, syncError, actionError,
  initialize, selectConversation, loadOlder, poll, start, stop, markRead,
  openDirect, adopt, forgetConversation, upsertConversation, canSendTo, sendMessage, retryMessage,
} = useChat({ api: chatApi, currentUser, autoSelect: !mobile.value })

// ---------------------------------------------------------------- 选择会话与已读
const messageList = ref(null)
const atBottom = ref(true)
const visible = ref(document.visibilityState === 'visible')

async function openConversation(id) {
  paneOpen.value = true
  atBottom.value = true
  await selectConversation(id)
  maybeMarkRead()
}

function maybeMarkRead() {
  if (!selected.value || !visible.value || !atBottom.value) return
  if (mobile.value && !paneOpen.value) return
  markRead()
  closeNotifications(selectedId.value)
}
// 手机会话页的返回箭头旁显示其他会话的未读数
const otherUnread = computed(() => Math.max(0, unreadTotal.value - (selected.value?.unread_count || 0)))

// 点通知打开 /chat?c=会话ID：进入对应会话
async function openFromLink() {
  const id = Number(route.query.c)
  if (!id) return
  router.replace({ query: { ...route.query, c: undefined } })
  if (!conversations.value.some(item => item.id === id)) await poll()
  if (conversations.value.some(item => item.id === id)) await openConversation(id)
}
watch(() => route.query.c, value => { if (value && ready.value) openFromLink() })
watch(() => [messages.value.length, selectedId.value], maybeMarkRead)
watch(unreadTotal, total => setChatUnread(total), { immediate: true })

function onVisibility() {
  visible.value = document.visibilityState === 'visible'
  if (visible.value) { poll(); maybeMarkRead() }
}
function onMediaChange(event) { mobile.value = event.matches }

// ---------------------------------------------------------------- 草稿与 @ 候选
const drafts = ref({})
const draft = computed({
  get: () => drafts.value[selectedId.value] || '',
  set: value => { drafts.value = { ...drafts.value, [selectedId.value]: value } },
})
const groupContext = ref({ id: null, members: [], bots: [] })

async function refreshGroupContext() {
  const conversation = selected.value
  if (!conversation || conversation.kind !== 'group') { groupContext.value = { id: null, members: [], bots: [] }; return }
  const id = conversation.id
  try {
    const [members, bots] = await Promise.all([chatApi.members(id), chatApi.listBots(id)])
    if (selectedId.value === id) groupContext.value = { id, members, bots: bots.items }
  } catch {
    // 候选列表只影响 @ 提示，加载失败不打断聊天
  }
}
watch(selectedId, refreshGroupContext)

const candidates = computed(() => {
  const conversation = selected.value
  if (!conversation || conversation.kind !== 'group' || groupContext.value.id !== conversation.id) return []
  const people = groupContext.value.members.filter(member => member.id !== currentUser.value.id).map(member => ({
    type: 'user', id: member.id, label: member.name || member.username, username: member.username, avatar: member.avatar,
  }))
  const bots = groupContext.value.bots.map(bot => ({ type: 'bot', id: bot.id, label: bot.name, avatar: bot.avatar }))
  const everyone = conversation.role === 'owner' ? [{ type: 'all', label: '所有人' }] : []
  return [...everyone, ...bots, ...people]
})
const mentionNames = computed(() => {
  const names = groupContext.value.members.map(member => member.name || member.username)
  return [...names, ...groupContext.value.bots.map(bot => bot.name), '所有人']
})
const disabledReason = computed(() => {
  if (!selected.value) return ''
  if (selected.value.dissolved) return '群聊已解散，不能再发送消息'
  if (selected.value.peer && !selected.value.peer.available) return '该员工已停用，无法发送新消息'
  return '正在加载消息…'
})

function submit({ content, mentions }) {
  if (content.length > 4000) return
  sendMessage({ roomId: selectedId.value, content, mentions })
  draft.value = ''
  messageList.value?.scrollToBottom()
}

// ---------------------------------------------------------------- 发起单聊、建群、退群
const pickerOpen = ref(false)
const pickerMode = ref('direct')
const pickerBusy = ref(false)
const pickerInitial = ref([])
function openPicker(mode, initial = []) {
  pickerMode.value = mode
  pickerInitial.value = initial.filter(Boolean)
  pickerOpen.value = true
}

async function startDirect(user) {
  pickerBusy.value = true
  try {
    await openDirect(user.id)
    pickerOpen.value = false
    paneOpen.value = true
  } finally {
    pickerBusy.value = false
  }
}

async function createGroup({ name, user_ids }) {
  pickerBusy.value = true
  try {
    const conversation = await chatApi.createGroup({ name, user_ids, client_id: createUuid() })
    pickerOpen.value = false
    paneOpen.value = true
    await adopt(conversation)
  } finally {
    pickerBusy.value = false
  }
}

function onLeft(id) {
  drawerOpen.value = false
  paneOpen.value = false
  forgetConversation(id)
  poll()
}

// ---------------------------------------------------------------- 新消息通知
const errorText = (error, fallback) => error?.response?.data?.message || error?.message || fallback

// 开启必须直接由点击触发：iPhone 只在用户点按时弹出通知授权
async function onPushEnable() {
  try {
    await enablePush()
    message.success('已开启，新消息会通知到这台设备')
  } catch (error) {
    message.error(errorText(error, '开启失败，请重试'))
  }
}

async function onPushTest() {
  try {
    await sendTestPush()
    message.success('测试通知已发出，几秒内会收到')
  } catch (error) {
    message.error(errorText(error, '发送失败，请稍后再试'))
  }
}

async function onPushDisable() {
  await disablePush()
  message.success('已关闭这台设备的新消息通知')
}

const drawerOpen = ref(false)
const secondLoginUrl = router.resolve('/login?separate=1').href
function openSecondLogin() {
  window.open(secondLoginUrl, '_blank', 'noopener,noreferrer')
}

// ---------------------------------------------------------------- 生命周期
let unmounted = false
const ready = ref(false)
onMounted(async () => {
  document.addEventListener('visibilitychange', onVisibility)
  mobileQuery.addEventListener?.('change', onMediaChange)
  await initialize()
  if (unmounted) return
  if (selectedId.value) paneOpen.value = !mobile.value
  await openFromLink()
  if (unmounted) return
  ready.value = true
  start()
})
onBeforeUnmount(() => {
  unmounted = true
  stop()
  document.removeEventListener('visibilitychange', onVisibility)
  mobileQuery.removeEventListener?.('change', onMediaChange)
})
</script>

<style scoped>
.chat-shell {
  --chat-line: #eaecf0; --chat-side: #fbfcfd; --chat-hover: #f2f4f7; --chat-active: #e6f0ff;
  display: grid; grid-template-columns: 300px minmax(0, 1fr);
  height: calc(100dvh - 64px - 32px); margin: 16px 0;
  background: #fff; border: 1px solid var(--chat-line); border-radius: 12px; overflow: hidden;
}
.chat-pane { display: flex; flex-direction: column; min-width: 0; min-height: 0; background: #f7f8fa; }
.pane-head {
  display: flex; align-items: center; gap: 8px; min-height: 56px; padding: 8px 12px 8px 20px;
  border-bottom: 1px solid var(--chat-line); background: #fff;
}
.pane-title { display: flex; align-items: baseline; min-width: 0; flex: 0 1 auto; }
.title-text { font-size: 16px; font-weight: 600; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.title-count { color: #98a2b3; }
.title-flag { margin-left: 8px; font-size: 12px; color: #98a2b3; border: 1px solid #e4e7ec; border-radius: 4px; padding: 0 4px; }
.title-sub { color: #98a2b3; font-size: 12px; margin-right: auto; }
.pane-head > .ant-btn:last-child { margin-left: auto; }
.announcement {
  display: flex; align-items: center; gap: 8px; width: 100%; border: 0; border-bottom: 1px solid #fef0c7;
  background: #fffcf5; color: #93370d; padding: 6px 20px; font: inherit; font-size: 13px; cursor: pointer; text-align: left;
}
.announcement span { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.pane-alert { flex-shrink: 0; }
.pane-empty { flex: 1; display: flex; flex-direction: column; align-items: center; justify-content: center; color: #667085; }
.empty-icon { font-size: 48px; color: #d0d5dd; margin-bottom: 8px; }

@media (max-width: 760px) {
  .chat-shell { grid-template-columns: 1fr; height: calc(100dvh - 64px - 12px); margin: 6px 0; border-radius: 10px; }
  .chat-shell .chat-pane { display: none; }
  .chat-shell.show-pane .chat-side { display: none; }
  .chat-shell.show-pane .chat-pane { display: flex; }
  .pane-head { padding: 6px 8px; }
  .back { display: inline-flex; align-items: center; gap: 2px; margin-right: -4px; padding-inline: 6px; }
  .back-count {
    min-width: 18px; height: 18px; padding: 0 5px; border-radius: 9px; background: #ff4d4f; color: #fff;
    font-size: 11px; line-height: 18px; text-align: center;
  }
}
</style>
