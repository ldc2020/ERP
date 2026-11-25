<template>
  <a-card title="服务目录">
    <a-input v-model:value="query" aria-label="搜索服务" placeholder="按服务名称搜索" allow-clear />
    <nav aria-label="服务目录" class="services">
      <router-link v-for="entry in matches" :key="entry.path" :to="entry.path">
        {{ entry.name }} <span aria-hidden="true">↗</span>
      </router-link>
    </nav>
    <a-empty v-if="!matches.length" description="没有匹配的服务" />
  </a-card>
</template>

<script setup>
import { computed, ref } from 'vue'
import { useRoute } from 'vue-router'
import store from '@/store'
import { listToTree } from '@/utils/util'
import { searchServices, serviceEntries } from './catalog.js'

const route = useRoute()
const query = ref('')
const entries = computed(() => serviceEntries(listToTree(store.state.user.routeList.map(menu => ({ ...menu, children: [] }))), route.path))
const matches = computed(() => searchServices(entries.value, query.value))
</script>

<style scoped>
.services { display: grid; grid-template-columns: repeat(auto-fit, minmax(130px, 1fr)); gap: 8px; margin-top: 16px; }
.services a { display: flex; justify-content: space-between; padding: 10px 12px; border: 1px solid #dbe4ec; border-radius: 6px; }
</style>
