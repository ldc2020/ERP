<template>
  <div class="message-area">
    <div ref="scroller" class="message-scroll" role="log" aria-live="polite" aria-label="聊天记录" @scroll.passive="onScroll">
      <div class="history-edge">
        <a-spin v-if="loadingOlder" size="small" />
        <a-button v-else-if="hasOlder" type="link" size="small" @click="emit('load-older')">加载更早消息</a-button>
      </div>
      <div v-if="loadingMessages && !messages.length" class="message-loading"><a-spin /></div>
      <div v-else-if="!messages.length" class="message-empty">还没有消息，发送第一条问候吧</div>

      <template v-for="item in timeline" :key="item.key">
        <div v-if="item.type === 'day'" class="day-divider"><span>{{ item.label }}</span></div>
        <div v-else-if="item.type === 'system'" class="system-line">{{ item.message.content }}</div>
        <div v-else class="msg" :class="{ mine: item.mine, continued: !item.showSender }">
          <ChatAvatar
            v-if="item.showSender" class="msg-avatar" :size="36" :name="senderName(item.message)"
            :src="item.message.sender?.avatar || ''" :seed="item.message.sender_type === 'bot' ? `b${item.message.bot_id}` : item.message.sender_id"
            :kind="item.message.sender_type === 'bot' ? 'bot' : 'user'"
          />
          <span v-else class="msg-avatar-gap" />
          <div class="msg-main">
            <div v-if="item.showSender" class="msg-meta">
              <span v-if="!item.mine && (isGroup || item.message.sender_type === 'bot')" class="msg-name">{{ senderName(item.message) }}</span>
              <span v-if="item.message.sender_type === 'bot'" class="bot-tag">机器人</span>
              <span class="msg-time">{{ clockTime(item.message.created_at) }}</span>
            </div>
            <div v-if="item.message.reply_to_id" class="msg-quote">{{ quoteOf(item.message.reply_to_id) }}</div>
            <div class="msg-row">
              <div
                class="bubble"
                :class="{ markdown: item.message.kind === 'markdown', 'mentions-me': mentionsMe(item.message), pending: item.message.status === 'sending' }"
                :title="new Date(item.message.created_at).toLocaleString('zh-CN')"
              >
                <div v-if="item.message.kind === 'markdown'" class="md" v-html="renderMarkdown(item.message.content)" />
                <template v-else>
                  <template v-for="(segment, index) in textSegments(item.message.content, mentionNames)" :key="index">
                    <a v-if="segment.type === 'link'" :href="segment.value" target="_blank" rel="noopener noreferrer">{{ segment.value }}</a>
                    <span v-else-if="segment.type === 'mention'" class="mention">{{ segment.value }}</span>
                    <template v-else>{{ segment.value }}</template>
                  </template>
                </template>
              </div>
              <span v-if="item.message.status === 'sending'" class="msg-state" aria-label="发送中"><LoadingOutlined /></span>
              <button
                v-else-if="item.message.status === 'failed'" type="button" class="msg-retry"
                :title="item.message.error || '发送失败'" @click="emit('retry', item.message.client_id)"
              ><ExclamationCircleFilled /> 重试</button>
            </div>
          </div>
        </div>
      </template>
    </div>
    <button v-if="newCount" type="button" class="new-pill" @click="scrollToBottom(true)">
      <ArrowDownOutlined /> {{ newCount }} 条新消息
    </button>
  </div>
</template>

<script setup>
import { computed, nextTick, ref, watch } from 'vue'
import { ArrowDownOutlined, ExclamationCircleFilled, LoadingOutlined } from '@ant-design/icons-vue'
import ChatAvatar from './ChatAvatar.vue'
import { buildTimeline, clockTime, senderName } from '../format.js'
import { renderMarkdown, textSegments } from '../markdown.js'

const props = defineProps({
  conversationId: { type: Number, default: null },
  messages: { type: Array, required: true },
  currentUserId: { type: Number, default: null },
  isGroup: Boolean,
  hasOlder: Boolean,
  loadingOlder: Boolean,
  loadingMessages: Boolean,
  mentionNames: { type: Array, default: () => [] },
})
const emit = defineEmits(['load-older', 'retry', 'at-bottom'])

const scroller = ref(null)
const atBottom = ref(true)
const newCount = ref(0)
const timeline = computed(() => buildTimeline(props.messages, props.currentUserId))
const byId = computed(() => new Map(props.messages.map(item => [item.id, item])))
const savedIds = list => list.filter(item => Number.isInteger(item.id)).map(item => item.id)

function quoteOf(id) {
  const original = byId.value.get(id)
  if (!original) return '回复一条较早的消息'
  const text = original.content.replace(/\s+/g, ' ')
  return `回复 ${senderName(original)}：${text.length > 60 ? `${text.slice(0, 60)}…` : text}`
}

function mentionsMe(message) {
  return message.sender_id !== props.currentUserId && (message.mentions || []).some(item => item.type === 'all'
    || (item.type === 'user' && item.id === props.currentUserId))
}

function isNearBottom() {
  const el = scroller.value
  return !el || el.scrollHeight - el.scrollTop - el.clientHeight < 80
}

function setAtBottom(value) {
  if (atBottom.value !== value) emit('at-bottom', value)
  atBottom.value = value
  if (value) newCount.value = 0
}

function scrollToBottom(smooth = false) {
  const el = scroller.value
  if (!el) return
  el.scrollTo({ top: el.scrollHeight, behavior: smooth ? 'smooth' : 'auto' })
  setAtBottom(true)
}

function onScroll() {
  setAtBottom(isNearBottom())
  if (scroller.value.scrollTop < 60 && props.hasOlder && !props.loadingOlder && !props.loadingMessages) emit('load-older')
}

watch(() => [props.conversationId, props.messages], async ([conversation, next], [previousConversation, previous]) => {
  const el = scroller.value
  if (!el) return
  if (conversation !== previousConversation) {
    newCount.value = 0
    await nextTick()
    scrollToBottom()
    return
  }
  const before = savedIds(previous || [])
  const after = savedIds(next)
  if (before.length && after.length && after[0] < before[0]) {
    // 加载了更早的消息：保持当前看到的位置不跳动。
    const fromBottom = el.scrollHeight - el.scrollTop
    await nextTick()
    el.scrollTop = el.scrollHeight - fromBottom
    return
  }
  const lastBefore = before.at(-1) || 0
  const incoming = next.filter(item => Number.isInteger(item.id) && item.id > lastBefore
    && !(item.sender_type === 'user' && item.sender_id === props.currentUserId))
  const ownPending = next.length > (previous?.length || 0) && next.at(-1)?.status === 'sending'
  const stick = atBottom.value || isNearBottom()
  await nextTick()
  if (stick || ownPending) scrollToBottom()
  else if (incoming.length) newCount.value += incoming.length
})

defineExpose({ scrollToBottom, isAtBottom: () => atBottom.value })
</script>

<style scoped>
.message-area { position: relative; flex: 1; min-height: 0; display: flex; }
.message-scroll { flex: 1; overflow-y: auto; padding: 8px 20px 16px; overflow-wrap: anywhere; }
.history-edge { display: flex; justify-content: center; min-height: 28px; align-items: center; }
.message-loading, .message-empty { display: flex; justify-content: center; padding: 48px 0; color: #98a2b3; }
.day-divider { display: flex; justify-content: center; margin: 14px 0 8px; }
.day-divider span { font-size: 12px; color: #98a2b3; background: #f2f4f7; padding: 2px 10px; border-radius: 10px; }
.system-line { text-align: center; font-size: 12px; color: #98a2b3; margin: 10px 32px; }

.msg { display: flex; gap: 10px; margin-top: 14px; align-items: flex-start; }
.msg.continued { margin-top: 4px; }
.msg.mine { flex-direction: row-reverse; }
.msg-avatar-gap { width: 36px; flex-shrink: 0; }
.msg-main { display: flex; flex-direction: column; max-width: min(72%, 640px); min-width: 0; }
.msg.mine .msg-main { align-items: flex-end; }
.msg-meta { display: flex; align-items: center; gap: 6px; font-size: 12px; color: #98a2b3; margin-bottom: 4px; }
.msg-name { color: #667085; }
.bot-tag { font-size: 11px; color: #1677ff; background: #e6f4ff; border-radius: 4px; padding: 0 4px; }
.msg-quote {
  font-size: 12px; color: #667085; background: #f2f4f7; border-left: 3px solid #d0d5dd;
  padding: 3px 8px; border-radius: 4px; margin-bottom: 4px; max-width: 100%;
  overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
}
.msg-row { display: flex; align-items: center; gap: 6px; max-width: 100%; }
.msg.mine .msg-row { flex-direction: row-reverse; }
.bubble {
  padding: 8px 12px; border-radius: 4px 12px 12px 12px; background: #fff; color: #1d2939;
  border: 1px solid #eaecf0; white-space: pre-wrap; line-height: 1.6; font-size: 14px; min-width: 0;
}
.msg.mine .bubble { background: #1677ff; color: #fff; border-color: #1677ff; border-radius: 12px 4px 12px 12px; }
.msg.mine .bubble a { color: #fff; text-decoration: underline; }
.bubble.pending { opacity: .75; }
.bubble.mentions-me { border-color: #fdb022; background: #fffaeb; }
.bubble.markdown { white-space: normal; }
.mention { color: #1677ff; font-weight: 500; }
.msg.mine .mention { color: #fff; text-decoration: underline; }
.msg-state { color: #98a2b3; }
.msg-retry { border: 0; background: none; color: #d92d20; cursor: pointer; font-size: 12px; white-space: nowrap; padding: 0; }
.new-pill {
  position: absolute; bottom: 12px; left: 50%; transform: translateX(-50%);
  border: 0; border-radius: 16px; padding: 4px 14px; background: #1677ff; color: #fff;
  box-shadow: 0 4px 12px #1677ff40; cursor: pointer; font-size: 13px;
}
.md :deep(p) { margin: 0 0 6px; }
.md :deep(p:last-child) { margin-bottom: 0; }
.md :deep(h3), .md :deep(h4), .md :deep(h5), .md :deep(h6) { margin: 2px 0 6px; font-size: 15px; font-weight: 600; }
.md :deep(ul), .md :deep(ol) { margin: 0 0 6px; padding-left: 20px; }
.md :deep(pre) { background: #f2f4f7; padding: 8px; border-radius: 6px; overflow-x: auto; margin: 0 0 6px; white-space: pre; }
.md :deep(code) { background: #f2f4f7; padding: 0 4px; border-radius: 4px; font-size: 13px; }
.md :deep(blockquote) { margin: 0 0 6px; padding-left: 8px; border-left: 3px solid #d0d5dd; color: #667085; }
@media (max-width: 760px) {
  .message-scroll { padding: 8px 12px 12px; }
  .msg-main { max-width: 80%; }
}
</style>
