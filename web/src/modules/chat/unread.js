import { reactive } from 'vue'
import { setTitleBadge } from '../../auth/branding.js'

// 导航「员工聊天」和浏览器标签标题上的未读总数。聊天页按会话列表更新，其他页面由布局定时查询。
export const chatUnread = reactive({ total: 0 })

export function setChatUnread(total) {
  chatUnread.total = Math.max(0, Number(total) || 0)
  setTitleBadge(chatUnread.total)
}
