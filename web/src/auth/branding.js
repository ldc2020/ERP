import { reactive } from 'vue'

// 登录页和顶栏显示本实例公司资料中的名称，未填写时显示通用名称
export const branding = reactive({ companyName: '' })

export function setCompanyName(name) {
  branding.companyName = name || ''
  document.title = branding.companyName ? `${branding.companyName} · ERP` : 'ERP 工作台'
}

export function displayName() {
  return branding.companyName || 'ERP 管理系统'
}
