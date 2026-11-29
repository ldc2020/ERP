import request from '@/utils/axios'

export function login (body, rememberDevice = false) {
  return request({
    url: '/api/system/auth/login',
    method: 'post',
    headers: {
      ...(rememberDevice && { 'X-ERP-Remember': '1' }),
      'Content-Type': 'application/x-www-form-urlencoded'
    },
    data: body
  })
}

export function logoutDevice(marker) {
  return request.post('/api/system/auth/device/logout', { refresh_token: marker })
}

export function getNewToken (body) {
  return request({
    url: '/api/system/auth/token/refresh',
    method: 'post',
    data: body
  })
}

export function getCaptcha () {
  return request({
    url: '/api/system/auth/captcha/get',
    method: 'post',
  })
}

export function getLoginConfig () {
  return request.get('/api/system/auth/config')
}
