import assert from 'node:assert/strict'
import fs from 'node:fs'
import test from 'node:test'

test('loading another account replaces the previous account dynamic routes', async () => {
  let guard
  let registered
  const store = {
    state: { user: { hasGetRoute: false, routeList: [{ name: 'AdminOnly', path: '/admin-only' }] } },
    dispatch: async () => {},
    commit: () => { store.state.user.hasGetRoute = true },
  }
  const source = fs.readFileSync(new URL('../src/router/index.js', import.meta.url), 'utf8')
    .replace(/^import .*\r?\n/gm, '').replace('export default router', '')
  new Function('createRouter', 'createWebHistory', 'BasicLayout', 'Login', 'storage', 'store', 'generator', 'listToTree', source)(
    () => ({ beforeEach: hook => { guard = hook }, addRoute: route => { registered = route.children.map(child => child.name) } }),
    () => ({}), {}, {}, { get: () => 'signed-in' }, store, routes => routes, routes => routes,
  )
  await guard({ name: 'EmployeeChat', fullPath: '/chat' })
  assert.equal(registered.includes('AdminOnly'), true)
  store.state.user.hasGetRoute = false
  store.state.user.routeList = [{ name: 'EmployeeOnly', path: '/employee-only' }]
  await guard({ name: 'EmployeeChat', fullPath: '/chat' })
  assert.equal(registered.includes('AdminOnly'), false)
  assert.equal(registered.includes('EmployeeOnly'), true)
  assert.equal(registered.filter(name => name === 'EmployeeChat').length, 1)
})

test('signed-out workplace navigation preserves the destination for login', () => {
  let guard
  const source = fs.readFileSync(new URL('../src/router/index.js', import.meta.url), 'utf8')
    .replace(/^import .*\r?\n/gm, '').replace('export default router', '')
  new Function('createRouter', 'createWebHistory', 'BasicLayout', 'Login', 'storage', source)(
    () => ({ beforeEach: hook => { guard = hook } }), () => ({}), {}, {}, { get: () => null },
  )
  assert.deepEqual(guard({ fullPath: '/dashboard/workplace' }), {
    name: 'Login', query: { redirect: '/dashboard/workplace' },
  })
})

test('role actions and overlapping grants do not become additional page routes', () => {
  const source = fs.readFileSync(new URL('../src/store/modules/user.js', import.meta.url), 'utf8')
    .replace(/^import .*\r?\n/gm, '').replace('export default user', 'return user')
  const user = new Function(source)()
  const page = { id: 2, type: 2, route_path: '/dashboard/workplace' }
  const folder = { id: 1, type: 1, route_path: '/dashboard' }
  user.mutations.setRoute(user.state, [folder, page, { id: 3, type: 3, route_path: null }, page])
  assert.deepEqual(user.state.routeList, [folder, page])
  assert.equal(user.state.hasGetRoute, false)
  user.mutations.routesRegistered(user.state)
  assert.equal(user.state.hasGetRoute, true)
})

test('the home redirect is recalculated after the signed-in account menus load', async () => {
  let guard
  const store = {
    state: { user: { hasGetRoute: false, routeList: [] } },
    dispatch: async () => { store.state.user.routeList = [{ route_path: '/dashboard/workplace' }] },
    commit: () => { store.state.user.hasGetRoute = true },
  }
  const source = fs.readFileSync(new URL('../src/router/index.js', import.meta.url), 'utf8')
    .replace(/^import .*\r?\n/gm, '').replace('export default router', '')
  new Function('createRouter', 'createWebHistory', 'BasicLayout', 'Login', 'storage', 'store', 'generator', 'listToTree', source)(
    () => ({ beforeEach: hook => { guard = hook }, addRoute: () => {} }),
    () => ({}), {}, {}, { get: () => 'signed-in' }, store, routes => routes, routes => routes,
  )
  // 退出后换账号登录时，'/' 在菜单加载前已被重定向到聊天
  assert.equal(await guard({ name: 'EmployeeChat', fullPath: '/chat', redirectedFrom: { fullPath: '/' } }), '/')
})
