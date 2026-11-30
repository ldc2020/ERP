<template>
  <div class="review">
    <div class="review-head">
      <a-button type="link" class="back" @click="emit('back')"><LeftOutlined /> 识别记录</a-button>
      <h2 v-if="job">{{ job.no }} <a-tag :color="STATUS_COLORS[job.status]">{{ job.status_label }}</a-tag></h2>
      <span v-if="job?.model" class="meta">{{ job.model }} · {{ (job.latency_ms / 1000).toFixed(1) }} 秒</span>
    </div>

    <a-spin :spinning="!job">
      <template v-if="job">
        <!-- 识别中 / 失败 / 已生成 -->
        <a-result v-if="job.status === 'recognizing'" title="正在识别单据" sub-title="通常需要 10–60 秒，可以先离开，稍后在识别记录里继续核对。">
          <template #icon><LoadingOutlined class="spinning" /></template>
        </a-result>
        <a-result v-else-if="job.status === 'failed'" status="warning" title="识别失败" :sub-title="job.error">
          <template #extra>
            <a-button type="primary" :loading="busy === 'retry'" @click="retry">重新识别</a-button>
            <a-button @click="cancel">取消这条记录</a-button>
          </template>
        </a-result>
        <a-result v-else-if="job.status === 'done'" status="success" :title="`已生成收货单 ${job.receipt?.no || ''}`"
          :sub-title="created.length ? `同时新建：${created.join('、')}` : '可以在采购收货中继续修改或确认入库。'">
          <template #extra>
            <a-button type="primary" @click="openReceipt">查看收货单</a-button>
            <a-button @click="emit('back')">返回识别记录</a-button>
          </template>
        </a-result>
        <a-result v-else-if="job.status === 'cancelled'" title="这条记录已取消" />

        <!-- 核对 -->
        <div v-else-if="draft" class="review-body">
          <aside class="review-photos">
            <PhotoViewer :job-id="job.id" :images="job.images" />
          </aside>

          <section class="review-form">
            <a-alert v-for="warning in draft.warnings" :key="warning" type="warning" show-icon class="block" :message="warning" />

            <a-card size="small" title="单据信息" class="block">
              <a-form layout="vertical" class="grid">
                <a-form-item label="供应商" required class="span-2" :validate-status="status('partner', draft.partner.level)"
                  :help="message('partner') || draft.partner.hint">
                  <a-radio-group v-model:value="draft.partner.mode" button-style="solid" size="small" class="mode">
                    <a-radio-button value="existing">选择已有</a-radio-button>
                    <a-radio-button value="new" :disabled="!job.can_create_master">新建供应商</a-radio-button>
                  </a-radio-group>
                  <a-select v-if="draft.partner.mode !== 'new'" v-model:value="draft.partner.id" show-search
                    option-filter-prop="label" placeholder="选择供应商" :options="partnerOptions" allow-clear
                    :status="issues.partner ? 'error' : ''" @change="draft.partner.mode = 'existing'" />
                  <span v-if="draft.partner.recognized" class="recognized">单据上：{{ draft.partner.recognized }}</span>
                  <a-checkbox v-if="selectedPartner && !selectedPartner.is_supplier" v-model:checked="draft.partner.make_supplier"
                    :disabled="!job.can_create_master">同时设为供应商</a-checkbox>
                </a-form-item>
                <template v-if="draft.partner.mode === 'new'">
                  <a-form-item label="供应商名称" required :validate-status="status('partner.new.name')" :help="message('partner.new.name')">
                    <a-input v-model:value="draft.partner.new.name" :maxlength="200" />
                  </a-form-item>
                  <a-form-item label="联系人"><a-input v-model:value="draft.partner.new.contact" :maxlength="50" /></a-form-item>
                  <a-form-item label="电话"><a-input v-model:value="draft.partner.new.phone" :maxlength="50" /></a-form-item>
                  <a-form-item label="地址"><a-input v-model:value="draft.partner.new.address" :maxlength="500" /></a-form-item>
                </template>
                <a-form-item label="收货仓库" required :validate-status="status('warehouse_id', draft.warehouse_level)"
                  :help="message('warehouse_id') || draft.warehouse_hint">
                  <a-select v-model:value="draft.warehouse_id" :options="warehouseOptions" placeholder="选择仓库" allow-clear
                    :status="issues.warehouse_id ? 'error' : ''" />
                </a-form-item>
                <a-form-item label="收货日期" required :validate-status="status('business_date', draft.date_level)"
                  :help="message('business_date') || (draft.date_level ? '单据日期没有识别清楚，请核对' : '')">
                  <a-input v-model:value="draft.business_date" type="date" />
                </a-form-item>
                <a-form-item label="备注" class="span-2">
                  <a-input v-model:value="draft.description" :maxlength="900" placeholder="例如供货单号" />
                </a-form-item>
              </a-form>
            </a-card>

            <a-card size="small" class="block" :title="`商品明细（${draft.lines.length} 行）`">
              <template #extra><a-button size="small" @click="addLine"><PlusOutlined /> 添加一行</a-button></template>
              <p v-if="issues.lines" class="error-text">{{ issues.lines }}</p>
              <div v-for="(line, index) in draft.lines" :key="line.key" class="line" :id="`line-${index}`">
                <div class="line-head">
                  <strong>第 {{ index + 1 }} 行</strong>
                  <span v-if="recognizedText(line)" class="recognized">单据上：{{ recognizedText(line) }}</span>
                  <a-button type="link" danger size="small" @click="draft.lines.splice(index, 1)">删除</a-button>
                </div>
                <a-form layout="vertical" class="grid">
                  <a-form-item label="商品" required class="span-2"
                    :validate-status="status(`lines[${index}].goods`, attention(line).goods && 'warn')"
                    :help="message(`lines[${index}].goods`)">
                    <a-radio-group v-model:value="line.goods.mode" button-style="solid" size="small" class="mode">
                      <a-radio-button value="existing">选择已有</a-radio-button>
                      <a-radio-button value="new" :disabled="!job.can_create_master">新建商品</a-radio-button>
                    </a-radio-group>
                    <a-select v-if="line.goods.mode !== 'new'" v-model:value="line.goods.id" show-search option-filter-prop="label"
                      placeholder="选择商品" :options="goodsOptions(line)" allow-clear
                      :status="issues[`lines[${index}].goods`] ? 'error' : attention(line).goods ? 'warning' : ''"
                      @change="line.goods.mode = 'existing'; line.unit_confirmed = false" />
                  </a-form-item>
                  <template v-if="line.goods.mode === 'new'">
                    <a-form-item label="商品名称" required :validate-status="status(`lines[${index}].goods.new.name`)"
                      :help="message(`lines[${index}].goods.new.name`)">
                      <a-input v-model:value="line.goods.new.name" :maxlength="100" />
                    </a-form-item>
                    <a-form-item label="规格"><a-input v-model:value="line.goods.new.spec" :maxlength="100" /></a-form-item>
                    <a-form-item label="计量单位" required :validate-status="status(`lines[${index}].goods.new.unit`)"
                      :help="message(`lines[${index}].goods.new.unit`) || (line.goods.new.unit_id ? '' : (line.goods.new.unit_name ? '将新建这个单位' : ''))">
                      <a-auto-complete :value="unitLabel(line)" :options="unitOptions" placeholder="选择或输入单位"
                        @change="value => setUnit(line, value)" />
                    </a-form-item>
                  </template>
                  <a-form-item :label="`数量${baseUnit(line) ? `（${baseUnit(line)}）` : ''}`" required
                    :validate-status="status(`lines[${index}].quantity`, attention(line).quantity && 'warn')"
                    :help="message(`lines[${index}].quantity`)">
                    <a-input v-model:value="line.quantity" inputmode="decimal" placeholder="数量" />
                  </a-form-item>
                  <a-form-item v-if="job.show_price" label="单价" :required="confirming"
                    :validate-status="status(`lines[${index}].unit_price`, attention(line).unit_price && 'warn')"
                    :help="message(`lines[${index}].unit_price`) || (attention(line).unit_price ? '单价没有识别清楚或金额对不上，请核对' : '')">
                    <a-input v-model:value="line.unit_price" inputmode="decimal" placeholder="单价">
                      <template #suffix><span class="amount">{{ lineAmount(line.quantity, line.unit_price) || '' }}</span></template>
                    </a-input>
                  </a-form-item>
                </a-form>
                <div v-if="issues[`lines[${index}].unit`]" class="unit-check">
                  <span class="error-text">{{ issues[`lines[${index}].unit`] }}</span>
                </div>
                <a-checkbox v-if="unitMismatch(line)" v-model:checked="line.unit_confirmed">
                  数量已按「{{ baseUnit(line) }}」填写
                </a-checkbox>
                <ul v-if="lineWarnings(line).length" class="warnings">
                  <li v-for="warning in lineWarnings(line)" :key="warning">{{ warning }}</li>
                </ul>
              </div>
              <div v-if="job.show_price" class="totals">
                合计 <strong>{{ total || '—' }}</strong>
                <span v-if="draft.recognized_total" class="recognized">单据合计 {{ draft.recognized_total }}</span>
              </div>
            </a-card>
          </section>

          <footer class="review-foot">
            <button v-if="issueList.length" type="button" class="issue-link" @click="jumpToFirstIssue">
              <ExclamationCircleFilled /> 还有 {{ issueList.length }} 项必填未填或需要处理
            </button>
            <span v-else class="ready"><CheckCircleFilled /> 必填项已齐全</span>
            <span class="saved">{{ saveState }}</span>
            <a-button :loading="busy === 'save'" @click="save(true)">保存</a-button>
            <a-button type="primary" :disabled="blocked(false)" :loading="busy === 'generate'" @click="generate(false)">生成收货单</a-button>
            <a-tooltip v-if="job.can_confirm" :title="job.show_price ? '跳过仓管确认，直接计入库存' : '没有价格权限，不能直接入库'">
              <a-button :disabled="blocked(true)" :loading="busy === 'confirm'" @click="generate(true)">生成并确认入库</a-button>
            </a-tooltip>
          </footer>
        </div>
      </template>
    </a-spin>
  </div>
</template>

<script setup>
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { Modal, message as toast } from 'ant-design-vue'
import { CheckCircleFilled, ExclamationCircleFilled, LeftOutlined, LoadingOutlined, PlusOutlined } from '@ant-design/icons-vue'
import { getOptions } from '@/modules/basedata/api'
import { lineAmount, sumAmounts } from '@/modules/common/decimal'
import PhotoViewer from './PhotoViewer.vue'
import { intakeApi } from '../api.js'
import { draftIssues, lineAttention, unitKey } from '../validation.js'

const STATUS_COLORS = { recognizing: 'processing', review: 'orange', done: 'green', failed: 'red', cancelled: 'default' }
const props = defineProps({ jobId: { type: Number, required: true } })
const emit = defineEmits(['back', 'changed'])
const router = useRouter()

const job = ref(null)
const draft = ref(null)
const options = ref({ goods: [], units: [], warehouses: [], suppliers: [], customers: [] })
const busy = ref('')
const created = ref([])
const confirming = ref(false)
const saveState = ref('')
let pollTimer
let saveTimer
let loadedDraft = ''

// ---------------------------------------------------------------- 资料与选项
const masters = computed(() => {
  const partners = new Map()
  for (const item of options.value.customers) partners.set(item.id, { ...item, is_supplier: false })
  for (const item of options.value.suppliers) partners.set(item.id, { ...item, is_supplier: true })
  return {
    partners,
    goods: new Map(options.value.goods.map(item => [item.id, item])),
    units: new Map(options.value.units.map(item => [item.id, item])),
    warehouses: new Map(options.value.warehouses.map(item => [item.id, item])),
  }
})
const partnerOptions = computed(() => [...masters.value.partners.values()].map(item => ({
  value: item.id, label: `${item.code} · ${item.name}${item.is_supplier ? '' : '（客户）'}`,
})))
const warehouseOptions = computed(() => options.value.warehouses.map(item => ({ value: item.id, label: item.name })))
const unitOptions = computed(() => options.value.units.map(item => ({ value: item.name })))
const selectedPartner = computed(() => draft.value?.partner.mode === 'existing' ? masters.value.partners.get(draft.value.partner.id) : null)

function goodsOptions(line) {
  const candidates = new Set(line.goods.candidates || [])
  return [...options.value.goods]
    .sort((a, b) => Number(candidates.has(b.id)) - Number(candidates.has(a.id)))
    .map(item => ({
      value: item.id,
      label: `${candidates.has(item.id) ? '★ ' : ''}${[item.code, item.name, item.spec].filter(Boolean).join(' · ')}（${item.unit_name}）`,
    }))
}

function baseUnit(line) {
  if (line.goods.mode === 'existing') return masters.value.goods.get(line.goods.id)?.unit_name || ''
  if (line.goods.mode === 'new') return masters.value.units.get(line.goods.new.unit_id)?.name || line.goods.new.unit_name || ''
  return ''
}
function unitMismatch(line) {
  return line.goods.mode === 'existing' && line.recognized_unit && baseUnit(line)
    && unitKey(baseUnit(line)) !== unitKey(line.recognized_unit)
}
function unitLabel(line) {
  return masters.value.units.get(line.goods.new.unit_id)?.name || line.goods.new.unit_name || ''
}
function setUnit(line, value) {
  const unit = options.value.units.find(item => item.name === value)
  line.goods.new.unit_id = unit?.id || null
  line.goods.new.unit_name = value
}
function recognizedText(line) {
  const r = line.goods.recognized || {}
  const parts = [r.name, r.spec].filter(Boolean).join(' · ')
  return parts ? `${parts}${r.unit ? `（${r.unit}）` : ''}` : ''
}
function lineWarnings(line) {
  return (line.warnings || []).filter(item => !item.includes('基础单位'))
}
const attention = line => lineAttention(line)

// ---------------------------------------------------------------- 标红与标黄
const issues = computed(() => draft.value ? draftIssues(draft.value, {
  confirm: confirming.value, showPrice: job.value.show_price, canCreateMaster: job.value.can_create_master, masters: masters.value,
}) : {})
const issueList = computed(() => Object.entries(issues.value))
const status = (path, level) => issues.value[path] ? 'error' : level ? 'warning' : ''
const message = path => issues.value[path] || ''
function blocked(confirm) {
  if (!draft.value || !job.value.can_create_receipt) return true
  const result = draftIssues(draft.value, {
    confirm, showPrice: job.value.show_price, canCreateMaster: job.value.can_create_master, masters: masters.value,
  })
  return Object.keys(result).length > 0
}
function jumpToFirstIssue() {
  const [path] = issueList.value[0] || []
  const match = /^lines\[(\d+)\]/.exec(path || '')
  const target = match ? document.getElementById(`line-${match[1]}`) : document.querySelector('.review-form .ant-form-item-has-error')
  target?.scrollIntoView({ behavior: 'smooth', block: 'center' })
}
const total = computed(() => draft.value ? sumAmounts(draft.value.lines.map(line => lineAmount(line.quantity, line.unit_price))) : '')

// ---------------------------------------------------------------- 加载、轮询、保存
function adopt(next) {
  job.value = next
  if (next.status === 'review' && next.draft) {
    const text = JSON.stringify(next.draft)
    if (text !== loadedDraft) {
      draft.value = JSON.parse(text)
      loadedDraft = text
    }
  }
  clearTimeout(pollTimer)
  if (next.status === 'recognizing') pollTimer = setTimeout(load, 2000)
}

async function load() {
  try {
    adopt(await intakeApi.get(props.jobId, { silent: job.value !== null }))
  } catch {
    if (job.value?.status === 'recognizing') pollTimer = setTimeout(load, 4000)
  }
}

async function save(manual = false) {
  if (!draft.value || job.value?.status !== 'review') return
  const text = JSON.stringify(draft.value)
  if (!manual && text === loadedDraft) return
  if (manual) busy.value = 'save'
  saveState.value = '正在保存…'
  try {
    await intakeApi.saveDraft(job.value.id, draft.value)
    loadedDraft = text
    saveState.value = '已自动保存'
    if (manual) toast.success('已保存')
  } catch {
    saveState.value = '保存失败，稍后重试'
  } finally {
    if (manual) busy.value = ''
  }
}
watch(draft, () => {
  saveState.value = ''
  clearTimeout(saveTimer)
  saveTimer = setTimeout(() => save(false), 1500)
}, { deep: true })

function addLine() {
  draft.value.lines.push({
    key: `m${Date.now()}`, goods: { mode: null, id: null, candidates: [], recognized: {}, new: { name: '', spec: '', unit_id: null, unit_name: '' } },
    quantity: '', unit_price: '', unit_confirmed: false, recognized_unit: null, warnings: [], uncertain: [],
  })
}

async function generate(confirm) {
  confirming.value = confirm
  if (blocked(confirm)) return jumpToFirstIssue()
  busy.value = confirm ? 'confirm' : 'generate'
  clearTimeout(saveTimer)
  try {
    const result = await intakeApi.generate(job.value.id, draft.value, confirm)
    loadedDraft = JSON.stringify(draft.value)
    created.value = result.data.created
    toast.success(result.message)
    adopt(result.data.job)
    emit('changed')
  } catch {
    // 拦截器已提示原因
  } finally {
    busy.value = ''
    confirming.value = false
  }
}

async function retry() {
  busy.value = 'retry'
  try {
    adopt(await intakeApi.recognize(job.value.id))
    emit('changed')
  } finally {
    busy.value = ''
  }
}

function cancel() {
  Modal.confirm({
    title: '取消这条识别记录？', content: '照片仍然保留，记录不能再生成收货单。', okText: '取消记录', okType: 'danger', cancelText: '返回',
    onOk: async () => { adopt(await intakeApi.cancel(job.value.id)); emit('changed') },
  })
}

function openReceipt() {
  router.push({ path: '/purchase/receipts', query: { id: job.value.receipt.id } })
}

watch(() => props.jobId, () => {
  job.value = null; draft.value = null; loadedDraft = ''; created.value = []
  load()
}, { immediate: true })
getOptions().then(response => { options.value = response.data.data }).catch(() => {})

onBeforeUnmount(() => {
  clearTimeout(pollTimer)
  clearTimeout(saveTimer)
  save(false)
})
</script>

<style scoped>
.review-head { display: flex; align-items: center; gap: 12px; flex-wrap: wrap; margin: 8px 0 12px; }
.review-head h2 { margin: 0; font-size: 18px; display: flex; align-items: center; gap: 8px; }
.back { padding-left: 0; }
.meta { color: #98a2b3; font-size: 12px; }
.spinning { font-size: 48px; color: #1677ff; }
.review-body { display: grid; grid-template-columns: minmax(280px, 2fr) minmax(0, 3fr); gap: 16px; align-items: start; }
.review-photos { position: sticky; top: 12px; }
.block { margin-bottom: 12px; }
.grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 0 12px; }
.span-2 { grid-column: span 2; }
.mode { margin-bottom: 8px; display: flex; }
.recognized { display: inline-block; font-size: 12px; color: #98a2b3; margin-right: 8px; }
.line { padding: 12px 0; border-top: 1px dashed #eaecf0; }
.line:first-of-type { border-top: 0; padding-top: 0; }
.line-head { display: flex; align-items: baseline; gap: 10px; margin-bottom: 6px; }
.line-head > .ant-btn { margin-left: auto; }
.amount { color: #98a2b3; font-size: 12px; font-variant-numeric: tabular-nums; }
.unit-check { margin: -8px 0 6px; }
.error-text { color: #d92d20; font-size: 13px; }
.warnings { margin: 6px 0 0; padding-left: 18px; color: #b54708; font-size: 13px; }
.totals { display: flex; gap: 12px; align-items: baseline; justify-content: flex-end; padding-top: 8px; border-top: 1px solid #f2f4f7; }
.totals strong { font-size: 16px; font-variant-numeric: tabular-nums; }
.review-foot {
  grid-column: 1 / -1; position: sticky; bottom: 0; z-index: 20; display: flex; align-items: center; gap: 8px;
  justify-content: flex-end; margin: 0 -24px; padding: 10px 24px calc(10px + env(safe-area-inset-bottom));
  background: #fff; border-top: 1px solid #eaecf0; box-shadow: 0 -4px 12px #1018280d; flex-wrap: wrap;
}
.issue-link { margin-right: auto; border: 0; background: none; color: #d92d20; cursor: pointer; font: inherit; padding: 0; }
.ready { margin-right: auto; color: #039855; }
.saved { color: #98a2b3; font-size: 12px; }
@media (max-width: 900px) {
  .review-body { grid-template-columns: 1fr; }
  .review-photos { position: static; }
}
@media (max-width: 560px) {
  .grid { grid-template-columns: 1fr; }
  .span-2 { grid-column: auto; }
  .review-foot { margin: 0 -12px; padding: 8px 12px calc(8px + env(safe-area-inset-bottom)); }
  .issue-link, .ready { width: 100%; }
}
</style>
