<template>
  <div v-if="tip" class="push-tip" role="status">
    <BellOutlined class="tip-icon" />
    <span class="tip-text">{{ tip.text }}</span>
    <a-button v-if="tip.action" type="primary" size="small" :loading="pushState.busy" @click="enable">开启</a-button>
    <a-button type="text" size="small" class="tip-close" aria-label="不再提示" @click="dismiss"><CloseOutlined /></a-button>
  </div>
</template>

<script setup>
import { computed, ref } from 'vue'
import { message } from 'ant-design-vue'
import { BellOutlined, CloseOutlined } from '@ant-design/icons-vue'
import storage from '@/auth/storage'
import { dismissTip, enablePush, pushState, tipDismissed } from '../push.js'

const dismissed = ref({})
const isDismissed = state => dismissed.value[state] || tipDismissed(state)

const TIPS = {
  enable: { text: '开启新消息通知，锁屏时也能收到同事的消息', action: true },
  install: { text: '在 Safari 点「分享 → 添加到主屏幕」，从主屏幕打开后可以开启新消息通知' },
  insecure: { text: '当前是 http:// 网址，收不到新消息通知。请用 https:// 开头的网址打开并重新添加到主屏幕；打不开时请联系管理员' },
}

// 按设备状态提示：能开就请员工点开启；iPhone 还没添加到主屏幕或站点不是 HTTPS 时说明原因
const tip = computed(() => {
  if (storage.get('Separate-Login')) return null
  let state = null
  if (pushState.support === 'ok') {
    if (!pushState.subscribed && pushState.permission === 'default') state = 'enable'
  } else if (pushState.ios && TIPS[pushState.support]) {
    state = pushState.support
  }
  return state && !isDismissed(state) ? { state, ...TIPS[state] } : null
})

async function enable() {
  try {
    await enablePush()
    message.success('已开启，新消息会通知到这台设备')
  } catch (error) {
    message.error(error?.response?.data?.message || error?.message || '开启失败，请重试')
  }
}

function dismiss() {
  const state = tip.value.state
  dismissTip(state)
  dismissed.value = { ...dismissed.value, [state]: true }
}
</script>

<style scoped>
.push-tip {
  display: flex; align-items: center; gap: 8px; margin: 0 14px 8px; padding: 8px 6px 8px 12px;
  border-radius: 10px; background: #eff6ff; color: #1d4ed8; font-size: 13px; line-height: 1.4;
}
.tip-icon { flex-shrink: 0; }
.tip-text { flex: 1; min-width: 0; }
.tip-close { flex-shrink: 0; color: #64748b; }
</style>
