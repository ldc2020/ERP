<template>
  <MasterDataPage entity="partners" title="往来单位" permission="basedata:partner" :columns="columns" :fields="fields"
    :defaults="{ is_supplier: true }" :mobile-fields="['code', 'name', 'roles', 'contact', 'phone', 'available', 'operation']"
    search-placeholder="编号、名称、联系人或电话" empty-text="还没有往来单位。同一单位可以同时是客户和供应商。" />
</template>

<script setup>
import MasterDataPage from '../MasterDataPage.vue'

const roles = record => [record.is_supplier && '供应商', record.is_customer && '客户'].filter(Boolean).join('、')
const columns = [
  { title: '编号', dataIndex: 'code', width: 120 },
  { title: '名称', dataIndex: 'name' },
  { title: '类型', dataIndex: 'roles', width: 120, render: roles },
  { title: '联系人', dataIndex: 'contact', width: 100 },
  { title: '电话', dataIndex: 'phone', width: 140 },
]
const fields = [
  { name: 'code', label: '编号', maxlength: 40, placeholder: '留空自动生成' },
  { name: 'name', label: '名称', required: true, maxlength: 200 },
  { name: 'is_supplier', label: '供应商', type: 'checkbox' },
  { name: 'is_customer', label: '客户', type: 'checkbox' },
  { name: 'contact', label: '联系人', maxlength: 50 },
  { name: 'phone', label: '电话', maxlength: 50 },
  { name: 'address', label: '地址', maxlength: 500 },
]
</script>
