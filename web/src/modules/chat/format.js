// 聊天界面的纯函数：时间标签、消息分组、预览文字、头像颜色。

const pad = value => String(value).padStart(2, '0')
const dayKey = date => `${date.getFullYear()}-${date.getMonth() + 1}-${date.getDate()}`
const GROUP_GAP = 5 * 60 * 1000

function daysBetween(date, now) {
  const start = value => new Date(value.getFullYear(), value.getMonth(), value.getDate()).getTime()
  return Math.round((start(now) - start(date)) / 86400000)
}

export function clockTime(timestamp) {
  const date = new Date(timestamp)
  return `${pad(date.getHours())}:${pad(date.getMinutes())}`
}

// 消息流的日期分隔：今天、昨天、本年显示月日，往年带年份。
export function dayLabel(timestamp, now = new Date()) {
  const date = new Date(timestamp)
  const days = daysBetween(date, now)
  if (days === 0) return '今天'
  if (days === 1) return '昨天'
  if (date.getFullYear() === now.getFullYear()) return `${date.getMonth() + 1}月${date.getDate()}日`
  return `${date.getFullYear()}年${date.getMonth() + 1}月${date.getDate()}日`
}

// 会话列表右上角的时间：今天显示时分，然后是「昨天」，更早显示月/日。
export function listTime(timestamp, now = new Date()) {
  if (!timestamp) return ''
  const date = new Date(timestamp)
  const days = daysBetween(date, now)
  if (days === 0) return clockTime(timestamp)
  if (days === 1) return '昨天'
  if (date.getFullYear() === now.getFullYear()) return `${date.getMonth() + 1}/${date.getDate()}`
  return `${date.getFullYear()}/${date.getMonth() + 1}/${date.getDate()}`
}

const senderKey = message => message.sender_type === 'bot' ? `bot:${message.bot_id}` : `user:${message.sender_id}`

// 把消息排成时间线：插入日期分隔，同一人 5 分钟内的连续消息只在第一条显示头像和名字。
export function buildTimeline(messages, currentUserId) {
  const items = []
  let previous = null
  let lastDay = null
  for (const message of messages) {
    const date = new Date(message.created_at)
    const day = dayKey(date)
    if (day !== lastDay) {
      items.push({ type: 'day', key: `day:${day}`, label: dayLabel(message.created_at) })
      lastDay = day
      previous = null
    }
    if (message.sender_type === 'system') {
      items.push({ type: 'system', key: `m:${message.client_id || message.id}`, message })
      previous = null
      continue
    }
    const continued = previous && senderKey(previous) === senderKey(message)
      && date - new Date(previous.created_at) < GROUP_GAP
    items.push({
      type: 'message', key: `m:${message.client_id || message.id}`, message,
      mine: message.sender_type === 'user' && message.sender_id === currentUserId,
      showSender: !continued,
    })
    previous = message
  }
  return items
}

export function senderName(message) {
  if (message.sender_type === 'system') return ''
  const sender = message.sender
  if (!sender) return message.sender_type === 'bot' ? '机器人' : '已删除的员工'
  return sender.name || sender.username
}

// 列表里的最后一条预览：群聊带发送人，Markdown 去掉标记符号。
export function previewText(conversation, currentUserId) {
  const message = conversation.last_message
  if (!message) return conversation.kind === 'group' ? '群聊已创建' : '还没有消息'
  let content = message.content.replace(/\s+/g, ' ').trim()
  if (message.kind === 'markdown') {
    content = content.replace(/\(https?:[^)]*\)/g, '').replace(/[#*`>\[\]_-]+/g, '').replace(/\s+/g, ' ').trim()
  }
  if (message.sender_type === 'system') return content
  if (message.sender_type === 'user' && message.sender_id === currentUserId) return conversation.kind === 'group' ? `我：${content}` : content
  if (conversation.kind === 'group' || message.sender_type === 'bot') return `${senderName(message)}：${content}`
  return content
}

const PALETTE = ['#1677ff', '#13a8a8', '#52c41a', '#fa8c16', '#eb2f96', '#722ed1', '#2f54eb', '#faad14']

export function avatarColor(seed) {
  const text = String(seed ?? '')
  let hash = 0
  for (const char of text) hash = (hash * 31 + char.codePointAt(0)) >>> 0
  return PALETTE[hash % PALETTE.length]
}

export function initials(name) {
  const text = String(name || '?').trim()
  return Array.from(text)[0] || '?'
}
