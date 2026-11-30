<template>
  <div>
    <page-header />
    <div class="table-search-wrapper">
      <a-card :bordered="false">
        <a-form layout="inline" @finish="load">
          <a-form-item label="仓库">
            <a-select v-model:value="search.warehouse_id" :options="warehouseOptions" placeholder="全部仓库"
              allow-clear style="width: 180px" />
          </a-form-item>
          <a-form-item label="商品">
            <a-input v-model:value="search.keyword" placeholder="编号、名称或规格" allow-clear />
          </a-form-item>
          <a-form-item>
            <a-checkbox v-model:checked="search.include_zero">显示零库存</a-checkbox>
          </a-form-item>
          <a-form-item>
            <a-button type="primary" html-type="submit" :loading="loading">查询</a-button>
          </a-form-item>
        </a-form>
      </a-card>
    </div>
    <div class="table-wrapper">
      <a-card title="分仓结存" :bordered="false">
        <template #extra><span class="hint">按商品基础单位记数，不同单位不合计</span></template>
        <a-empty v-if="!loading && !rows.length" description="暂无库存。仓管确认采购收货或期初库存后，这里会显示结存。" />
        <RecordTable v-else :row-key="row => `${row.warehouse_id}-${row.goods_id}`" :columns="columns"
          :data-source="rows" :loading="loading" :pagination="{ pageSize: 50, showSizeChanger: false }"
          title-field="goods_name" :scroll="{ x: 760 }">
          <template #bodyCell="{ column, record }">
            <template v-if="column.dataIndex === 'quantity'">
              <span class="number">{{ record.quantity }}</span> {{ record.unit_name }}
            </template>
            <template v-else-if="column.dataIndex === 'updated_at'">{{ formatTime(record.updated_at) }}</template>
            <template v-else-if="column.dataIndex === 'operation'">
              <router-link :to="{ path: '/inventory/ledger', query: { goods_id: record.goods_id, warehouse_id: record.warehouse_id } }">
                查看流水
              </router-link>
            </template>
          </template>
        </RecordTable>
      </a-card>
    </div>
  </div>
</template>

<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import PageHeader from '@/components/PageHeader.vue'
import RecordTable from '@/components/RecordTable.vue'
import { hasPermission } from '@/auth/permissions'
import { getOptions } from '@/modules/basedata/api'
import { formatTime } from '@/modules/common/status'
import { getBalances } from '../api'

const search = reactive({ warehouse_id: undefined, keyword: '', include_zero: false })
const rows = ref([])
const loading = ref(false)
const warehouses = ref([])
const warehouseOptions = computed(() => warehouses.value.map(item => ({ value: item.id, label: item.name })))
const columns = computed(() => [
  { title: '仓库', dataIndex: 'warehouse_name', width: 140 },
  { title: '商品编号', dataIndex: 'goods_code', width: 120 },
  { title: '商品', dataIndex: 'goods_name' },
  { title: '规格', dataIndex: 'goods_spec' },
  { title: '结存', dataIndex: 'quantity', width: 150, align: 'right' },
  { title: '最近变动', dataIndex: 'updated_at', width: 150 },
  ...(hasPermission('inventory:ledger:query') ? [{ title: '操作', dataIndex: 'operation', width: 100 }] : []),
])

async function load() {
  loading.value = true
  try {
    const { data } = await getBalances({ ...search, warehouse_id: search.warehouse_id || undefined })
    rows.value = data.data
  } catch {
    // 拦截器已提示错误
  } finally {
    loading.value = false
  }
}

onMounted(async () => {
  load()
  try {
    warehouses.value = (await getOptions()).data.data.warehouses
  } catch {
    // 拦截器已提示错误
  }
})
</script>

<style scoped>
.hint { color: #8a97a5; font-size: 13px; }
.number { font-variant-numeric: tabular-nums; font-weight: 600; }
</style>
