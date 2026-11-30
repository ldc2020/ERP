<template>
  <MasterDataPage entity="goods" title="商品" permission="basedata:goods" :columns="columns" :fields="fields"
    :mobile-fields="['code', 'name', 'spec', 'unit_name', 'available', 'operation']" search-placeholder="编号、名称或规格"
    empty-text="还没有商品。先在“计量单位”中添加吨、件等单位，再新建商品。" />
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import MasterDataPage from '../MasterDataPage.vue'
import { getOptions } from '../api'

const units = ref([])
const columns = [
  { title: '编号', dataIndex: 'code', width: 120 },
  { title: '名称', dataIndex: 'name' },
  { title: '规格', dataIndex: 'spec' },
  { title: '基础单位', dataIndex: 'unit_name', width: 100 },
]
const fields = computed(() => [
  { name: 'code', label: '编号', maxlength: 40, placeholder: '留空自动生成' },
  { name: 'name', label: '名称', required: true, maxlength: 100 },
  { name: 'spec', label: '规格', maxlength: 100 },
  {
    name: 'unit_id', label: '基础单位', type: 'select', required: true,
    options: units.value.map(unit => ({ value: unit.id, label: unit.name })),
    disabled: editing => Boolean(editing?.unit_locked),
    extra: editing => editing?.unit_locked ? '已有库存流水，基础单位已锁定' : '库存按基础单位记数，产生库存流水后不能修改',
  },
])

onMounted(async () => {
  try {
    const { data } = await getOptions()
    units.value = data.data.units
  } catch {
    // 拦截器已提示错误
  }
})
</script>
