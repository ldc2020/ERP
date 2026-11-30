<template>
  <div class="composer" :class="{ disabled }">
    <div v-if="panelOpen" class="mention-panel" role="listbox" aria-label="选择要 @ 的成员">
      <button
        v-for="(item, index) in options" :key="`${item.type}:${item.id ?? 'all'}`" type="button" role="option"
        class="mention-option" :class="{ active: index === activeIndex }" :aria-selected="index === activeIndex"
        @mousedown.prevent="pick(item)" @mouseenter="activeIndex = index"
      >
        <ChatAvatar :size="24" :name="item.label" :src="item.avatar || ''" :seed="item.type === 'bot' ? `b${item.id}` : item.id"
          :kind="item.type === 'bot' ? 'bot' : item.type === 'all' ? 'group' : 'user'" />
        <span>{{ item.label }}</span>
        <span v-if="item.type === 'bot'" class="option-hint">机器人</span>
        <span v-else-if="item.username" class="option-hint">{{ item.username }}</span>
      </button>
    </div>

    <div class="composer-tools">
      <a-popover v-model:open="emojiOpen" trigger="click" placement="topLeft" overlay-class-name="chat-emoji-popover">
        <template #content>
          <div class="emoji-grid">
            <button v-for="emoji in EMOJIS" :key="emoji" type="button" class="emoji" @click="insertText(emoji)">{{ emoji }}</button>
          </div>
        </template>
        <a-button type="text" size="small" :disabled="disabled" aria-label="插入表情"><SmileOutlined /></a-button>
      </a-popover>
      <a-button v-if="candidates.length" type="text" size="small" :disabled="disabled" aria-label="@ 成员" @click="startMention">@</a-button>
    </div>

    <textarea
      ref="input" :value="modelValue" class="composer-input" rows="1" maxlength="4000" aria-label="聊天消息"
      :placeholder="disabled ? disabledReason : placeholder" :disabled="disabled"
      @input="onInput" @keydown="onKeydown" @click="refreshMention" @blur="closePanelSoon"
    />
    <div class="composer-foot">
      <span class="hint">
        <template v-if="modelValue.length > 3500">{{ modelValue.length }} / 4000</template>
        <template v-else-if="!disabled">Enter 发送，Shift + Enter 换行</template>
      </span>
      <a-button type="primary" :disabled="disabled || !modelValue.trim()" @click="submit"><SendOutlined /> 发送</a-button>
    </div>
  </div>
</template>

<script setup>
import { computed, nextTick, ref, watch } from 'vue'
import { SendOutlined, SmileOutlined } from '@ant-design/icons-vue'
import ChatAvatar from './ChatAvatar.vue'
import { activeMention, filterCandidates, insertMention, mentionsInText } from '../mentions.js'

const EMOJIS = [
  '😀', '😄', '😂', '🤣', '😊', '😉', '😍', '😘', '😎', '🤔', '😅', '😭', '😡', '😱', '😴', '🙄',
  '😏', '🥳', '🤝', '👍', '👎', '👌', '✌️', '🙏', '👏', '💪', '🙌', '👀', '❤️', '💔', '🔥', '⭐',
  '🎉', '🎁', '✅', '❌', '⚠️', '❓', '❗', '💯', '📦', '🚚', '🏭', '💰', '📈', '📉', '📝', '📅',
  '⏰', '☕', '🍵', '🌹', '🌞', '🌙', '☔', '🎂', '🍻', '🧧', '🆗', '🆕', '🔔', '📌',
]

const props = defineProps({
  modelValue: { type: String, default: '' },
  candidates: { type: Array, default: () => [] },
  disabled: Boolean,
  disabledReason: { type: String, default: '' },
  placeholder: { type: String, default: '输入消息' },
  focusKey: { type: [Number, String], default: null },
})
const emit = defineEmits(['update:modelValue', 'send'])

const input = ref(null)
const emojiOpen = ref(false)
const mention = ref(null)
const activeIndex = ref(0)
const options = computed(() => mention.value ? filterCandidates(props.candidates, mention.value.query) : [])
const panelOpen = computed(() => Boolean(mention.value) && options.value.length > 0)

function resize() {
  const el = input.value
  if (!el) return
  el.style.height = 'auto'
  el.style.height = `${Math.min(el.scrollHeight, 6 * 22 + 16)}px`
}

function refreshMention() {
  const el = input.value
  if (!el || !props.candidates.length) { mention.value = null; return }
  const next = activeMention(el.value, el.selectionStart)
  if (next?.query !== mention.value?.query) activeIndex.value = 0
  mention.value = next
}

function onInput(event) {
  emit('update:modelValue', event.target.value)
  nextTick(() => { resize(); refreshMention() })
}

function setValue(text, caret) {
  emit('update:modelValue', text)
  nextTick(() => {
    const el = input.value
    if (!el) return
    el.focus()
    el.setSelectionRange(caret, caret)
    resize()
    refreshMention()
  })
}

function pick(item) {
  if (!mention.value) return
  const result = insertMention(props.modelValue, mention.value, item.label)
  mention.value = null
  setValue(result.text, result.caret)
}

function insertText(text) {
  const el = input.value
  const start = el ? el.selectionStart : props.modelValue.length
  const end = el ? el.selectionEnd : props.modelValue.length
  emojiOpen.value = false
  setValue(props.modelValue.slice(0, start) + text + props.modelValue.slice(end), start + text.length)
}

function startMention() {
  const el = input.value
  const start = el ? el.selectionStart : props.modelValue.length
  const needsSpace = start > 0 && !/\s$/.test(props.modelValue.slice(0, start))
  insertText(needsSpace ? ' @' : '@')
}

let closeTimer
function closePanelSoon() {
  clearTimeout(closeTimer)
  closeTimer = setTimeout(() => { mention.value = null }, 150)
}

function submit() {
  const content = props.modelValue
  if (props.disabled || !content.trim()) return
  emit('send', { content, mentions: mentionsInText(content, props.candidates) })
  mention.value = null
  nextTick(resize)
}

function onKeydown(event) {
  if (panelOpen.value) {
    if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
      event.preventDefault()
      const step = event.key === 'ArrowDown' ? 1 : -1
      activeIndex.value = (activeIndex.value + step + options.value.length) % options.value.length
      return
    }
    if ((event.key === 'Enter' || event.key === 'Tab') && !event.isComposing && event.keyCode !== 229) {
      event.preventDefault()
      pick(options.value[activeIndex.value])
      return
    }
    if (event.key === 'Escape') {
      mention.value = null
      return
    }
  }
  if (event.key === 'Enter' && !event.shiftKey && !event.isComposing && event.keyCode !== 229) {
    event.preventDefault()
    submit()
  }
}

watch(() => props.modelValue, () => nextTick(resize))
// 桌面端切换会话后把光标放进输入框；历史加载完成前输入框处于禁用状态，启用后再聚焦。
let wantFocus = false
function focusIfWanted() {
  if (!wantFocus || props.disabled || !window.matchMedia?.('(min-width: 761px)').matches) return
  wantFocus = false
  input.value?.focus()
}
watch(() => props.focusKey, () => {
  mention.value = null
  wantFocus = true
  nextTick(() => { resize(); focusIfWanted() })
}, { immediate: true })
watch(() => props.disabled, () => nextTick(focusIfWanted))
</script>

<style scoped>
.composer { position: relative; border-top: 1px solid var(--chat-line); padding: 6px 16px 12px; background: #fff; }
.composer-tools { display: flex; gap: 2px; margin-bottom: 2px; }
.composer-input {
  display: block; width: 100%; resize: none; border: 0; outline: none; padding: 4px 2px; background: transparent;
  font: inherit; font-size: 14px; line-height: 22px; min-height: 30px; color: #1d2939;
}
.composer-input::placeholder { color: #98a2b3; }
.composer-foot { display: flex; align-items: center; justify-content: space-between; gap: 12px; }
.hint { font-size: 12px; color: #98a2b3; }
.mention-panel {
  position: absolute; left: 16px; bottom: calc(100% - 4px); z-index: 5; width: min(280px, calc(100% - 32px));
  max-height: 260px; overflow-y: auto; background: #fff; border: 1px solid #eaecf0; border-radius: 10px;
  box-shadow: 0 8px 24px #1018281f; padding: 4px;
}
.mention-option {
  display: flex; align-items: center; gap: 8px; width: 100%; border: 0; background: none; padding: 6px 8px;
  border-radius: 6px; cursor: pointer; text-align: left; font: inherit; color: #1d2939;
}
.mention-option.active { background: #f2f4f7; }
.option-hint { margin-left: auto; font-size: 12px; color: #98a2b3; }
.emoji-grid { display: grid; grid-template-columns: repeat(8, 32px); gap: 2px; }
.emoji { width: 32px; height: 32px; border: 0; background: none; font-size: 20px; cursor: pointer; border-radius: 6px; }
.emoji:hover { background: #f2f4f7; }
@media (max-width: 760px) {
  .composer { padding: 4px 10px calc(8px + env(safe-area-inset-bottom)); }
  .hint { display: none; }
  .composer-foot { justify-content: flex-end; }
  .composer-input { font-size: 16px; }
}
</style>
