<template>
  <section class="bot-panel">
    <div class="section-head">
      <h3>群机器人 <span class="count">{{ bots.length }}</span></h3>
      <a-button v-if="canManage && !dissolved" size="small" @click="openForm()"><PlusOutlined /> 添加</a-button>
    </div>
    <a-spin :spinning="loading">
      <p v-if="!bots.length" class="empty">
        {{ canManage ? '添加机器人后，外部系统可以往群里推送消息；配置外呼后，@它会调用外部接口。' : '本群还没有机器人。' }}
      </p>
      <div v-for="bot in bots" :key="bot.id" class="bot">
        <ChatAvatar :size="36" :name="bot.name" :src="bot.avatar || ''" :seed="`b${bot.id}`" kind="bot" />
        <div class="bot-text">
          <div class="bot-name">
            {{ bot.name }}
            <span v-if="bot.outgoing_enabled" class="tag tag-blue">外呼</span>
            <span v-if="bot.sign_required" class="tag">加签</span>
          </div>
          <div class="bot-desc">{{ bot.description || (bot.outgoing_enabled ? '@它的消息会发送到外部服务' : '接收外部推送') }}</div>
        </div>
        <a-dropdown v-if="canManage && !dissolved" :trigger="['click']" placement="bottomRight">
          <a-button type="text" size="small" aria-label="机器人操作"><EllipsisOutlined /></a-button>
          <template #overlay>
            <a-menu @click="({ key }) => act(key, bot)">
              <a-menu-item key="edit">编辑</a-menu-item>
              <a-menu-item key="reset">重置推送地址与密钥</a-menu-item>
              <a-menu-item key="calls">外呼记录</a-menu-item>
              <a-menu-divider />
              <a-menu-item key="delete" danger>移除机器人</a-menu-item>
            </a-menu>
          </template>
        </a-dropdown>
      </div>
    </a-spin>

    <a-modal v-model:open="formOpen" :title="editing ? '编辑机器人' : '添加机器人'" :confirm-loading="saving" @ok="save">
      <a-form layout="vertical" :model="form">
        <a-form-item label="名称" required :validate-status="form.name.trim() ? '' : 'error'" :help="form.name.trim() ? '' : '请填写机器人名称'">
          <a-input v-model:value="form.name" :maxlength="30" placeholder="例如：库存助手" />
        </a-form-item>
        <a-form-item label="简介">
          <a-input v-model:value="form.description" :maxlength="200" placeholder="一句话说明它做什么" />
        </a-form-item>
        <a-form-item label="推送加签">
          <a-switch v-model:checked="form.sign_required" />
          <span class="field-help">开启后外部推送需带 timestamp 和 sign 参数</span>
        </a-form-item>
        <template v-if="canConfigureOutgoing">
          <a-form-item label="外呼地址" :validate-status="form.outgoing_enabled && !form.outgoing_url.trim() ? 'error' : ''"
            :help="form.outgoing_enabled && !form.outgoing_url.trim() ? '开启外呼前请填写地址' : '群里有人 @ 机器人时，服务器把这条消息 POST 到这个地址'">
            <a-input v-model:value="form.outgoing_url" :maxlength="500" placeholder="https://example.com/erp-bot" />
          </a-form-item>
          <a-form-item label="开启外呼"><a-switch v-model:checked="form.outgoing_enabled" /></a-form-item>
        </template>
        <a-alert v-else type="info" show-icon message="外呼（被 @ 时调用外部接口）需要管理员授予「配置机器人外呼」权限。" />
      </a-form>
    </a-modal>

    <a-modal v-model:open="credentialsOpen" title="推送地址与密钥" :footer="null" :width="620">
      <a-alert type="warning" show-icon message="完整地址和密钥只显示这一次，请立即保存。遗失后可以重置，旧地址随即失效。" />
      <dl v-if="credentials" class="credentials">
        <dt>推送地址</dt>
        <dd><a-typography-paragraph :copyable="{ text: credentials.url }" class="mono">{{ credentials.url }}</a-typography-paragraph></dd>
        <dt>密钥（用于推送加签和校验外呼签名）</dt>
        <dd><a-typography-paragraph :copyable="{ text: credentials.secret }" class="mono">{{ credentials.secret }}</a-typography-paragraph></dd>
        <dt>推送示例</dt>
        <dd><a-typography-paragraph :copyable="{ text: credentials.curl }"><pre class="mono">{{ credentials.curl }}</pre></a-typography-paragraph></dd>
      </dl>
      <p class="field-help">
        开启加签后，在地址后追加 <code>?timestamp=毫秒时间戳&amp;sign=签名</code>，
        签名为 Base64(HMAC-SHA256(密钥, 时间戳 + "\n" + 密钥))，需做 URL 编码，与钉钉自定义机器人的算法相同。
        外呼请求头 <code>X-ERP-Signature</code> 为 Base64(HMAC-SHA256(密钥, 时间戳 + "\n" + 请求体))。
      </p>
    </a-modal>

    <a-modal v-model:open="callsOpen" :title="`外呼记录 · ${callsBot?.name || ''}`" :footer="null" :width="680">
      <a-table :data-source="calls" :loading="callsLoading" row-key="id" size="small" :pagination="false" :scroll="{ y: 360 }">
        <a-table-column title="时间" data-index="created_at" :width="150">
          <template #default="{ text }">{{ new Date(text).toLocaleString('zh-CN') }}</template>
        </a-table-column>
        <a-table-column title="结果" data-index="status" :width="80">
          <template #default="{ text }">
            <a-tag :color="text === 'success' ? 'green' : text === 'failed' ? 'red' : 'blue'">{{ statusText[text] || text }}</a-tag>
          </template>
        </a-table-column>
        <a-table-column title="状态码" data-index="http_status" :width="70" />
        <a-table-column title="耗时" data-index="latency_ms" :width="80">
          <template #default="{ text }">{{ text == null ? '—' : `${text} ms` }}</template>
        </a-table-column>
        <a-table-column title="原因" data-index="error" />
      </a-table>
    </a-modal>
  </section>
</template>

<script setup>
import { reactive, ref, watch } from 'vue'
import { Modal, message } from 'ant-design-vue'
import { EllipsisOutlined, PlusOutlined } from '@ant-design/icons-vue'
import ChatAvatar from './ChatAvatar.vue'
import { chatApi } from '../api.js'

const props = defineProps({
  conversationId: { type: Number, required: true },
  dissolved: Boolean,
})
const emit = defineEmits(['changed'])
const statusText = { success: '成功', failed: '失败', pending: '进行中' }

const bots = ref([])
const canManage = ref(false)
const canConfigureOutgoing = ref(false)
const loading = ref(false)
const formOpen = ref(false)
const saving = ref(false)
const editing = ref(null)
const form = reactive({ name: '', description: '', sign_required: false, outgoing_url: '', outgoing_enabled: false })
const credentialsOpen = ref(false)
const credentials = ref(null)
const callsOpen = ref(false)
const callsBot = ref(null)
const calls = ref([])
const callsLoading = ref(false)

async function load() {
  loading.value = true
  try {
    const result = await chatApi.listBots(props.conversationId)
    bots.value = result.items
    canManage.value = result.can_manage
    canConfigureOutgoing.value = result.can_configure_outgoing
  } finally {
    loading.value = false
  }
}
watch(() => props.conversationId, load, { immediate: true })

async function openForm(bot = null) {
  await load()  // 刷新外呼权限：管理员可能刚刚授予或收回
  if (bot) bot = bots.value.find(item => item.id === bot.id) || bot
  editing.value = bot
  Object.assign(form, {
    name: bot?.name || '', description: bot?.description || '', sign_required: Boolean(bot?.sign_required),
    outgoing_url: bot?.outgoing_url || '', outgoing_enabled: Boolean(bot?.outgoing_enabled),
  })
  formOpen.value = true
}

function showCredentials(result) {
  const url = `${window.location.origin}${result.webhook_path}`
  credentials.value = {
    url, secret: result.secret,
    curl: `curl -X POST '${url}' \\\n  -H 'Content-Type: application/json' \\\n  -d '{"msgtype":"text","text":{"content":"来自外部系统的消息"}}'`,
  }
  credentialsOpen.value = true
}

async function save() {
  if (!form.name.trim() || (form.outgoing_enabled && !form.outgoing_url.trim())) return
  const body = { name: form.name.trim(), description: form.description.trim() || null, sign_required: form.sign_required }
  if (canConfigureOutgoing.value) Object.assign(body, { outgoing_url: form.outgoing_url.trim() || null, outgoing_enabled: form.outgoing_enabled })
  saving.value = true
  try {
    if (editing.value) {
      await chatApi.updateBot(editing.value.id, body)
      message.success('已保存')
    } else {
      showCredentials(await chatApi.createBot(props.conversationId, body))
    }
    formOpen.value = false
    await load()
    emit('changed')
  } finally {
    saving.value = false
  }
}

async function showCalls(bot) {
  callsBot.value = bot
  callsOpen.value = true
  callsLoading.value = true
  try {
    calls.value = await chatApi.botCalls(bot.id)
  } finally {
    callsLoading.value = false
  }
}

function act(key, bot) {
  if (key === 'edit') openForm(bot)
  else if (key === 'calls') showCalls(bot)
  else if (key === 'reset') {
    Modal.confirm({
      title: `重置「${bot.name}」的推送地址与密钥？`, content: '旧地址立即失效，使用旧密钥的外部系统需要更新。',
      okText: '重置', onOk: async () => showCredentials(await chatApi.resetBot(bot.id)),
    })
  } else if (key === 'delete') {
    Modal.confirm({
      title: `移除机器人「${bot.name}」？`, content: '推送地址随即失效，历史消息保留。', okText: '移除', okType: 'danger',
      onOk: async () => { await chatApi.deleteBot(bot.id); await load(); emit('changed') },
    })
  }
}

defineExpose({ reload: load })
</script>

<style scoped>
.section-head { display: flex; align-items: center; justify-content: space-between; margin-bottom: 8px; }
h3 { margin: 0; font-size: 14px; font-weight: 600; }
.count { color: #98a2b3; font-weight: 400; margin-left: 4px; }
.empty { color: #98a2b3; font-size: 13px; margin: 4px 0 0; }
.bot { display: flex; align-items: center; gap: 10px; padding: 8px 0; }
.bot-text { flex: 1; min-width: 0; }
.bot-name { font-weight: 500; display: flex; align-items: center; gap: 6px; }
.bot-desc { font-size: 12px; color: #98a2b3; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.tag { font-size: 11px; font-weight: 400; color: #667085; border: 1px solid #e4e7ec; border-radius: 4px; padding: 0 4px; }
.tag-blue { color: #1677ff; border-color: #91caff; }
.field-help { color: #98a2b3; font-size: 12px; margin-left: 8px; }
p.field-help { margin: 8px 0 0; line-height: 1.7; }
.credentials { margin: 16px 0 0; }
.credentials dt { color: #667085; font-size: 12px; margin-bottom: 4px; }
.credentials dd { margin: 0 0 8px; }
.mono { font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: 12px; word-break: break-all; }
pre.mono { white-space: pre-wrap; margin: 0; background: #f9fafb; padding: 8px; border-radius: 6px; }
</style>
