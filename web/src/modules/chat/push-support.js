// 新消息通知的纯函数：判断当前环境能否开启通知，处理订阅公钥。

const IOS = /iPad|iPhone|iPod/

export function readEnvironment(win = window) {
  const nav = win.navigator
  return {
    secure: Boolean(win.isSecureContext),
    serviceWorker: 'serviceWorker' in nav,
    pushManager: 'PushManager' in win,
    notification: 'Notification' in win,
    ios: IOS.test(nav.userAgent) || (nav.platform === 'MacIntel' && nav.maxTouchPoints > 1),
    standalone: Boolean(win.matchMedia?.('(display-mode: standalone)').matches || nav.standalone === true),
  }
}

// ok：可以开启；insecure：网址不是 HTTPS；install：iPhone 需要先添加到主屏幕；unsupported：浏览器不支持
export function pushSupport(env) {
  if (!env.secure) return 'insecure'
  if (env.ios && !env.standalone) return 'install'
  if (!env.serviceWorker || !env.pushManager || !env.notification) return 'unsupported'
  return 'ok'
}

export function keyToBytes(base64url) {
  const base64 = base64url.replace(/-/g, '+').replace(/_/g, '/').padEnd(Math.ceil(base64url.length / 4) * 4, '=')
  return Uint8Array.from(atob(base64), char => char.charCodeAt(0))
}

// 订阅使用的公钥与服务器当前公钥是否相同（服务器更换签名密钥后需要重新订阅）
export function sameKey(buffer, base64url) {
  if (!buffer) return false
  const left = new Uint8Array(buffer)
  const right = keyToBytes(base64url)
  return left.length === right.length && left.every((value, index) => value === right[index])
}
