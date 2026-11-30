<template>
  <MasterDataPage entity="units" title="计量单位" permission="basedata:unit" :columns="columns" :fields="fields"
    :mobile-fields="['name', 'available', 'operation']" search-placeholder="单位名称"
    empty-text="还没有计量单位，例如吨、件、包。" />
</template>

<script setup>
import MasterDataPage from '../MasterDataPage.vue'

const columns = [{ title: '名称', dataIndex: 'name' }]
const fields = [{ name: 'name', label: '名称', required: true, maxlength: 20, placeholder: '例如：吨' }]
</script>
