// 只负责新消息通知：显示锁屏通知、更新 App 图标上的未读数、点通知打开对应会话。
// 不拦截网络请求，页面和接口照常联网加载。

self.addEventListener('install', () => self.skipWaiting())
self.addEventListener('activate', event => event.waitUntil(self.clients.claim()))

function setBadge(count) {
  const navigator = self.navigator
  if (typeof count !== 'number' || !navigator.setAppBadge) return Promise.resolve()
  return (count > 0 ? navigator.setAppBadge(count) : navigator.clearAppBadge()).catch(() => {})
}

self.addEventListener('push', event => {
  let data = {}
  try {
    data = event.data ? event.data.json() : {}
  } catch {
    data = {}
  }
  const options = {
    body: data.body || '你有新消息',
    icon: '/logo.png',
    badge: '/logo.png',
    data: { url: data.url || '/chat' },
  }
  // 同一会话只保留最新一条通知，并重新提醒
  if (data.tag) Object.assign(options, { tag: data.tag, renotify: true })
  // iPhone 要求每次推送都显示通知，否则会收回通知权限
  event.waitUntil(Promise.all([
    self.registration.showNotification(data.title || 'ERP 工作台', options),
    setBadge(data.badge),
  ]))
})

self.addEventListener('notificationclick', event => {
  event.notification.close()
  const url = new URL(event.notification.data?.url || '/chat', self.location.origin).href
  event.waitUntil((async () => {
    const windows = await self.clients.matchAll({ type: 'window', includeUncontrolled: true })
    const client = windows.find(item => new URL(item.url).origin === self.location.origin)
    if (!client) {
      await self.clients.openWindow(url)
      return
    }
    client.postMessage({ type: 'open-url', url })
    try {
      await client.focus()
    } catch {
      // 部分浏览器不允许在这里切换窗口，页面仍会跳到对应会话
    }
  })())
})
