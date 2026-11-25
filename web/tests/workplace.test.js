import test from 'node:test'
import assert from 'node:assert/strict'
import { searchServices, serviceEntries } from '../src/modules/workplace/catalog.js'

const page = (name, path) => ({ name, route_path: path, type: 2, component_path: path.slice(1) })

test('service directory follows visible menu branches and deduplicates role entries', () => {
  const purchase = page('采购申请', '/orders')
  const entries = serviceEntries([
    { children: [purchase, purchase, page('工作台', '/desk')] },
    { hidden: true, children: [page('隐藏服务', '/hidden')] },
    { available: false, children: [page('停用服务', '/disabled')] },
    { ...purchase, type: 3, route_path: '/action' },
  ], '/desk')
  assert.deepEqual(entries.map(entry => entry.path), ['/chat', '/profile', '/company-profile', '/orders'])
  assert.deepEqual(searchServices(entries, ' 采购 '), [{ name: '采购申请', path: '/orders' }])
  assert.deepEqual(searchServices(entries, '无匹配'), [])
  assert.equal(serviceEntries([], '/desk').length, 3)
})
