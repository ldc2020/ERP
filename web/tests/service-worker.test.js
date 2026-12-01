import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'
import vm from 'node:vm'

const source = readFileSync(new URL('../public/sw.js', import.meta.url), 'utf8')

// 在假的 Service Worker 环境里执行 public/sw.js，记录它调用的浏览器接口
function loadWorker({ windows = [] } = {}) {
  const calls = { notifications: [], badges: [], opened: [], messages: [] }
  const listeners = {}
  const self = {
    location: { origin: 'https://erp.example.com' },
    navigator: {
      setAppBadge: async count => { calls.badges.push(count) },
      clearAppBadge: async () => { calls.badges.push(0) },
    },
    registration: { showNotification: async (title, options) => { calls.notifications.push({ title, options }) } },
    clients: {
      claim: async () => {},
      matchAll: async () => windows.map(url => ({
        url,
        postMessage: message => calls.messages.push({ url, message }),
        focus: async () => { calls.opened.push(`focus:${url}`) },
      })),
      openWindow: async url => { calls.opened.push(url) },
    },
    skipWaiting: () => {},
    addEventListener: (type, handler) => { listeners[type] = handler },
  }
  vm.runInNewContext(source, { self, URL })
  async function fire(type, event) {
    let pending
    listeners[type]({ ...event, waitUntil: promise => { pending = promise } })
    await pending
  }
  return { calls, fire }
}

const pushEvent = data => ({ data: { json: () => data } })
// 沙箱里创建的对象原型不同，比较前转成普通数据
const plain = value => JSON.parse(JSON.stringify(value))

test('push shows the chat notification and sets the home-screen icon badge', async () => {
  const { calls, fire } = loadWorker()
  await fire('push', pushEvent({
    title: '采购群', body: '[有人@我]李四：明天盘点', tag: 'chat-4', url: '/chat?c=4', badge: 3,
  }))
  assert.deepEqual(plain(calls.notifications), [{
    title: '采购群',
    options: { body: '[有人@我]李四：明天盘点', icon: '/logo.png', badge: '/logo.png', data: { url: '/chat?c=4' }, tag: 'chat-4', renotify: true },
  }])
  assert.deepEqual(calls.badges, [3])
  await fire('push', pushEvent({ title: '已读', body: 'x', badge: 0 }))
  assert.deepEqual(calls.badges, [3, 0])
})

test('an unreadable push still shows a notification so iOS keeps the permission', async () => {
  const { calls, fire } = loadWorker()
  await fire('push', { data: { json: () => { throw new SyntaxError('bad') } } })
  assert.equal(calls.notifications.length, 1)
  assert.equal(calls.notifications[0].options.body, '你有新消息')
  assert.deepEqual(calls.badges, [])
})

test('tapping a notification opens the conversation in the running app or a new window', async () => {
  const running = loadWorker({ windows: ['https://erp.example.com/dashboard/workplace'] })
  const notification = { close() { this.closed = true }, data: { url: '/chat?c=4' } }
  await running.fire('notificationclick', { notification })
  assert.equal(notification.closed, true)
  assert.deepEqual(plain(running.calls.messages), [{
    url: 'https://erp.example.com/dashboard/workplace',
    message: { type: 'open-url', url: 'https://erp.example.com/chat?c=4' },
  }])
  assert.deepEqual(running.calls.opened, ['focus:https://erp.example.com/dashboard/workplace'])

  const closed = loadWorker()
  await closed.fire('notificationclick', { notification: { close() {}, data: { url: '/chat?c=9' } } })
  assert.deepEqual(closed.calls.opened, ['https://erp.example.com/chat?c=9'])
})
