<template>
  <a-card title="公司联系信息" :loading="loading">
    <template #extra><router-link to="/company-profile">公司资料</router-link></template>
    <a-alert v-if="failed" type="error" message="公司资料加载失败">
      <template #action><a-button size="small" @click="load">重试</a-button></template>
    </a-alert>
    <a-descriptions v-else-if="profile" :column="1" size="small">
      <a-descriptions-item label="公司">{{ profile.name }}</a-descriptions-item>
      <a-descriptions-item label="电话">{{ profile.phone || '尚未填写' }}</a-descriptions-item>
      <a-descriptions-item label="地址">{{ profile.address || '尚未填写' }}</a-descriptions-item>
    </a-descriptions>
    <a-empty v-else description="尚未填写公司资料" />
  </a-card>
</template>

<script setup>
import { onMounted, ref } from 'vue'
import request from '@/utils/axios'

const loading = ref(true)
const failed = ref(false)
const profile = ref(null)
async function load() {
  loading.value = true
  failed.value = false
  try {
    const { data } = await request.get('/api/system/company/profile', { silent: true })
    profile.value = data.data.profile
  } catch {
    failed.value = true
  } finally {
    loading.value = false
  }
}
onMounted(load)
</script>
