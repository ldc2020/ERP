<template>
  <div>
    <page-header />
    <div class="table-search-wrapper">
      <a-card :bordered="false">
        <a-form layout="inline" @finish="search(1)">
          <a-form-item label="状态">
            <a-select v-model:value="filters.status" :options="STATUS_OPTIONS" placeholder="全部" allow-clear style="width: 120px" />
          </a-form-item>
          <a-form-item label="关键字">
            <a-input v-model:value="filters.keyword" placeholder="单号或供应商" allow-clear />
          </a-form-item>
          <a-form-item v-if="canCreate">
            <a-checkbox v-model:checked="filters.mine">只看我录入的</a-checkbox>
          </a-form-item>
          <a-form-item>
            <a-button type="primary" html-type="submit" :loading="loading">查询</a-button>
          </a-form-item>
        </a-form>
      </a-card>
    </div>

    <div class="table-wrapper">
      <a-card title="采购收货单" :bordered="false">
        <template #extra>
          <a-button v-if="canCreate" type="primary" @click="openForm()">录入收货单</a-button>
        </template>
        <a-empty v-if="!loading && !rows.length" :description="emptyText">
          <a-button v-if="canCreate" type="primary" @click="openForm()">录入收货单</a-button>
        </a-empty>
        <RecordTable v-else :row-key="row => row.id" :columns="columns" :data-source="rows" :loading="loading"
          :pagination="pagination" title-field="no" :scroll="{ x: 900 }" @change="next => search(next.current)">
          <template #bodyCell="{ column, record }">
            <template v-if="column.dataIndex === 'no'"><a @click="openDetail(record.id)">{{ record.no }}</a></template>
            <template v-else-if="column.dataIndex === 'status'">
              <a-tag :color="STATUS_COLORS[record.status]">{{ record.status_label }}</a-tag>
            </template>
            <template v-else-if="column.dataIndex === 'total_amount'">
              <span class="number">{{ record.total_amount ?? '未定价' }}</span>
            </template>
          </template>
        </RecordTable>
      </a-card>
    </div>

    <a-drawer v-model:open="detailOpen" :title="detail ? `采购收货单 ${detail.no}` : '采购收货单'" width="min(820px, 100vw)"
      @close="closeDetail">
      <a-spin :spinning="detailLoading">
        <template v-if="detail">
          <a-alert v-if="detail.status === 'reversed'" type="warning" show-icon class="notice"
            :message="`已于 ${formatTime(detail.reversed_at)} 由 ${detail.reversed_by} 冲销：${detail.reversal_reason}`" />
          <a-descriptions :column="{ xs: 1, sm: 2 }" size="small" bordered>
            <a-descriptions-item label="状态">
              <a-tag :color="STATUS_COLORS[detail.status]">{{ detail.status_label }}</a-tag>
            </a-descriptions-item>
            <a-descriptions-item label="收货日期">{{ detail.business_date }}</a-descriptions-item>
            <a-descriptions-item label="供应商">{{ detail.partner_name }}</a-descriptions-item>
            <a-descriptions-item label="仓库">{{ detail.warehouse_name }}</a-descriptions-item>
            <a-descriptions-item label="录入">{{ detail.creator }} · {{ formatTime(detail.created_at) }}</a-descriptions-item>
            <a-descriptions-item label="确认">
              {{ detail.confirmed_by ? `${detail.confirmed_by} · ${formatTime(detail.confirmed_at)}` : '—' }}
            </a-descriptions-item>
            <a-descriptions-item v-if="detail.show_price" label="合计金额">
              <strong class="number">{{ detail.total_amount ?? '未定价' }}</strong>
            </a-descriptions-item>
            <a-descriptions-item v-if="detail.description" label="备注" :span="2">{{ detail.description }}</a-descriptions-item>
            <a-descriptions-item v-if="source" label="原始照片" :span="2">
              <a-button size="small" @click="photosOpen = true"><PictureOutlined /> 查看智能进货 {{ source.no }} 的 {{ source.images.length }} 张照片</a-button>
            </a-descriptions-item>
          </a-descriptions>
          <a-table class="lines" :columns="detailLineColumns" :data-source="detail.lines" :pagination="false"
            row-key="id" size="small" :scroll="{ x: 560 }">
            <template #bodyCell="{ column, record }">
              <template v-if="column.dataIndex === 'quantity'">{{ record.quantity }} {{ record.unit_name }}</template>
              <template v-else-if="column.dataIndex === 'unit_price'">
                <span v-if="record.unit_price === null && detail.status === 'draft'" class="missing">未定价（确认前必填）</span>
                <template v-else>{{ record.unit_price ?? '未定价' }}</template>
              </template>
              <template v-else-if="column.dataIndex === 'amount'">{{ record.amount ?? '—' }}</template>
            </template>
          </a-table>
        </template>
      </a-spin>
      <template #footer>
        <div v-if="detail" class="actions">
          <router-link v-if="detail.status !== 'draft'" class="ledger-link"
            :to="{ path: '/inventory/ledger', query: { source_no: detail.no } }">查看库存流水</router-link>
          <a-popconfirm v-if="detail.can_edit" title="删除这张草稿？" ok-text="删除" cancel-text="取消" @confirm="remove">
            <a-button danger>删除</a-button>
          </a-popconfirm>
          <a-button v-if="detail.can_edit" @click="openForm(detail)">修改</a-button>
          <a-popconfirm v-if="detail.can_confirm" title="请先核对实物数量。确认后计入库存，单据不能再修改。" ok-text="确认收货"
            cancel-text="取消" @confirm="confirm">
            <a-button type="primary" :loading="acting">确认收货</a-button>
          </a-popconfirm>
          <a-button v-if="detail.can_reverse" danger @click="reverseOpen = true">冲销</a-button>
        </div>
      </template>
    </a-drawer>

    <a-modal v-model:open="photosOpen" :title="`原始照片 · ${source?.no || ''}`" :footer="null" width="min(760px, 100vw)">
      <PhotoViewer v-if="source && photosOpen" :job-id="source.job_id" :images="source.images.map((id, index) => ({ id, page_no: index + 1 }))" />
    </a-modal>

    <a-modal v-model:open="reverseOpen" title="冲销收货单" ok-text="冲销" cancel-text="取消" :confirm-loading="acting"
      :ok-button-props="{ danger: true, disabled: !reverseReason.trim() }" @ok="reverse">
      <p>冲销后从库存中扣回这张单据的全部数量，原单保留并标记为已冲销。库存已被用掉时无法冲销。</p>
      <a-form layout="vertical">
        <a-form-item label="冲销原因" required>
          <a-input v-model:value="reverseReason" :maxlength="200" placeholder="例如：供应商送错规格" />
        </a-form-item>
      </a-form>
    </a-modal>

    <a-drawer v-model:open="formOpen" :title="editingId ? '修改采购收货单' : '录入采购收货单'" width="min(980px, 100vw)"
      :mask-closable="false">
      <a-form layout="vertical">
        <div class="form-grid">
          <a-form-item label="供应商" required :validate-status="missing(form.partner_id)" :help="missing(form.partner_id) && '请选择供应商'">
            <a-select v-model:value="form.partner_id" :options="supplierOptions" placeholder="选择供应商" show-search
              option-filter-prop="label" />
          </a-form-item>
          <a-form-item label="收货仓库" required :validate-status="missing(form.warehouse_id)" :help="missing(form.warehouse_id) && '请选择仓库'">
            <a-select v-model:value="form.warehouse_id" :options="warehouseOptions" placeholder="选择仓库" />
          </a-form-item>
          <a-form-item label="收货日期" required :validate-status="missing(form.business_date)" :help="missing(form.business_date) && '请填写收货日期'">
            <a-input v-model:value="form.business_date" type="date" />
          </a-form-item>
        </div>
        <a-form-item label="商品明细" required
          :extra="showPrice ? '确认收货前每一行都需要填写单价' : '你没有价格权限，单价由有权限的同事补全'">
          <LinesEditor :lines="form.lines" :goods="goodsForForm" :with-price="showPrice" :highlight="highlight"
            :price-required="showPrice && highlight" />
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
import { PictureOutlined } from '@ant-design/icons-vue'
import { intakeApi } from '@/modules/intake/api.js'
import PhotoViewer from '@/modules/intake/components/PhotoViewer.vue'
import {
  confirmReceipt, createReceipt, deleteReceipt, getReceipt, listReceipts, reverseReceipt, updateReceipt,
} from '../api'

const route = useRoute()
const router = useRouter()
const canCreate = computed(() => hasPermission('purchase:receipt:create'))
const showPrice = computed(() => hasPermission('purchase:receipt:price'))

const filters = reactive({ status: route.query.status || undefined, keyword: '', mine: false })
const rows = ref([])
const loading = ref(false)
const pagination = reactive({ current: 1, pageSize: 20, total: 0, showSizeChanger: false })
const options = ref({ goods: [], warehouses: [], suppliers: [] })
const supplierOptions = computed(() => options.value.suppliers.map(item => ({ value: item.id, label: `${item.code} · ${item.name}` })))
const warehouseOptions = computed(() => options.value.warehouses.map(item => ({ value: item.id, label: item.name })))
const emptyText = computed(() => (filters.status || filters.keyword || filters.mine) ? '没有符合条件的收货单' : '还没有采购收货单')

const columns = computed(() => [
  { title: '单号', dataIndex: 'no', width: 170 },
  { title: '收货日期', dataIndex: 'business_date', width: 110 },
  { title: '供应商', dataIndex: 'partner_name' },
  { title: '仓库', dataIndex: 'warehouse_name', width: 120 },
  { title: '行数', dataIndex: 'line_count', width: 70, align: 'right' },
  ...(showPrice.value ? [{ title: '金额', dataIndex: 'total_amount', width: 120, align: 'right' }] : []),
  { title: '状态', dataIndex: 'status', width: 90 },
  { title: '录入人', dataIndex: 'creator', width: 100 },
])
const detailLineColumns = computed(() => [
  { title: '#', dataIndex: 'line_no', width: 40 },
  { title: '商品', dataIndex: 'goods_name' },
  { title: '规格', dataIndex: 'goods_spec' },
  { title: '数量', dataIndex: 'quantity', align: 'right', width: 130 },
  ...(detail.value?.show_price ? [
    { title: '单价', dataIndex: 'unit_price', align: 'right', width: 110 },
    { title: '金额', dataIndex: 'amount', align: 'right', width: 110 },
  ] : []),
])

async function search(page = pagination.current) {
  loading.value = true
  pagination.current = page
  try {
    const { data } = await listReceipts({
      status: filters.status, keyword: filters.keyword || undefined, mine: filters.mine || undefined,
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

// ---- 详情与操作
const detailOpen = ref(false)
const detailLoading = ref(false)
const detail = ref(null)
const acting = ref(false)
const reverseOpen = ref(false)
const reverseReason = ref('')

// 由智能进货生成的收货单可以对照原始照片；没有启用智能进货的实例接口不存在，静默忽略
const source = ref(null)
const photosOpen = ref(false)
async function loadSource(id) {
  source.value = null
  try {
    const result = await intakeApi.receiptSource(id)
    if (result && String(detail.value?.id) === String(id)) source.value = result
  } catch {
    // 未启用智能进货
  }
}

async function openDetail(id) {
  detailOpen.value = true
  detailLoading.value = true
  if (String(route.query.id) !== String(id)) router.replace({ query: { ...route.query, id } })
  try {
    detail.value = (await getReceipt(id)).data.data
    loadSource(id)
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

async function act(request) {
  acting.value = true
  try {
    const { data } = await request()
    detail.value = data.data
    message.success(data.message)
    search()
    return true
  } catch {
    return false
  } finally {
    acting.value = false
  }
}

const confirm = () => act(() => confirmReceipt(detail.value.id))

async function reverse() {
  if (await act(() => reverseReceipt(detail.value.id, reverseReason.value.trim()))) {
    reverseOpen.value = false
    reverseReason.value = ''
  }
}

async function remove() {
  try {
    const { data } = await deleteReceipt(detail.value.id)
    message.success(data.message)
    detailOpen.value = false
    closeDetail()
    search()
  } catch {
    // 拦截器已提示错误
  }
}

// ---- 录入与修改
const formOpen = ref(false)
const saving = ref(false)
const editingId = ref(null)
const editingGoods = ref([])
const form = reactive({ partner_id: undefined, warehouse_id: undefined, business_date: today(), description: '', lines: [] })
// 修改已有草稿时立即标出缺失的必填项；新录入在第一次点保存后再标红
const highlight = ref(false)
const missing = value => (highlight.value && !value ? 'error' : '')
const goodsForForm = computed(() => {
  const known = new Set(options.value.goods.map(item => item.id))
  return [...options.value.goods, ...editingGoods.value.filter(item => !known.has(item.id))]
})

function openForm(record = null) {
  editingId.value = record?.id || null
  Object.assign(form, {
    partner_id: record?.partner_id, warehouse_id: record?.warehouse_id,
    business_date: record?.business_date || today(), description: record?.description || '',
    lines: record ? editableLines(record.lines) : [blankLine()],
  })
  editingGoods.value = (record?.lines || []).map(line => ({
    id: line.goods_id, code: line.goods_code, name: `${line.goods_name}（已停用）`, spec: line.goods_spec, unit_name: line.unit_name,
  }))
  highlight.value = Boolean(record)
  formOpen.value = true
}

async function save() {
  highlight.value = true
  if (!form.partner_id) return message.warning('请选择供应商')
  if (!form.warehouse_id) return message.warning('请选择收货仓库')
  if (!form.business_date) return message.warning('请填写收货日期')
  const { error, lines } = linesPayload(form.lines, showPrice.value, isQuantity)
  if (error) return message.warning(error)
  saving.value = true
  try {
    const body = {
      partner_id: form.partner_id, warehouse_id: form.warehouse_id, business_date: form.business_date,
      description: form.description || null, lines,
    }
    const { data } = editingId.value ? await updateReceipt(editingId.value, body) : await createReceipt(body)
    message.success(data.message)
    formOpen.value = false
    search(editingId.value ? pagination.current : 1)
    openDetail(data.data.id)
  } catch {
    // 拦截器已提示错误
  } finally {
    saving.value = false
  }
}

watch(() => route.query.id, id => { if (id && (!detailOpen.value || String(detail.value?.id) !== String(id))) openDetail(id) })

onMounted(async () => {
  search(1)
  if (route.query.id) openDetail(route.query.id)
  try {
    options.value = (await getOptions()).data.data
  } catch {
    // 拦截器已提示错误
  }
})
</script>

<style scoped>
.notice { margin-bottom: 12px; }
.lines { margin-top: 16px; }
.actions { display: flex; justify-content: flex-end; align-items: center; gap: 8px; flex-wrap: wrap; }
.ledger-link { margin-right: auto; }
.number { font-variant-numeric: tabular-nums; }
.missing { color: #d92d20; }
.form-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: 0 16px; }
</style>
