import { reactive } from 'vue'
import storage from '@/auth/storage'
import { chatApi } from './api.js'
import { keyToBytes, pushSupport, readEnvironment, sameKey } from './push-support.js'
import { setIconBadge } from './unread.js'

// 本设备的新消息通知状态。iPhone 需要从主屏幕打开 App 且网址为 HTTPS 才能开启。
export const pushState = reactive({
  support: 'unsupported',
  ios: false,
  permission: 'default',
  subscribed: false,
  busy: false,
})

const OPT_OUT_KEY = 'erp.chat-push-off'

function remember(key, value) {
  try {
    if (value) window.localStorage.setItem(key, '1')
    else window.localStorage.removeItem(key)
  } catch {
    // 无痕模式等环境不能写入本地存储，不影响通知本身
  }
}

function recalled(key) {
  try {
    return window.localStorage.getItem(key) === '1'
  } catch {
    return false
  }
}

let registration
export function registerWorker() {
  if (pushSupport(readEnvironment()) === 'insecure' || !('serviceWorker' in navigator)) return null
  registration ||= navigator.serviceWorker.register('/sw.js').then(() => navigator.serviceWorker.ready)
  registration.catch(() => { registration = null })
  return registration
}

async function currentSubscription() {
  const worker = await registerWorker()
  return worker ? worker.pushManager.getSubscription() : null
}

export async function refreshPushState() {
  const env = readEnvironment()
  pushState.ios = env.ios
  pushState.support = pushSupport(env)
  if (pushState.support !== 'ok') return
  pushState.permission = Notification.permission
  const subscription = await currentSubscription().catch(() => null)
  pushState.subscribed = Boolean(subscription) && Notification.permission === 'granted'
}

async function subscribeAndSave() {
  const worker = await registerWorker()
  const { public_key: publicKey } = await chatApi.pushConfig()
  let subscription = await worker.pushManager.getSubscription()
  if (subscription && !sameKey(subscription.options?.applicationServerKey, publicKey)) {
    await subscription.unsubscribe()
    subscription = null
  }
  subscription ||= await worker.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: keyToBytes(publicKey) })
  await chatApi.pushSubscribe(subscription.toJSON())
  pushState.subscribed = true
  return subscription
}

// 必须在点击事件里调用：iPhone 只在用户点按后弹出通知授权
export async function enablePush() {
  const permission = await Notification.requestPermission()
  pushState.permission = permission
  if (permission !== 'granted') {
    throw new Error(permission === 'denied'
      ? '通知权限已被拒绝，请在手机「设置 → 通知 → ERP 工作台」中允许通知'
      : '没有开启通知')
  }
  pushState.busy = true
  try {
    await subscribeAndSave()
    remember(OPT_OUT_KEY, false)
  } finally {
    pushState.busy = false
  }
}

// 用户主动关闭或退出登录：服务器不再推送到本设备，并清除图标上的未读数
export async function disablePush({ optOut = true } = {}) {
  if (optOut) remember(OPT_OUT_KEY, true)
  pushState.busy = true
  try {
    const subscription = await currentSubscription().catch(() => null)
    if (subscription) {
      await chatApi.pushUnsubscribe(subscription.endpoint).catch(() => {})
      await subscription.unsubscribe().catch(() => {})
    }
    pushState.subscribed = false
    setIconBadge(0)
  } finally {
    pushState.busy = false
  }
}

// 登录后调用：已授权的设备自动把订阅绑定到当前账号，服务器更换密钥后自动重新订阅
export async function syncPush() {
  await refreshPushState()
  if (pushState.support !== 'ok' || pushState.permission !== 'granted') return
  if (storage.get('Separate-Login') || recalled(OPT_OUT_KEY)) return
  try {
    await subscribeAndSave()
  } catch {
    pushState.subscribed = false
  }
}

export async function sendTestPush() {
  const subscription = await currentSubscription()
  if (!subscription) throw new Error('这台设备还没有开启新消息通知')
  return chatApi.pushTest(subscription.endpoint)
}

// 读完某个会话后，清掉通知中心里这个会话的通知
export async function closeNotifications(conversationId) {
  try {
    const worker = await navigator.serviceWorker?.getRegistration?.()
    const list = await worker?.getNotifications?.({ tag: `chat-${conversationId}` })
    list?.forEach(item => item.close())
  } catch {
    // 不支持读取已显示通知的浏览器忽略
  }
}

const DISMISS_KEY = 'erp.chat-push-tip'
export const tipDismissed = state => recalled(`${DISMISS_KEY}.${state}`)
export const dismissTip = state => remember(`${DISMISS_KEY}.${state}`, true)
