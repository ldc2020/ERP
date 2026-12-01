<template>
  <aside class="conv-list" aria-label="会话列表">
    <header class="conv-head">
      <a-input v-model:value="keyword" placeholder="搜索会话" allow-clear aria-label="搜索会话">
        <template #prefix><SearchOutlined class="muted" /></template>
      </a-input>
      <a-dropdown :trigger="['click']" placement="bottomRight">
        <a-button shape="circle" type="primary" aria-label="发起聊天"><PlusOutlined /></a-button>
        <template #overlay>
          <a-menu @click="({ key }) => emit(key)">
            <a-menu-item key="new-direct"><UserOutlined /> 发起单聊</a-menu-item>
            <a-menu-item key="new-group"><TeamOutlined /> 创建群聊</a-menu-item>
            <template v-if="pushState.support === 'ok'">
              <a-menu-divider />
              <template v-if="pushState.subscribed">
                <a-menu-item key="push-test"><BellOutlined /> 发送测试通知</a-menu-item>
                <a-menu-item key="push-disable"><BellOutlined /> 关闭新消息通知</a-menu-item>
              </template>
              <a-menu-item v-else key="push-enable"><BellOutlined /> 开启新消息通知</a-menu-item>
            </template>
            <a-menu-divider />
            <a-menu-item key="second-login"><LoginOutlined /> 以其他账号登录（新标签页）</a-menu-item>
          </a-menu>
        </template>
      </a-dropdown>
    </header>
    <PushPrompt />

    <div class="conv-scroll">
      <template v-if="loading && !conversations.length">
        <div v-for="index in 4" :key="index" class="conv-skeleton"><a-skeleton active avatar :title="false" :paragraph="{ rows: 2 }" /></div>
      </template>
      <div v-else-if="!conversations.length" class="conv-empty">
        <MessageOutlined class="empty-icon" />
        <p>还没有会话</p>
        <a-space>
          <a-button size="small" @click="emit('new-direct')">发起单聊</a-button>
          <a-button size="small" @click="emit('new-group')">创建群聊</a-button>
        </a-space>
      </div>
      <p v-else-if="!filtered.length" class="conv-none">没有匹配的会话</p>
      <button
        v-for="item in filtered" :key="item.id" type="button" class="conv-item"
        :class="{ active: item.id === selectedId, unread: item.unread_count > 0 }"
        :aria-current="item.id === selectedId ? 'true' : undefined"
        @click="emit('select', item.id)"
      >
        <a-badge :count="item.unread_count" :overflow-count="99" :offset="[-2, 2]">
          <ChatAvatar
            :name="item.name" :seed="item.kind === 'group' ? `g${item.id}` : item.peer?.id"
            :src="item.peer?.avatar || ''" :kind="item.kind === 'group' ? 'group' : 'user'" :size="42"
          />
        </a-badge>
        <span class="conv-body">
          <span class="conv-top">
            <span class="conv-name">{{ item.name }}</span>
            <span v-if="item.kind === 'group'" class="conv-count">{{ item.member_count }}</span>
            <span v-if="item.dissolved" class="conv-flag">已解散</span>
            <span v-else-if="item.peer && !item.peer.available" class="conv-flag">已停用</span>
            <span class="conv-time">{{ listTime(item.last_message?.created_at) }}</span>
          </span>
          <span class="conv-preview">
            <span v-if="item.mentioned_me" class="mention-flag">[有人@我]</span>{{ previewText(item, currentUserId) }}
          </span>
        </span>
      </button>
    </div>
  </aside>
</template>

<script setup>
import { computed, ref } from 'vue'
import {
  BellOutlined, LoginOutlined, MessageOutlined, PlusOutlined, SearchOutlined, TeamOutlined, UserOutlined,
} from '@ant-design/icons-vue'
import ChatAvatar from './ChatAvatar.vue'
import PushPrompt from './PushPrompt.vue'
import { pushState } from '../push.js'
import { listTime, previewText } from '../format.js'

const props = defineProps({
  conversations: { type: Array, required: true },
  selectedId: { type: Number, default: null },
  currentUserId: { type: Number, default: null },
  loading: Boolean,
})
const emit = defineEmits(['select', 'new-direct', 'new-group', 'second-login', 'push-enable', 'push-test', 'push-disable'])
const keyword = ref('')
const filtered = computed(() => {
  const text = keyword.value.trim().toLowerCase()
  if (!text) return props.conversations
  return props.conversations.filter(item => (item.name || '').toLowerCase().includes(text)
    || (item.peer?.username || '').toLowerCase().includes(text))
})
</script>

<style scoped>
.conv-list { display: flex; flex-direction: column; min-height: 0; border-right: 1px solid var(--chat-line); background: var(--chat-side); }
.conv-head { display: flex; gap: 10px; align-items: center; padding: 14px 14px 10px; }
.conv-scroll { flex: 1; overflow-y: auto; padding: 0 8px 12px; }
.conv-item {
  display: flex; gap: 12px; align-items: center; width: 100%; padding: 10px; margin-bottom: 2px;
  border: 0; border-radius: 10px; background: transparent; text-align: left; cursor: pointer; font: inherit; color: inherit;
}
.conv-item:hover { background: var(--chat-hover); }
.conv-item.active { background: var(--chat-active); }
.conv-item:focus-visible { outline: 2px solid #1677ff; outline-offset: -2px; }
.conv-body { flex: 1; min-width: 0; display: grid; gap: 3px; }
.conv-top { display: flex; align-items: baseline; gap: 6px; min-width: 0; }
.conv-name { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; font-weight: 500; color: #1d2939; }
.conv-item.unread .conv-name { font-weight: 600; }
.conv-count { color: #98a2b3; font-size: 12px; }
.conv-flag { flex-shrink: 0; font-size: 11px; color: #98a2b3; border: 1px solid #e4e7ec; border-radius: 4px; padding: 0 4px; }
.conv-time { margin-left: auto; flex-shrink: 0; font-size: 12px; color: #98a2b3; }
.conv-preview { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; font-size: 13px; color: #667085; }
.mention-flag { color: #d92d20; margin-right: 2px; }
.conv-empty { text-align: center; padding: 48px 16px; color: #667085; }
.empty-icon { font-size: 36px; color: #d0d5dd; }
.conv-none { text-align: center; color: #98a2b3; padding: 24px 0; }
.conv-skeleton { padding: 10px; }
.muted { color: #98a2b3; }
</style>
