export const STATUS_COLORS = { draft: 'gold', confirmed: 'green', reversed: 'default' }

export const STATUS_OPTIONS = [
  { value: 'draft', label: '草稿' },
  { value: 'confirmed', label: '已确认' },
  { value: 'reversed', label: '已冲销' },
]

// 流水来源跳转到原单
export function sourceLink(entry) {
  if (entry.source_type?.startsWith('purchase_receipt')) return { path: '/purchase/receipts', query: { id: entry.source_id } }
  if (entry.source_type === 'opening') return { path: '/inventory/openings', query: { id: entry.source_id } }
  return null
}

export function formatTime(value) {
  if (!value) return ''
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return value
  const pad = number => String(number).padStart(2, '0')
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())} ${pad(date.getHours())}:${pad(date.getMinutes())}`
}

export function today() {
  const date = new Date()
  const pad = number => String(number).padStart(2, '0')
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`
}
