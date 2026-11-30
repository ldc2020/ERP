<template>
  <div class="lines-editor">
    <div v-for="(line, index) in lines" :key="line.key" class="line">
      <span class="line-no">{{ index + 1 }}</span>
      <a-select v-model:value="line.goods_id" class="goods" placeholder="选择商品" show-search
        :filter-option="filterGoods" :options="goodsOptions" :disabled="disabled" aria-label="商品"
        :status="highlight && !line.goods_id && (line.quantity || lines.length === 1) ? 'error' : ''" />
      <span class="unit">{{ goodsById[line.goods_id]?.unit_name || '' }}</span>
      <a-input-number v-model:value="line.quantity" class="number" string-mode :precision="3" :min="0"
        placeholder="数量" :disabled="disabled" aria-label="数量"
        :status="highlight && (line.goods_id || lines.length === 1) && !isQuantity(line.quantity) ? 'error' : ''" />
      <template v-if="withPrice">
        <a-input-number v-model:value="line.unit_price" class="number" string-mode :precision="4" :min="0"
          :placeholder="priceRequired ? '单价（确认前必填）' : '单价'" :disabled="disabled" aria-label="单价"
          :status="priceRequired && line.goods_id && (line.unit_price === undefined || line.unit_price === null || line.unit_price === '') ? 'error' : ''" />
        <span class="amount">{{ lineAmount(line.quantity, line.unit_price) || '—' }}</span>
      </template>
      <a-button type="link" danger :disabled="disabled || lines.length === 1" aria-label="删除这一行"
        @click="lines.splice(index, 1)">删除</a-button>
    </div>
    <div class="footer">
      <a-button :disabled="disabled" @click="addLine">添加一行</a-button>
      <span v-if="withPrice" class="total">合计 <strong>{{ total || '未定价' }}</strong></span>
    </div>
  </div>
</template>

<script setup>
import { computed } from 'vue'
import { isQuantity, lineAmount, sumAmounts } from './decimal'
import { blankLine } from './lines'

const props = defineProps({
  lines: { type: Array, required: true },
  goods: { type: Array, default: () => [] },
  withPrice: Boolean,
  disabled: Boolean,
  highlight: Boolean,      // 必填且缺失的商品、数量标红
  priceRequired: Boolean,  // 确认入库前必须有单价：未填的单价标红

})

const goodsById = computed(() => Object.fromEntries(props.goods.map(item => [item.id, item])))
const goodsOptions = computed(() => props.goods.map(item => ({
  value: item.id,
  label: [item.code, item.name, item.spec].filter(Boolean).join(' · '),
})))
const total = computed(() => sumAmounts(props.lines.map(line => lineAmount(line.quantity, line.unit_price))))

function filterGoods(input, option) {
  return option.label.toLowerCase().includes(input.trim().toLowerCase())
}

function addLine() {
  props.lines.push(blankLine())
}
</script>

<style scoped>
.lines-editor { display: grid; gap: 8px; }
.line { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.line-no { width: 20px; color: #8a97a5; }
.goods { flex: 1 1 260px; min-width: 200px; }
.unit { width: 40px; color: #526170; }
.number { width: 130px; }
.amount { width: 110px; text-align: right; font-variant-numeric: tabular-nums; }
.footer { display: flex; align-items: center; justify-content: space-between; margin-top: 4px; }
.total strong { font-size: 16px; font-variant-numeric: tabular-nums; }
@media (max-width: 760px) {
  .line { padding: 8px; border: 1px solid #dce2e8; border-radius: 8px; }
  .goods { flex-basis: 100%; }
  .number { flex: 1 1 120px; }
}
</style>
