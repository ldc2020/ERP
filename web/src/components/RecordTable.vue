<template>
  <a-table class="record-table" :columns="displayColumns" :scroll="narrow ? undefined : scroll">
    <template v-for="(_, name) in $slots" #[name]="slotProps">
      <slot :name="name" v-bind="slotProps" />
    </template>
  </a-table>
</template>

<script setup>
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'

const props = defineProps({
  columns: { type: Array, required: true },
  scroll: Object,
  mobileFields: Array,
  titleField: { type: String, default: 'name' },
})

const media = window.matchMedia('(max-width: 760px)')
const narrow = ref(media.matches)
const resize = () => { narrow.value = media.matches }
onMounted(() => media.addEventListener('change', resize))
onBeforeUnmount(() => media.removeEventListener('change', resize))

const displayColumns = computed(() => {
  if (!narrow.value) return props.columns
  return props.columns.filter(col => col.dataIndex !== 'index'
    && (!props.mobileFields || props.mobileFields.includes(col.dataIndex))).map(col => ({
    ...col, align: 'left', width: undefined, fixed: undefined, ellipsis: false,
    customCell: () => ({
      'data-label': col.title,
      class: {
        'record-title': col.dataIndex === props.titleField,
        'record-actions': col.dataIndex === 'operation',
      },
    }),
  }))
})
</script>

<style scoped>
@media (max-width: 760px) {
  .record-table :deep(.ant-table-container table),
  .record-table :deep(tbody) { display: block; width: 100%; }
  .record-table :deep(colgroup),
  .record-table :deep(.ant-table-thead th:not(.ant-table-selection-column)) { display: none; }
  .record-table :deep(.ant-table-thead .ant-table-selection-column) { width: auto; background: transparent; border: 0; }
  .record-table :deep(.ant-table-thead .ant-table-selection-column::after) { content: '全选本页'; margin-left: 8px; }
  .record-table :deep(tr.ant-table-row) {
    display: flex; flex-direction: column; position: relative; gap: 5px;
    margin-bottom: 12px; padding: 12px; border: 1px solid #dce2e8; border-radius: 8px;
  }
  .record-table :deep(tr.ant-table-row > td.ant-table-cell) {
    display: block; padding: 0; border: 0; text-align: left;
    white-space: normal; overflow-wrap: anywhere; background: transparent;
  }
  .record-table :deep(td[data-label]::before) {
    content: attr(data-label); display: inline-block; min-width: 5em;
    margin-right: 8px; color: #526170; font-size: 13px;
  }
  .record-table :deep(td.record-title) { order: -1; font-weight: 600; font-size: 16px; padding-right: 32px !important; }
  .record-table :deep(td.record-title::before),
  .record-table :deep(td.record-actions::before) { display: none; }
  .record-table :deep(tr.ant-table-row .ant-table-selection-column) { position: absolute; top: 12px; right: 12px; }
  .record-table :deep(td.record-actions) { margin-top: 5px; border-top: 1px solid #edf0f3 !important; }
  .record-table :deep(td.record-actions div) { flex-wrap: wrap; }
  .record-table :deep(td.record-actions a) { display: inline-flex; align-items: center; min-height: 36px; }
}
</style>
