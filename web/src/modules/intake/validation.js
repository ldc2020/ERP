// 核对页的必填规则，与后端 app/modules/intake/validation.py 保持一致。
// 返回 { path: message }，页面据此把必填且缺失的字段标红。

const UNIT_ALIASES = [
  ['kg', '公斤', '千克'], ['t', '吨', '噸', 'ton'], ['g', '克'], ['m', '米'], ['l', '升'],
  ['pcs', 'pc', '件'], ['个', '只'], ['箱', 'ctn'],
]

export function unitKey(name) {
  const plain = String(name || '').replace(/\s+/g, '').toLowerCase()
  const group = UNIT_ALIASES.find(items => items.includes(plain))
  return group ? [...group].sort()[0] : plain
}

function decimalOk(value, places, positive) {
  if (value === null || value === undefined || value === '') return false
  const text = String(value).trim()
  const match = /^(\d+)(?:\.(\d+))?$/.exec(text)
  if (!match || (match[2] || '').length > places || match[1].length > 12) return false
  return !positive || Number(text) > 0
}

const blank = value => value === null || value === undefined || String(value).trim() === ''

export function draftIssues(draft, { confirm = false, showPrice = false, canCreateMaster = false, masters }) {
  const issues = {}
  const add = (path, message) => { if (!issues[path]) issues[path] = message }
  const { partners, goods, units, warehouses } = masters

  const partner = draft.partner || {}
  if (partner.mode === 'existing') {
    const record = partners.get(partner.id)
    if (!record) add('partner', '请选择供应商')
    else if (!record.is_supplier && !partner.make_supplier) add('partner', `${record.name} 不是供应商`)
    else if (!record.is_supplier && !canCreateMaster) add('partner', `${record.name} 目前只是客户，设为供应商需要「识别时新建商品与供应商」权限`)
  } else if (partner.mode === 'new') {
    if (blank(partner.new?.name)) add('partner.new.name', '请填写新供应商名称')
    else if (!canCreateMaster) add('partner', '新建供应商需要「识别时新建商品与供应商」权限，请改选已有供应商')
  } else {
    add('partner', '请选择或新建供应商')
  }

  if (!warehouses.has(draft.warehouse_id)) add('warehouse_id', '请选择仓库')
  if (!/^\d{4}-\d{2}-\d{2}$/.test(draft.business_date || '')) add('business_date', '请填写单据日期')

  const lines = draft.lines || []
  if (!lines.length) add('lines', '至少需要一行商品')
  lines.forEach((line, index) => {
    const prefix = `lines[${index}]`
    const label = `第 ${index + 1} 行`
    const item = line.goods || {}
    let selected = null
    if (item.mode === 'existing') {
      selected = goods.get(item.id)
      if (!selected) add(`${prefix}.goods`, `${label}请选择商品`)
    } else if (item.mode === 'new') {
      if (blank(item.new?.name)) add(`${prefix}.goods.new.name`, `${label}请填写新商品名称`)
      if (!units.has(item.new?.unit_id) && blank(item.new?.unit_name)) add(`${prefix}.goods.new.unit`, `${label}请填写新商品的计量单位`)
      if (!canCreateMaster) add(`${prefix}.goods`, `${label}新建商品需要「识别时新建商品与供应商」权限，请改选已有商品`)
    } else {
      add(`${prefix}.goods`, `${label}请选择或新建商品`)
    }
    if (!decimalOk(line.quantity, 3, true)) add(`${prefix}.quantity`, `${label}请填写大于 0 的数量（最多三位小数）`)
    if (selected && line.recognized_unit && !line.unit_confirmed) {
      const base = units.get(selected.unit_id)
      if (base && unitKey(base.name) !== unitKey(line.recognized_unit)) {
        add(`${prefix}.unit`, `${label}单据单位「${line.recognized_unit}」与商品基础单位「${base.name}」不同，请确认数量已按「${base.name}」填写`)
      }
    }
    if (showPrice && !blank(line.unit_price) && !decimalOk(line.unit_price, 4, false)) add(`${prefix}.unit_price`, `${label}单价格式不正确（最多四位小数）`)
    if (confirm && showPrice && blank(line.unit_price)) add(`${prefix}.unit_price`, `${label}直接入库前需要填写单价`)
  })
  if (confirm && !showPrice) add('confirm', '没有查看及录入采购价格的权限，不能直接入库，请生成收货单后由采购员补全单价')
  return issues
}

// 「标黄」：识别不确定、自动推断或金额对不上的字段，提示人工核对但不阻止提交。
export function lineAttention(line) {
  const uncertain = new Set(line.uncertain || [])
  return {
    goods: uncertain.has('name') || uncertain.has('spec') || (line.warnings || []).some(item => item.includes('规格') || item.includes('同名')),
    quantity: uncertain.has('quantity'),
    unit_price: uncertain.has('unit_price') || (line.warnings || []).some(item => item.includes('金额')),
  }
}
