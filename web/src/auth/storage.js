const deviceKey = 'erp.remembered-login'

function readDevice() {
  const raw = window.localStorage?.getItem(deviceKey)
  return raw ? JSON.parse(raw) : null
}

const storage = {
  get(key) {
    const value = window.sessionStorage.getItem(key)
    return value === null ? undefined : JSON.parse(value)
  },
  set(key, value) {
    window.sessionStorage.setItem(key, JSON.stringify(value))
  },
  remove(key) {
    window.sessionStorage.removeItem(key)
  },
  sessionId() {
    return this.get('Auth-Session') || this.startSession()
  },
  startSession() {
    // This identity changes on login/logout, never on an access-token refresh.
    const id = Array.from(crypto.getRandomValues(new Uint8Array(16)), value => value.toString(16).padStart(2, '0')).join('')
    this.set('Auth-Session', id)
    return id
  },
  endSession() {
    const marker = this.get('Refresh-Token')
    if (marker?.startsWith('device.') && readDevice()?.marker === marker) {
      window.localStorage.removeItem(deviceKey)
    }
    this.startSession()
    this.remove('Access-Token')
    this.remove('Refresh-Token')
  },
  rememberDevice(marker) {
    window.localStorage.setItem(deviceKey, JSON.stringify({ marker }))
  },
  restoreDevice() {
    const device = readDevice()
    const marker = this.get('Refresh-Token')
    if (marker?.startsWith('device.') && marker !== device?.marker) this.endSession()
    if (!device || this.get('Access-Token') || this.get('Separate-Login')) return
    this.startSession()
    this.set('Refresh-Token', device.marker)
  },
  initialize() {
    if (window.location.pathname === '/login' && new URLSearchParams(window.location.search).get('separate') === '1') {
      this.set('Separate-Login', true)
    }
    this.restoreDevice()
    window.addEventListener('storage', event => {
      if (event.key !== deviceKey || this.get('Separate-Login')) return
      const marker = this.get('Refresh-Token')
      if (marker?.startsWith('device.') && marker !== readDevice()?.marker) window.location.reload()
    })
  },
}

export default storage
