<template>
  <a-card title="待处理的收货单" :loading="loading">
    <template #extra><router-link to="/purchase/receipts?status=draft">全部草稿</router-link></template>
    <a-alert v-if="failed" type="error" message="待处理单据加载失败">
      <template #action><a-button size="small" @click="load">重试</a-button></template>
    </a-alert>
    <template v-else>
      <section v-for="group in groups" :key="group.key" class="group">
        <h3>{{ group.title }} <a-badge :count="group.total" :number-style="{ backgroundColor: group.color }" show-zero /></h3>
        <p v-if="!group.items.length" class="empty">{{ group.empty }}</p>
        <router-link v-for="item in group.items" :key="item.id" class="row"
          :to="{ path: '/purchase/receipts', query: { id: item.id } }">
          <span class="no">{{ item.no }}</span>
          <span class="meta">{{ item.partner_name }} · {{ item.warehouse_name }} · {{ item.business_date }}</span>
        </router-link>
        <router-link v-if="group.total > group.items.length" class="more" to="/purchase/receipts?status=draft">
          还有 {{ group.total - group.items.length }} 张
        </router-link>
      </section>
    </template>
  </a-card>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import { pendingReceipts } from './api'

const loading = ref(true)
const failed = ref(false)
const data = ref({})
const groups = computed(() => [
  data.value.to_confirm && {
    key: 'to_confirm', title: '等待确认收货', color: '#d4380d', empty: '没有等待确认的收货单', ...data.value.to_confirm,
  },
  data.value.my_drafts && {
    key: 'my_drafts', title: '我录入的草稿', color: '#1677ff', empty: '没有未提交确认的草稿', ...data.value.my_drafts,
  },
].filter(Boolean))

async function load() {
  loading.value = true
  failed.value = false
  try {
    data.value = (await pendingReceipts()).data.data
  } catch {
    failed.value = true
  } finally {
    loading.value = false
  }
}

onMounted(load)
</script>

<style scoped>
.group + .group { margin-top: 16px; }
h3 { display: flex; align-items: center; gap: 8px; margin: 0 0 8px; font-size: 15px; }
.empty { margin: 0; color: #8a97a5; }
.row { display: flex; flex-direction: column; padding: 8px 0; border-top: 1px solid #edf0f3; }
.no { font-weight: 600; }
.meta { color: #526170; font-size: 13px; }
.more { display: inline-block; margin-top: 6px; }
</style>
