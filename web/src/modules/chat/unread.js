import { reactive } from 'vue'
import { setTitleBadge } from '../../auth/branding.js'

// 导航「员工聊天」、手机顶栏、浏览器标签标题和主屏幕 App 图标上的未读总数。
// 聊天页按会话列表更新，其他页面由布局定时查询。
export const chatUnread = reactive({ total: 0 })

export function setChatUnread(total) {
  chatUnread.total = Math.max(0, Number(total) || 0)
  setTitleBadge(chatUnread.total)
  setIconBadge(chatUnread.total)
}

// 主屏幕 App 图标右上角的红色数字（iPhone 需开启通知后才显示）
export function setIconBadge(count) {
  if (typeof navigator === 'undefined' || !('setAppBadge' in navigator)) return
  const action = count > 0 ? navigator.setAppBadge(count) : navigator.clearAppBadge()
  action?.catch?.(() => {})
}
