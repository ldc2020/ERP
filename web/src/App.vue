<template>
  <ConfigProvider :locale="zhCN">
    <div id="app">
      <router-view />
    </div>
  </ConfigProvider>
</template>

<script lang="ts" setup>
import { ConfigProvider } from 'ant-design-vue';
import zhCN from 'ant-design-vue/es/locale/zh_CN';
import dayjs from 'dayjs';
import { onMounted, onBeforeUnmount } from 'vue';
import 'dayjs/locale/zh-cn';
import { useRouter } from "vue-router";

dayjs.locale('zh-cn');

// Safari can handle pinch gestures independently of the viewport scale hint.
function keepTouchScale(event: Event) {
  if (window.matchMedia('(pointer: coarse)').matches) event.preventDefault()
}
onMounted(() => document.addEventListener('gesturestart', keepTouchScale, { passive: false }))
onBeforeUnmount(() => document.removeEventListener('gesturestart', keepTouchScale))

// 禁用Promise reject输出控制台
window.addEventListener('unhandledrejection', function browserRejectionHandler(event) {
  event && event.preventDefault()
})

</script>

<style>
 * {
  margin: 0;
  padding: 0;
 }
 body,html {
  margin: 0;
  width: 100%;
  height: 100vh;
}
.ant-page-header {
  padding: 20px 0;
}
.ant-table-thead>tr>th {
  padding: 12px 8px !important;
}
.ant-table-wrapper .ant-table-tbody>tr>td {
  padding: 12px 8px;
}
.ant-modal .ant-modal-header {
  margin-bottom: 20px;
}
@media (pointer: coarse) {
  html, body { touch-action: pan-x pan-y; }
  input, textarea, select, .ant-input, .ant-select-selection-search-input {
    font-size: 16px !important;
  }
}
@media (max-width: 760px) {
  .ant-layout-content, .ant-card, .ant-form-item, .ant-form-row, .ant-table-wrapper {
    min-width: 0;
    max-width: 100%;
  }
  .ant-card .ant-card-body { padding: 16px; }
  .ant-drawer-content-wrapper { max-width: 100%; }
  .ant-table-wrapper .ant-table-container { overflow-x: auto; }
  .ant-card-head-title, .ant-descriptions-item-content { overflow-wrap: anywhere; }
  .ant-card .ant-card-head { padding-inline: 16px; }
}
</style>
