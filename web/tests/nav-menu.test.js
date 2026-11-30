import test from 'node:test'
import assert from 'node:assert/strict'
import { navItems, openKeysFor } from '../src/layouts/navMenu.js'

const page = (name, path, extra = {}) => ({ name, route_path: path, type: 2, ...extra })
const dir = (name, path, children, extra = {}) => ({ name, route_path: path, type: 1, children, ...extra })

const tree = [
  dir('仪表盘', '/dashboard', [page('工作台', '/dashboard/workplace')], { icon: 'DashboardOutlined' }),
  dir('进销存', '/trade', [
    page('智能进货', '/intake/jobs'),
    dir('采购', '/purchase', [page('采购收货', '/purchase/receipts')]),
    dir('库存', '/inventory', [page('分仓结存', '/inventory/balances'), page('隐藏页', '/inventory/x', { hidden: true })]),
    dir('空目录', '/empty', [page('隐藏页', '/empty/x', { hidden: true })]),
  ], { icon: 'ShopOutlined' }),
]

test('nested directories render as group titles under one collapsible section', () => {
  const items = navItems(tree, { icon: name => `icon:${name}` })
  assert.deepEqual(items.map(item => [item.key, item.icon]), [['/dashboard', 'icon:DashboardOutlined'], ['/trade', 'icon:ShopOutlined']])
  const section = items[1].children
  assert.deepEqual(section.map(item => item.type || 'item'), ['item', 'group', 'group'])
  assert.equal(section[1].label, '采购')
  assert.deepEqual(section[1].children.map(item => item.key), ['/purchase/receipts'])
  assert.deepEqual(section[2].children.map(item => item.key), ['/inventory/balances'])
})

test('open keys follow collapsible ancestors only', () => {
  const items = navItems(tree)
  assert.deepEqual(openKeysFor(items, '/inventory/balances'), ['/trade'])
  assert.deepEqual(openKeysFor(items, '/intake/jobs'), ['/trade'])
  assert.deepEqual(openKeysFor(items, '/dashboard/workplace'), ['/dashboard'])
  assert.equal(openKeysFor(items, '/chat'), null)
})
