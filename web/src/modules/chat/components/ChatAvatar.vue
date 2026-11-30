<template>
  <span class="chat-avatar" :class="`is-${kind}`" :style="style" :title="name" aria-hidden="true">
    <img v-if="src && !failed" :src="src" alt="" @error="failed = true">
    <TeamOutlined v-else-if="kind === 'group'" />
    <RobotOutlined v-else-if="kind === 'bot'" />
    <template v-else>{{ initials(name) }}</template>
  </span>
</template>

<script setup>
import { computed, ref, watch } from 'vue'
import { RobotOutlined, TeamOutlined } from '@ant-design/icons-vue'
import { avatarColor, initials } from '../format.js'

const props = defineProps({
  name: { type: String, default: '' },
  src: { type: String, default: '' },
  seed: { type: [String, Number], default: '' },
  size: { type: Number, default: 40 },
  kind: { type: String, default: 'user' },
})
const failed = ref(false)
watch(() => props.src, () => { failed.value = false })
const style = computed(() => ({
  width: `${props.size}px`, height: `${props.size}px`, fontSize: `${Math.round(props.size * 0.42)}px`,
  background: props.src && !failed.value ? '#f2f4f7' : avatarColor(props.seed || props.name),
}))
</script>

<style scoped>
.chat-avatar {
  display: inline-flex; align-items: center; justify-content: center; flex-shrink: 0;
  border-radius: 50%; color: #fff; font-weight: 600; overflow: hidden; user-select: none;
}
.chat-avatar.is-group, .chat-avatar.is-bot { border-radius: 10px; }
.chat-avatar img { width: 100%; height: 100%; object-fit: cover; }
</style>
