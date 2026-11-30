<template>
  <div>
    <page-header />
    <div class="table-search-wrapper">
      <a-card :bordered="false">
        <a-form layout="inline" @finish="load">
          <a-form-item label="状态">
            <a-select v-model:value="search.status" :options="statusOptions" placeholder="全部" allow-clear style="width: 120px" />
          </a-form-item>
          <a-form-item label="关键字">
            <a-input v-model:value="search.keyword" placeholder="单号或来源" allow-clear />
          </a-form-item>
          <a-form-item>
            <a-button type="primary" html-type="submit" :loading="loading">查询</a-button>
          </a-form-item>
        </a-form>
      </a-card>
    </div>

    <div class="table-wrapper">
      <a-card title="期初库存单" :bordered="false">
        <template #extra>
          <a-button v-if="canManage" type="primary" @click="openForm()">登记期初库存</a-button>
        </template>
        <a-alert class="intro" type="info" show-icon
          message="从旧账切换时，按仓库登记切换日的现有库存。同一仓库的同一商品只能结转一次。" />
        <a-empty v-if="!loading && !rows.length" description="还没有期初库存单" />
        <RecordTable v-else :row-key="row => row.id" :columns="columns" :data-source="rows" :loading="loading"
          :pagination="{ pageSize: 20, showSizeChanger: false }" title-field="no" :scroll="{ x: 800 }">
          <template #bodyCell="{ column, record }">
            <template v-if="column.dataIndex === 'no'"><a @click="openDetail(record.id)">{{ record.no }}</a></template>
            <template v-else-if="column.dataIndex === 'status'">
              <a-tag :color="STATUS_COLORS[record.status]">{{ record.status_label }}</a-tag>
            </template>
            <template v-else-if="column.dataIndex === 'created_at'">{{ formatTime(record.created_at) }}</template>
          </template>
        </RecordTable>
      </a-card>
    </div>

    <a-drawer v-model:open="detailOpen" :title="detail ? `期初库存单 ${detail.no}` : '期初库存单'" width="min(760px, 100vw)"
      @close="closeDetail">
      <a-spin :spinning="detailLoading">
        <template v-if="detail">
          <a-descriptions :column="{ xs: 1, sm: 2 }" size="small" bordered>
            <a-descriptions-item label="状态">
              <a-tag :color="STATUS_COLORS[detail.status]">{{ detail.status_label }}</a-tag>
            </a-descriptions-item>
            <a-descriptions-item label="仓库">{{ detail.warehouse_name }}</a-descriptions-item>
            <a-descriptions-item label="切换日">{{ detail.cutover_date }}</a-descriptions-item>
            <a-descriptions-item label="来源">{{ detail.source }}</a-descriptions-item>
            <a-descriptions-item label="经办人">{{ detail.creator }} · {{ formatTime(detail.created_at) }}</a-descriptions-item>
            <a-descriptions-item label="确认">
              {{ detail.confirmed_by ? `${detail.confirmed_by} · ${formatTime(detail.confirmed_at)}` : '—' }}
            </a-descriptions-item>
            <a-descriptions-item v-if="detail.description" label="备注" :span="2">{{ detail.description }}</a-descriptions-item>
          </a-descriptions>
          <a-table class="lines" :columns="lineColumns" :data-source="detail.lines" :pagination="false" row-key="id" size="small" />
        </template>
      </a-spin>
      <template #footer>
        <div v-if="detail && detail.status === 'draft'" class="actions">
          <a-popconfirm v-if="canManage" title="删除这张草稿？" ok-text="删除" cancel-text="取消" @confirm="remove">
            <a-button danger>删除</a-button>
          </a-popconfirm>
          <a-button v-if="canManage" @click="openForm(detail)">修改</a-button>
          <a-popconfirm v-if="canConfirm" title="确认后按切换日计入库存，不能修改。继续？" ok-text="确认" cancel-text="取消"
            @confirm="confirm">
            <a-button type="primary" :loading="acting">确认入账</a-button>
          </a-popconfirm>
        </div>
        <router-link v-else-if="detail" :to="{ path: '/inventory/ledger', query: { source_no: detail.no } }">查看库存流水</router-link>
      </template>
    </a-drawer>

    <a-drawer v-model:open="formOpen" :title="editingId ? '修改期初库存单' : '登记期初库存'" width="min(860px, 100vw)"
      :mask-closable="false">
      <a-form layout="vertical">
        <div class="form-grid">
          <a-form-item label="仓库" required>
            <a-select v-model:value="form.warehouse_id" :options="warehouseOptions" placeholder="选择仓库" />
          </a-form-item>
          <a-form-item label="切换日" required>
            <a-input v-model:value="form.cutover_date" type="date" />
          </a-form-item>
        </div>
        <a-form-item label="来源说明" required extra="例如：旧账 11 月 30 日盘点表">
          <a-input v-model:value="form.source" :maxlength="200" />
        </a-form-item>
        <a-form-item label="商品与数量" required>
          <LinesEditor :lines="form.lines" :goods="goodsForForm" />
        </a-form-item>
        <a-form-item label="备注">
          <a-textarea v-model:value="form.description" :rows="2" :maxlength="1000" />
        </a-form-item>
      </a-form>
      <template #footer>
        <div class="actions">
          <a-button @click="formOpen = false">取消</a-button>
          <a-button type="primary" :loading="saving" @click="save">保存草稿</a-button>
        </div>
      </template>
    </a-drawer>
  </div>
</template>

<script setup>
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { message } from 'ant-design-vue'
import PageHeader from '@/components/PageHeader.vue'
import RecordTable from '@/components/RecordTable.vue'
import { hasPermission } from '@/auth/permissions'
import { getOptions } from '@/modules/basedata/api'
import LinesEditor from '@/modules/common/LinesEditor.vue'
import { isQuantity } from '@/modules/common/decimal'
import { blankLine, editableLines, linesPayload } from '@/modules/common/lines'
import { STATUS_COLORS, STATUS_OPTIONS, formatTime, today } from '@/modules/common/status'
import { confirmOpening, createOpening, deleteOpening, getOpening, listOpenings, updateOpening } from '../api'

const route = useRoute()
const router = useRouter()
const canManage = computed(() => hasPermission('inventory:opening:manage'))
const canConfirm = computed(() => hasPermission('inventory:opening:confirm'))
const statusOptions = STATUS_OPTIONS.filter(item => item.value !== 'reversed')

const search = reactive({ status: undefined, keyword: '' })
const rows = ref([])
const loading = ref(false)
const options = ref({ goods: [], warehouses: [] })
const warehouseOptions = computed(() => options.value.warehouses.map(item => ({ value: item.id, label: item.name })))

const columns = [
  { title: '单号', dataIndex: 'no', width: 170 },
  { title: '仓库', dataIndex: 'warehouse_name', width: 120 },
  { title: '切换日', dataIndex: 'cutover_date', width: 110 },
  { title: '来源', dataIndex: 'source' },
  { title: '状态', dataIndex: 'status', width: 90 },
  { title: '经办人', dataIndex: 'creator', width: 100 },
  { title: '创建时间', dataIndex: 'created_at', width: 150 },
]
const lineColumns = [
  { title: '#', dataIndex: 'line_no', width: 40 },
  { title: '商品', dataIndex: 'goods_name' },
  { title: '规格', dataIndex: 'goods_spec' },
  { title: '数量', dataIndex: 'quantity', align: 'right', width: 120 },
  { title: '单位', dataIndex: 'unit_name', width: 70 },
]

async function load() {
  loading.value = true
  try {
    rows.value = (await listOpenings({ status: search.status, keyword: search.keyword || undefined })).data.data
  } catch {
    // 拦截器已提示错误
  } finally {
    loading.value = false
  }
}

// ---- 详情
const detailOpen = ref(false)
const detailLoading = ref(false)
const detail = ref(null)
const acting = ref(false)

async function openDetail(id) {
  detailOpen.value = true
  detailLoading.value = true
  if (String(route.query.id) !== String(id)) router.replace({ query: { ...route.query, id } })
  try {
    detail.value = (await getOpening(id)).data.data
  } catch {
    detailOpen.value = false
  } finally {
    detailLoading.value = false
  }
}

function closeDetail() {
  const { id, ...rest } = route.query
  if (id) router.replace({ query: rest })
}

async function confirm() {
  acting.value = true
  try {
    const { data } = await confirmOpening(detail.value.id)
    detail.value = data.data
    message.success(data.message)
    load()
  } catch {
    // 拦截器已提示错误
  } finally {
    acting.value = false
  }
}

async function remove() {
  try {
    const { data } = await deleteOpening(detail.value.id)
    message.success(data.message)
    detailOpen.value = false
    closeDetail()
    load()
  } catch {
    // 拦截器已提示错误
  }
}

// ---- 表单
const formOpen = ref(false)
const saving = ref(false)
const editingId = ref(null)
const form = reactive({ warehouse_id: undefined, cutover_date: today(), source: '', description: '', lines: [] })
const editingGoods = ref([])
const goodsForForm = computed(() => {
  const known = new Set(options.value.goods.map(item => item.id))
  return [...options.value.goods, ...editingGoods.value.filter(item => !known.has(item.id))]
})

function openForm(record = null) {
  editingId.value = record?.id || null
  Object.assign(form, {
    warehouse_id: record?.warehouse_id, cutover_date: record?.cutover_date || today(),
    source: record?.source || '', description: record?.description || '',
    lines: record ? editableLines(record.lines) : [blankLine()],
  })
  editingGoods.value = (record?.lines || []).map(line => ({
    id: line.goods_id, code: line.goods_code, name: `${line.goods_name}（已停用）`, spec: line.goods_spec, unit_name: line.unit_name,
  }))
  formOpen.value = true
}

async function save() {
  if (!form.warehouse_id) return message.warning('请选择仓库')
  if (!form.cutover_date) return message.warning('请填写切换日')
  if (!form.source.trim()) return message.warning('请填写来源说明')
  const { error, lines } = linesPayload(form.lines, false, isQuantity)
  if (error) return message.warning(error)
  saving.value = true
  try {
    const body = { warehouse_id: form.warehouse_id, cutover_date: form.cutover_date, source: form.source,
      description: form.description || null, lines }
    const { data } = editingId.value ? await updateOpening(editingId.value, body) : await createOpening(body)
    message.success(data.message)
    formOpen.value = false
    load()
    openDetail(data.data.id)
  } catch {
    // 拦截器已提示错误
  } finally {
    saving.value = false
  }
}

watch(() => route.query.id, id => { if (id && (!detailOpen.value || String(detail.value?.id) !== String(id))) openDetail(id) })

onMounted(async () => {
  load()
  if (route.query.id) openDetail(route.query.id)
  try {
    options.value = (await getOptions()).data.data
  } catch {
    // 拦截器已提示错误
  }
})
</script>

<style scoped>
.intro { margin-bottom: 16px; }
.lines { margin-top: 16px; }
.actions { display: flex; justify-content: flex-end; gap: 8px; }
.form-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: 0 16px; }
</style>
