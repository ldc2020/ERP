import test from 'node:test'
import assert from 'node:assert/strict'
import { draftIssues, lineAttention, unitKey } from './validation.js'

const masters = {
  partners: new Map([[1, { id: 1, name: '华东钢材', is_supplier: true }], [2, { id: 2, name: '老客户', is_supplier: false }]]),
  goods: new Map([[5, { id: 5, name: '螺纹钢', unit_id: 9 }]]),
  units: new Map([[9, { id: 9, name: '吨' }]]),
  warehouses: new Map([[3, { id: 3, name: '一号仓' }]]),
}
const line = (extra = {}) => ({ goods: { mode: 'existing', id: 5 }, quantity: '10.5', unit_price: '200', recognized_unit: '吨', ...extra })
const draft = (extra = {}) => ({
  partner: { mode: 'existing', id: 1 }, warehouse_id: 3, business_date: '2026-11-30', lines: [line()], ...extra,
})

test('a complete draft has no issues and units match through aliases', () => {
  assert.deepEqual(draftIssues(draft(), { masters, showPrice: true, confirm: true }), {})
  assert.equal(unitKey('T'), unitKey('吨'))
  assert.equal(unitKey('公斤'), unitKey('KG'))
})

test('missing required fields are reported by path', () => {
  const issues = draftIssues(draft({
    partner: { mode: null }, warehouse_id: null, business_date: '',
    lines: [line({ goods: { mode: null }, quantity: '0' }), line({ goods: { mode: 'new', new: { name: ' ', unit_name: '' } } })],
  }), { masters, canCreateMaster: true })
  assert.deepEqual(Object.keys(issues).sort(), [
    'business_date', 'lines[0].goods', 'lines[0].quantity', 'lines[1].goods.new.name', 'lines[1].goods.new.unit', 'partner', 'warehouse_id',
  ])
})

test('unit mismatch must be confirmed and prices are only required for direct stock-in', () => {
  const mismatch = draft({ lines: [line({ recognized_unit: '公斤', unit_price: null })] })
  assert.match(draftIssues(mismatch, { masters, showPrice: true })['lines[0].unit'], /基础单位「吨」/)
  mismatch.lines[0].unit_confirmed = true
  assert.deepEqual(draftIssues(mismatch, { masters, showPrice: true }), {})
  assert.match(draftIssues(mismatch, { masters, showPrice: true, confirm: true })['lines[0].unit_price'], /直接入库前/)
  assert.match(draftIssues(mismatch, { masters, showPrice: false, confirm: true }).confirm, /没有查看及录入采购价格的权限/)
})

test('creating or promoting master data needs its permission', () => {
  assert.match(draftIssues(draft({ partner: { mode: 'new', new: { name: '新供应商' } } }), { masters }).partner, /权限/)
  assert.deepEqual(draftIssues(draft({ partner: { mode: 'new', new: { name: '新供应商' } } }), { masters, canCreateMaster: true }), {})
  assert.match(draftIssues(draft({ partner: { mode: 'existing', id: 2 } }), { masters }).partner, /不是供应商/)
  assert.deepEqual(draftIssues(draft({ partner: { mode: 'existing', id: 2, make_supplier: true } }), { masters, canCreateMaster: true }), {})
})

test('uncertain fields are highlighted for review', () => {
  assert.deepEqual(lineAttention({ uncertain: ['unit_price'], warnings: ['规格不同'] }), { goods: true, quantity: false, unit_price: true })
})
