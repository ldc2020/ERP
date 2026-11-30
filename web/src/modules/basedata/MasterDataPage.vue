<template>
  <div>
    <page-header />

    <div class="table-search-wrapper">
      <a-card :bordered="false">
        <a-form layout="inline" :model="search" @finish="load">
          <a-form-item label="关键字">
            <a-input v-model:value="search.keyword" :placeholder="searchPlaceholder" allow-clear />
          </a-form-item>
          <a-form-item label="状态">
            <a-select v-model:value="search.available" placeholder="全部" allow-clear style="width: 120px">
              <a-select-option :value="true">启用</a-select-option>
              <a-select-option :value="false">停用</a-select-option>
            </a-select>
          </a-form-item>
          <a-form-item>
            <a-button type="primary" html-type="submit" :loading="loading">查询</a-button>
          </a-form-item>
        </a-form>
      </a-card>
    </div>

    <div class="table-wrapper">
      <a-card :title="`${title}列表`" :bordered="false">
        <template #extra>
          <a-button v-if="canManage" type="primary" @click="openForm()">新建{{ title }}</a-button>
        </template>
        <a-empty v-if="!loading && !records.length && !search.keyword && search.available === undefined"
          :description="emptyText">
          <a-button v-if="canManage" type="primary" @click="openForm()">新建{{ title }}</a-button>
        </a-empty>
        <RecordTable v-else :row-key="record => record.id" :columns="tableColumns" :data-source="records"
          :loading="loading" :pagination="{ pageSize: 20, showSizeChanger: false }" :mobile-fields="mobileFields"
          :title-field="titleField" :scroll="{ x: 720 }">
          <template #bodyCell="{ column, record }">
            <template v-if="column.dataIndex === 'available'">
              <a-tag :color="record.available ? 'green' : 'default'">{{ record.available ? '启用' : '停用' }}</a-tag>
            </template>
            <template v-else-if="column.render">{{ column.render(record) }}</template>
            <template v-else-if="column.dataIndex === 'operation'">
              <div style="display: flex; gap: 12px">
                <a @click="openForm(record)">修改</a>
                <a-popconfirm :title="`删除这个${title}？已被单据引用的只能停用。`" ok-text="删除" cancel-text="取消"
                  @confirm="remove(record)">
                  <a>删除</a>
                </a-popconfirm>
              </div>
            </template>
          </template>
        </RecordTable>
      </a-card>
    </div>

    <a-modal v-model:open="formOpen" :title="editing ? `修改${title}` : `新建${title}`" :confirm-loading="saving"
      ok-text="保存" cancel-text="取消" destroy-on-close @ok="submit">
      <a-form ref="formRef" :model="form" layout="vertical">
        <template v-for="field in fields" :key="field.name">
          <a-form-item v-if="field.type === 'checkbox'" :name="field.name">
            <a-checkbox v-model:checked="form[field.name]">{{ field.label }}</a-checkbox>
          </a-form-item>
          <a-form-item v-else :name="field.name" :label="field.label" :extra="fieldExtra(field)"
            :rules="fieldRules(field)">
            <a-select v-if="field.type === 'select'" v-model:value="form[field.name]" :options="field.options"
              :disabled="field.disabled?.(editing)" show-search option-filter-prop="label" />
            <a-textarea v-else-if="field.type === 'textarea'" v-model:value="form[field.name]" :rows="3"
              :maxlength="field.maxlength" />
            <a-input v-else v-model:value="form[field.name]" :maxlength="field.maxlength"
              :placeholder="field.placeholder" />
          </a-form-item>
        </template>
        <a-form-item name="available" label="状态">
          <a-radio-group v-model:value="form.available">
            <a-radio :value="true">启用</a-radio>
            <a-radio :value="false">停用</a-radio>
          </a-radio-group>
        </a-form-item>
        <a-form-item name="description" label="备注">
          <a-textarea v-model:value="form.description" :rows="2" :maxlength="1000" />
        </a-form-item>
      </a-form>
    </a-modal>
  </div>
</template>

<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import { message } from 'ant-design-vue'
import PageHeader from '@/components/PageHeader.vue'
import RecordTable from '@/components/RecordTable.vue'
import { hasPermission } from '@/auth/permissions'
import { createRecord, deleteRecord, listRecords, updateRecord } from './api'

const props = defineProps({
  entity: { type: String, required: true },
  title: { type: String, required: true },
  permission: { type: String, required: true },
  columns: { type: Array, required: true },
  fields: { type: Array, required: true },
  defaults: { type: Object, default: () => ({}) },
  mobileFields: Array,
  titleField: { type: String, default: 'name' },
  searchPlaceholder: { type: String, default: '编号或名称' },
  emptyText: { type: String, default: '还没有资料' },
})
const emit = defineEmits(['saved'])

const canManage = computed(() => hasPermission(`${props.permission}:manage`))
const tableColumns = computed(() => [
  ...props.columns,
  { title: '状态', dataIndex: 'available', width: 90 },
  ...(canManage.value ? [{ title: '操作', dataIndex: 'operation', width: 120 }] : []),
])

const search = reactive({ keyword: '', available: undefined })
const records = ref([])
const loading = ref(false)
const formOpen = ref(false)
const saving = ref(false)
const editing = ref(null)
const formRef = ref()
const form = reactive({})

async function load() {
  loading.value = true
  try {
    const { data } = await listRecords(props.entity, {
      keyword: search.keyword || undefined,
      available: search.available,
    })
    records.value = data.data
  } catch {
    // 拦截器已提示错误
  } finally {
    loading.value = false
  }
}

// 下拉选项的值是数字，按数字校验必填，文本按去空格后的内容校验
function fieldRules(field) {
  if (!field.required) return []
  const message = `请填写${field.label}`
  return field.type === 'select' ? [{ required: true, type: 'number', message }] : [{ required: true, whitespace: true, message }]
}

function fieldExtra(field) {
  return typeof field.extra === 'function' ? field.extra(editing.value) : field.extra
}

function openForm(record = null) {
  editing.value = record
  Object.keys(form).forEach(key => delete form[key])
  const blank = { available: true, description: '', ...props.defaults }
  props.fields.forEach(field => { blank[field.name] = blank[field.name] ?? (field.type === 'checkbox' ? false : '') })
  Object.assign(form, blank, record ? Object.fromEntries(Object.keys(blank).map(key => [key, record[key] ?? blank[key]])) : {})
  formOpen.value = true
}

async function submit() {
  try {
    await formRef.value.validate()
  } catch {
    return
  }
  saving.value = true
  try {
    const body = { ...form }
    const { data } = editing.value
      ? await updateRecord(props.entity, editing.value.id, body)
      : await createRecord(props.entity, body)
    message.success(data.message)
    formOpen.value = false
    emit('saved', data.data)
    await load()
  } catch {
    // 拦截器已提示错误
  } finally {
    saving.value = false
  }
}

async function remove(record) {
  try {
    const { data } = await deleteRecord(props.entity, record.id)
    message.success(data.message)
    await load()
  } catch {
    // 拦截器已提示错误
  }
}

onMounted(load)
defineExpose({ load })
</script>
