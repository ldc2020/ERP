import { reactive } from 'vue'

// 登录页和顶栏显示本实例公司资料中的名称，未填写时显示通用名称
export const branding = reactive({ companyName: '' })
let badge = 0

function applyTitle() {
  const base = branding.companyName ? `${branding.companyName} · ERP` : 'ERP 工作台'
  document.title = badge ? `(${badge > 99 ? '99+' : badge}) ${base}` : base
}

export function setCompanyName(name) {
  branding.companyName = name || ''
  applyTitle()
}

// 浏览器标签标题前显示聊天未读数
export function setTitleBadge(count) {
  badge = count
  if (typeof document !== 'undefined') applyTitle()
}

export function displayName() {
  return branding.companyName || 'ERP 管理系统'
}
