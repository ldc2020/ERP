<template>
  <div class="intake-page">
    <page-header />
    <ReviewPanel v-if="jobId" :job-id="jobId" @back="closeJob" @changed="loadJobs" />
    <template v-else>
      <a-card :bordered="false" class="block upload-card">
        <a-alert v-if="status && !status.configured" type="warning" show-icon class="notice"
          message="尚未配置识别服务" description="请管理员在部署配置中填写 AI_VISION_API_KEY 和 AI_VISION_MODEL。现在可以先手动录入。" />
        <div class="upload-layout">
          <div class="drop" :class="{ dragging }" @dragover.prevent="dragging = true" @dragleave.prevent="dragging = false"
            @drop.prevent="onDrop">
            <CameraOutlined class="drop-icon" />
            <h3>拍下送货单，AI 自动整理成收货单</h3>
            <p>支持送货单、发货单、销售单和发票；一张单据最多 {{ status?.max_images || 5 }} 页照片。</p>
            <a-space wrap>
              <a-button type="primary" :disabled="!canRecognize" @click="cameraInput.click()"><CameraOutlined /> 拍照</a-button>
              <a-button :disabled="!canRecognize" @click="fileInput.click()"><PictureOutlined /> 选择照片</a-button>
              <a-button type="link" :loading="busy === 'manual'" @click="manual">不识别，手动录入</a-button>
            </a-space>
            <input ref="cameraInput" type="file" accept="image/*" capture="environment" hidden @change="onPick">
            <input ref="fileInput" type="file" accept="image/*" multiple hidden @change="onPick">
          </div>
          <div v-if="picked.length" class="picked">
            <div class="thumbs">
              <div v-for="(item, index) in picked" :key="item.url" class="thumb">
                <img :src="item.url" :alt="`第 ${index + 1} 页`">
                <span class="page">{{ index + 1 }}</span>
                <button type="button" class="remove" aria-label="移除这张照片" @click="remove(index)"><CloseOutlined /></button>
              </div>
            </div>
            <a-button type="primary" size="large" block :loading="busy === 'upload'" @click="upload">
              开始识别（{{ picked.length }} 张）
            </a-button>
            <p class="privacy">照片会发送到已配置的识别服务{{ status?.model ? `（${status.model}）` : '' }}，并在本系统保留用于对照原单。</p>
          </div>
        </div>
        <p v-if="status?.configured" class="quota">今天已识别 {{ status.used_today }} / {{ status.daily_limit }} 次</p>
      </a-card>

      <a-card :bordered="false" title="识别记录" class="block">
        <template #extra><a-checkbox v-model:checked="mine" @change="loadJobs">只看我的</a-checkbox></template>
        <a-empty v-if="!loading && !jobs.length" description="还没有识别记录" />
        <RecordTable v-else :row-key="row => row.id" :columns="columns" :data-source="jobs" :loading="loading"
          :pagination="pagination" title-field="no" :scroll="{ x: 820 }" @change="next => loadJobs(next.current)">
          <template #bodyCell="{ column, record }">
            <template v-if="column.dataIndex === 'no'"><a @click="openJob(record.id)">{{ record.no }}</a></template>
            <template v-else-if="column.dataIndex === 'status'">
              <a-tag :color="STATUS_COLORS[record.status]">{{ record.status_label }}</a-tag>
            </template>
            <template v-else-if="column.dataIndex === 'supplier'">{{ record.supplier || '—' }}</template>
            <template v-else-if="column.dataIndex === 'receipt'">
              <router-link v-if="record.receipt" :to="{ path: '/purchase/receipts', query: { id: record.receipt.id } }">{{ record.receipt.no }}</router-link>
              <span v-else>—</span>
            </template>
            <template v-else-if="column.dataIndex === 'created_at'">{{ formatTime(record.created_at) }}</template>
            <template v-else-if="column.dataIndex === 'action'">
              <a @click="openJob(record.id)">{{ record.status === 'review' ? '去核对' : '查看' }}</a>
            </template>
          </template>
        </RecordTable>
      </a-card>
    </template>
  </div>
</template>

<script setup>
import { computed, onBeforeUnmount, onMounted, reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { message } from 'ant-design-vue'
import { CameraOutlined, CloseOutlined, PictureOutlined } from '@ant-design/icons-vue'
import PageHeader from '@/components/PageHeader.vue'
import RecordTable from '@/components/RecordTable.vue'
import { formatTime } from '@/modules/common/status'
import ReviewPanel from '../components/ReviewPanel.vue'
import { intakeApi } from '../api.js'
import { compressImage } from '../compress.js'

const STATUS_COLORS = { recognizing: 'processing', review: 'orange', done: 'green', failed: 'red', cancelled: 'default' }
const route = useRoute()
const router = useRouter()
const jobId = computed(() => Number(route.query.job) || null)

const status = ref(null)
const canRecognize = computed(() => Boolean(status.value?.configured))
const jobs = ref([])
const loading = ref(false)
const mine = ref(false)
const pagination = reactive({ current: 1, pageSize: 20, total: 0, showSizeChanger: false })
const columns = [
  { title: '单号', dataIndex: 'no', width: 170 },
  { title: '状态', dataIndex: 'status', width: 90 },
  { title: '供应商（识别）', dataIndex: 'supplier' },
  { title: '行数', dataIndex: 'line_count', width: 60, align: 'right' },
  { title: '照片', dataIndex: 'image_count', width: 60, align: 'right' },
  { title: '收货单', dataIndex: 'receipt', width: 170 },
  { title: '提交人', dataIndex: 'creator', width: 90 },
  { title: '时间', dataIndex: 'created_at', width: 150 },
  { title: '', dataIndex: 'action', width: 70 },
]

const cameraInput = ref(null)
const fileInput = ref(null)
const picked = ref([])
const dragging = ref(false)
const busy = ref('')
let pollTimer

function addFiles(files) {
  const images = [...files].filter(file => file.type.startsWith('image/') || /\.(heic|heif)$/i.test(file.name))
  const room = (status.value?.max_images || 5) - picked.value.length
  if (images.length > room) message.warning(`一张单据最多 ${status.value?.max_images || 5} 页照片`)
  picked.value.push(...images.slice(0, Math.max(room, 0)).map(file => ({ file, url: URL.createObjectURL(file) })))
}
function onPick(event) {
  addFiles(event.target.files)
  event.target.value = ''
}
function onDrop(event) {
  dragging.value = false
  if (canRecognize.value) addFiles(event.dataTransfer.files)
}
function remove(index) {
  URL.revokeObjectURL(picked.value[index].url)
  picked.value.splice(index, 1)
}

async function upload() {
  busy.value = 'upload'
  try {
    const files = await Promise.all(picked.value.map(item => compressImage(item.file)))
    const job = await intakeApi.upload(files)
    picked.value.forEach(item => URL.revokeObjectURL(item.url))
    picked.value = []
    openJob(job.id)
    loadStatus()
  } catch {
    // 拦截器已提示
  } finally {
    busy.value = ''
  }
}

async function manual() {
  busy.value = 'manual'
  try {
    openJob((await intakeApi.manual()).id)
  } finally {
    busy.value = ''
  }
}

function openJob(id) {
  router.push({ query: { ...route.query, job: id } })
}
function closeJob() {
  const { job, ...rest } = route.query
  router.push({ query: rest })
  loadJobs()
}

async function loadJobs(page = pagination.current) {
  loading.value = true
  pagination.current = page
  clearTimeout(pollTimer)
  try {
    const result = await intakeApi.list({ mine: mine.value || undefined, page, page_size: pagination.pageSize })
    jobs.value = result.items
    pagination.total = result.total
    if (!jobId.value && result.items.some(item => item.status === 'recognizing')) pollTimer = setTimeout(() => loadJobs(), 3000)
  } catch {
    // 拦截器已提示
  } finally {
    loading.value = false
  }
}
async function loadStatus() {
  try {
    status.value = await intakeApi.status()
  } catch {
    // 拦截器已提示
  }
}

onMounted(() => { loadStatus(); loadJobs(1) })
onBeforeUnmount(() => {
  clearTimeout(pollTimer)
  picked.value.forEach(item => URL.revokeObjectURL(item.url))
})
</script>

<style scoped>
.block { margin-bottom: 16px; }
.notice { margin-bottom: 16px; }
.upload-layout { display: grid; grid-template-columns: minmax(0, 1fr) auto; gap: 16px; }
.drop {
  border: 1.5px dashed #d0d5dd; border-radius: 12px; padding: 28px 20px; text-align: center; background: #fcfcfd;
  transition: border-color .2s, background .2s;
}
.drop.dragging { border-color: #1677ff; background: #f0f7ff; }
.drop-icon { font-size: 36px; color: #1677ff; }
.drop h3 { margin: 8px 0 4px; font-size: 16px; }
.drop p { color: #667085; margin: 0 0 16px; }
.picked { width: 320px; display: flex; flex-direction: column; gap: 12px; }
.thumbs { display: grid; grid-template-columns: repeat(3, 1fr); gap: 8px; }
.thumb { position: relative; aspect-ratio: 3 / 4; border-radius: 8px; overflow: hidden; background: #f2f4f7; }
.thumb img { width: 100%; height: 100%; object-fit: cover; }
.page { position: absolute; left: 6px; bottom: 6px; background: #0009; color: #fff; font-size: 12px; border-radius: 10px; padding: 0 6px; }
.remove { position: absolute; top: 4px; right: 4px; border: 0; border-radius: 50%; width: 22px; height: 22px; background: #0009; color: #fff; cursor: pointer; font-size: 11px; }
.privacy, .quota { margin: 0; font-size: 12px; color: #98a2b3; }
.quota { margin-top: 12px; }
@media (max-width: 760px) {
  .upload-layout { grid-template-columns: 1fr; }
  .picked { width: auto; }
}
</style>
