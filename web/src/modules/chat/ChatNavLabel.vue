<template>
  <span class="chat-nav-label">员工聊天<a-badge v-if="chatUnread.total" :count="chatUnread.total" :overflow-count="99" class="nav-badge" /></span>
</template>

<script setup>
import { chatUnread } from './unread.js'
</script>

<style scoped>
.chat-nav-label { display: inline-flex; align-items: center; gap: 8px; }
.nav-badge :deep(.ant-badge-count) { box-shadow: none; }
</style>
