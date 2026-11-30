import store from '@/store'

// 页面只用于决定是否显示按钮，接口仍由后端逐项校验权限。
export function hasPermission(permission) {
  const user = store.state.user
  return Boolean(user.basicInfo.is_superuser) || user.permissions.includes(permission)
}
