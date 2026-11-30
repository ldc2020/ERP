<template>
  <MasterDataPage entity="warehouses" title="仓库" permission="basedata:warehouse" :columns="columns" :fields="fields"
    :mobile-fields="['code', 'name', 'address', 'available', 'operation']" empty-text="还没有仓库。" />
</template>

<script setup>
import MasterDataPage from '../MasterDataPage.vue'

const columns = [
  { title: '编号', dataIndex: 'code', width: 120 },
  { title: '名称', dataIndex: 'name' },
  { title: '地址', dataIndex: 'address' },
]
const fields = [
  { name: 'code', label: '编号', maxlength: 40, placeholder: '留空自动生成' },
  { name: 'name', label: '名称', required: true, maxlength: 100 },
  { name: 'address', label: '地址', maxlength: 500 },
]
</script>
