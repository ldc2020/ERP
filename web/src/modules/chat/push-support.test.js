import assert from 'node:assert/strict'
import test from 'node:test'
import { keyToBytes, pushSupport, readEnvironment, sameKey } from './push-support.js'

const iphone = 'Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.5 Mobile/15E148 Safari/604.1'

function fakeWindow({ secure = true, ua = iphone, standalone = false, platform = 'iPhone', touch = 5, push = true } = {}) {
  const navigator = { userAgent: ua, platform, maxTouchPoints: touch, standalone }
  if (push) navigator.serviceWorker = {}
  const win = { isSecureContext: secure, navigator, matchMedia: () => ({ matches: standalone }) }
  if (push) Object.assign(win, { PushManager: class {}, Notification: class {} })
  return win
}

test('iPhone needs HTTPS and the home-screen app before notifications can be enabled', () => {
  assert.equal(pushSupport(readEnvironment(fakeWindow({ secure: false, standalone: true }))), 'insecure')
  assert.equal(pushSupport(readEnvironment(fakeWindow({ push: false }))), 'install')
  assert.equal(pushSupport(readEnvironment(fakeWindow({ standalone: true }))), 'ok')
  const env = readEnvironment(fakeWindow({ standalone: true }))
  assert.equal(env.ios, true)
})

test('iPad in desktop mode is still treated as iOS; desktop browsers without push are unsupported', () => {
  const ipad = readEnvironment(fakeWindow({ ua: 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)', platform: 'MacIntel' }))
  assert.equal(ipad.ios, true)
  assert.equal(pushSupport(ipad), 'install')
  const mac = readEnvironment(fakeWindow({ ua: 'Mozilla/5.0 (Macintosh)', platform: 'MacIntel', touch: 0 }))
  assert.equal(pushSupport(mac), 'ok')
  const old = readEnvironment(fakeWindow({ ua: 'Mozilla/5.0 (Windows NT 10.0)', platform: 'Win32', touch: 0, push: false }))
  assert.equal(pushSupport(old), 'unsupported')
})

test('server key converts to bytes and detects a changed key', () => {
  const raw = Buffer.concat([Buffer.from([4]), Buffer.alloc(64, 0xfb)])
  const key = raw.toString('base64url')
  const bytes = keyToBytes(key)
  assert.equal(bytes.length, 65)
  assert.deepEqual([...bytes], [...raw])
  assert.equal(sameKey(bytes.buffer, key), true)
  const changed = Buffer.from(raw)
  changed[10] = 0
  assert.equal(sameKey(bytes.buffer, changed.toString('base64url')), false)
  assert.equal(sameKey(null, key), false)
})
