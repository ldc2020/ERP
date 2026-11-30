<template>
  <div>
    <page-header />
    <div class="table-search-wrapper">
      <a-card :bordered="false">
        <a-form layout="inline" @finish="search(1)">
          <a-form-item label="仓库">
            <a-select v-model:value="filters.warehouse_id" :options="warehouseOptions" placeholder="全部仓库"
              allow-clear style="width: 160px" />
          </a-form-item>
          <a-form-item label="商品">
            <a-select v-model:value="filters.goods_id" :options="goodsOptions" placeholder="全部商品" allow-clear
              show-search option-filter-prop="label" style="width: 220px" />
          </a-form-item>
          <a-form-item label="单号">
            <a-input v-model:value="filters.source_no" placeholder="来源单号" allow-clear />
          </a-form-item>
          <a-form-item>
            <a-button type="primary" html-type="submit" :loading="loading">查询</a-button>
          </a-form-item>
        </a-form>
      </a-card>
    </div>
    <div class="table-wrapper">
      <a-card title="库存流水" :bordered="false">
        <a-empty v-if="!loading && !rows.length" description="暂无流水。单据确认后，每个商品行都会在这里留下一条记录。" />
        <RecordTable v-else :row-key="row => row.id" :columns="columns" :data-source="rows" :loading="loading"
          :pagination="pagination" title-field="goods_name" :scroll="{ x: 900 }" @change="changePage">
          <template #bodyCell="{ column, record }">
            <template v-if="column.dataIndex === 'created_at'">{{ formatTime(record.created_at) }}</template>
            <template v-else-if="column.dataIndex === 'quantity'">
              <span :class="['number', record.quantity.startsWith('-') ? 'out' : 'in']">
                {{ record.quantity.startsWith('-') ? record.quantity : `+${record.quantity}` }}
              </span> {{ record.unit_name }}
            </template>
            <template v-else-if="column.dataIndex === 'balance_after'">
              <span class="number">{{ record.balance_after }}</span>
            </template>
            <template v-else-if="column.dataIndex === 'source_no'">
              {{ record.source_label }}
              <router-link v-if="sourceLink(record)" :to="sourceLink(record)">{{ record.source_no }}</router-link>
              <span v-else>{{ record.source_no }}</span>
            </template>
          </template>
        </RecordTable>
      </a-card>
    </div>
  </div>
</template>

<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import { useRoute } from 'vue-router'
import PageHeader from '@/components/PageHeader.vue'
import RecordTable from '@/components/RecordTable.vue'
import { getOptions } from '@/modules/basedata/api'
import { formatTime, sourceLink } from '@/modules/common/status'
import { getLedger } from '../api'

const route = useRoute()
const toId = value => (value ? Number(value) : undefined)
const filters = reactive({
  warehouse_id: toId(route.query.warehouse_id),
  goods_id: toId(route.query.goods_id),
  source_no: route.query.source_no || '',
})
const rows = ref([])
const loading = ref(false)
const options = ref({ goods: [], warehouses: [] })
const pagination = reactive({ current: 1, pageSize: 20, total: 0, showSizeChanger: false })
const warehouseOptions = computed(() => options.value.warehouses.map(item => ({ value: item.id, label: item.name })))
const goodsOptions = computed(() => options.value.goods.map(item => ({
  value: item.id, label: [item.code, item.name, item.spec].filter(Boolean).join(' · '),
})))
const columns = [
  { title: '时间', dataIndex: 'created_at', width: 150 },
  { title: '仓库', dataIndex: 'warehouse_name', width: 120 },
  { title: '商品', dataIndex: 'goods_name' },
  { title: '变动', dataIndex: 'quantity', width: 140, align: 'right' },
  { title: '变动后结存', dataIndex: 'balance_after', width: 120, align: 'right' },
  { title: '来源', dataIndex: 'source_no', width: 220 },
  { title: '经办人', dataIndex: 'operator', width: 100 },
]

async function search(page = pagination.current) {
  loading.value = true
  pagination.current = page
  try {
    const { data } = await getLedger({
      warehouse_id: filters.warehouse_id || undefined,
      goods_id: filters.goods_id || undefined,
      source_no: filters.source_no || undefined,
      page, page_size: pagination.pageSize,
    })
    rows.value = data.data.items
    pagination.total = data.data.total
  } catch {
    // 拦截器已提示错误
  } finally {
    loading.value = false
  }
}

function changePage(next) {
  search(next.current)
}

onMounted(async () => {
  search(1)
  try {
    options.value = (await getOptions()).data.data
  } catch {
    // 拦截器已提示错误
  }
})
</script>

<style scoped>
.number { font-variant-numeric: tabular-nums; font-weight: 600; }
.in { color: #1a7f37; }
.out { color: #cf222e; }
</style>
