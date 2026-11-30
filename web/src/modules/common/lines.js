let nextKey = 1

export function blankLine() {
  return { key: `new-${Date.now()}-${nextKey++}`, goods_id: undefined, quantity: undefined, unit_price: undefined }
}

// 详情转为可编辑行；没有价格权限时不带单价字段
export function editableLines(lines) {
  return lines.map(line => ({
    key: `line-${line.id}`, goods_id: line.goods_id, quantity: line.quantity, unit_price: line.unit_price ?? undefined,
  }))
}

// 校验并转换为接口格式，返回错误提示或行数组
export function linesPayload(lines, withPrice, isQuantity) {
  const filled = lines.filter(line => line.goods_id || line.quantity)
  if (!filled.length) return { error: '请至少填写一行商品' }
  for (const [index, line] of filled.entries()) {
    if (!line.goods_id) return { error: `第 ${index + 1} 行请选择商品` }
    if (!isQuantity(line.quantity)) return { error: `第 ${index + 1} 行数量须大于 0，最多三位小数` }
  }
  return {
    lines: filled.map(line => ({
      goods_id: line.goods_id,
      quantity: String(line.quantity),
      ...(withPrice ? { unit_price: line.unit_price === undefined || line.unit_price === '' || line.unit_price === null ? null : String(line.unit_price) } : {}),
    })),
  }
}
