<template>
  <main class="workplace">
    <header>
      <h1>员工服务台</h1>
      <p>{{ timeFix() }}，{{ user.name || user.username }}<span v-if="user.dept_name"> · {{ user.dept_name }}</span></p>
    </header>
    <AssignmentBoard />
    <div class="workspace-grid">
      <PersonalTasks />
      <aside>
        <ServiceCatalog />
        <CompanyContact />
      </aside>
    </div>
  </main>
</template>

<script setup>
import { computed } from 'vue'
import store from '@/store'
import { timeFix } from '@/utils/util'
import PersonalTasks from '@/modules/workplace/PersonalTasks.vue'
import AssignmentBoard from '@/modules/workplace/AssignmentBoard.vue'
import ServiceCatalog from '@/modules/workplace/ServiceCatalog.vue'
import CompanyContact from '@/modules/workplace/CompanyContact.vue'

const user = computed(() => store.state.user.basicInfo)
</script>

<style scoped>
.workplace { padding: 24px 0; }
header h1 { margin: 0; font-size: 26px; }
header p { margin: 4px 0 20px; color: #526170; }
.workspace-grid { display: grid; grid-template-columns: minmax(0, 3fr) minmax(0, 2fr); align-items: start; gap: 16px; }
aside { display: grid; gap: 16px; }
@media (max-width: 960px) { .workspace-grid { grid-template-columns: minmax(0, 1fr); } }
</style>
