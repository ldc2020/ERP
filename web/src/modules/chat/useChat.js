import { computed, nextTick, ref, toValue } from 'vue'
import { createUuid } from '../../utils/uuid.js'

const errorMessage = error => error?.response?.data?.message || error?.data?.message || error?.message || '请求失败，请重试'
const isSaved = item => Number.isInteger(item.id)
const sameMessage = (left, right) => left.id === right.id || (
  left.client_id && left.client_id === right.client_id && left.sender_id === right.sender_id
)
const isHidden = () => typeof document !== 'undefined' && document.visibilityState === 'hidden'

// The page owns layout and lifecycle; the controller owns requests, pagination, unread and retry state.
export function useChat({ api, currentUser, pollInterval = 2000, hiddenInterval = 10000, autoSelect = true }) {
  const conversations = ref([])
  const selectedId = ref(null)
  const messagesByRoom = ref({})
  const historyLoaded = ref({})
  const olderByRoom = ref({})
  const loadingContacts = ref(false)
  const loadingMessages = ref(false)
  const loadingOlder = ref(false)
  const syncError = ref('')
  const actionError = ref('')
  const messages = computed(() => messagesByRoom.value[selectedId.value] || [])
  const selected = computed(() => conversations.value.find(item => item.id === selectedId.value))
  const hasOlder = computed(() => olderByRoom.value[selectedId.value] || false)
  const failedMessages = computed(() => messages.value.filter(item => item.status === 'failed'))
  const unreadTotal = computed(() => conversations.value.reduce((sum, item) => sum + (item.unread_count || 0), 0))
  let timer
  let stopped = false
  let polling = false
  let messageRequests = 0
  let selectionVersion = 0
  const synchronizedThrough = {}
  const readThrough = {}

  function mergeMessages(roomId, incoming) {
    const merged = [...(messagesByRoom.value[roomId] || [])]
    for (const item of incoming) {
      const index = merged.findIndex(existing => sameMessage(existing, item))
      if (index === -1) merged.push(item)
      else merged[index] = item
    }
    merged.sort((left, right) => {
      if (isSaved(left) && isSaved(right)) return left.id - right.id
      if (isSaved(left) !== isSaved(right)) return isSaved(left) ? -1 : 1
      return left.created_at.localeCompare(right.created_at)
    })
    messagesByRoom.value = { ...messagesByRoom.value, [roomId]: merged }
  }

  // A read report that is still in flight must not be undone by an older list response.
  function applyLocalRead(list) {
    return list.map(item => {
      const read = readThrough[item.id]
      if (!read || item.last_read_id >= read) return item
      const latest = item.last_message?.id || 0
      return { ...item, last_read_id: read, unread_count: latest <= read ? 0 : item.unread_count, mentioned_me: latest <= read ? false : item.mentioned_me }
    })
  }

  async function refreshConversations(silent = false) {
    const result = await api.listConversations({ silent })
    if (!stopped) conversations.value = applyLocalRead(result)
  }

  function upsertConversation(conversation) {
    conversations.value = [conversation, ...conversations.value.filter(item => item.id !== conversation.id)]
  }

  function forgetConversation(roomId) {
    conversations.value = conversations.value.filter(item => item.id !== roomId)
    if (selectedId.value === roomId) selectedId.value = null
  }

  async function initialize() {
    loadingContacts.value = true
    actionError.value = ''
    try {
      await refreshConversations()
      loadingContacts.value = false
      await nextTick()
      if (stopped) return
      if (autoSelect && conversations.value.length && selectedId.value === null) await selectConversation(conversations.value[0].id)
    } catch (error) {
      actionError.value = errorMessage(error)
    } finally {
      loadingContacts.value = false
    }
  }

  async function selectConversation(roomId) {
    roomId = Number(roomId)
    if (selectedId.value === roomId && (historyLoaded.value[roomId] || loadingMessages.value)) return
    selectedId.value = roomId
    const version = ++selectionVersion
    actionError.value = ''
    if (historyLoaded.value[roomId]) {
      loadingMessages.value = false
      return
    }
    loadingMessages.value = true
    messageRequests += 1
    try {
      const result = await api.listMessages(roomId, { limit: 50 })
      if (stopped) return
      mergeMessages(roomId, result.items)
      synchronizedThrough[roomId] = result.items.at(-1)?.id || 0
      historyLoaded.value[roomId] = true
      olderByRoom.value[roomId] = result.has_more
    } catch (error) {
      if (version === selectionVersion) actionError.value = errorMessage(error)
    } finally {
      messageRequests -= 1
      if (version === selectionVersion) loadingMessages.value = false
    }
  }

  async function loadOlder() {
    const roomId = selectedId.value
    if (!roomId || loadingMessages.value || loadingOlder.value || !hasOlder.value) return
    const first = messages.value.find(isSaved)
    if (!first) return
    loadingOlder.value = true
    messageRequests += 1
    try {
      const result = await api.listMessages(roomId, { before_id: first.id, limit: 50 })
      if (stopped) return
      mergeMessages(roomId, result.items)
      olderByRoom.value[roomId] = result.has_more
    } catch (error) {
      actionError.value = errorMessage(error)
    } finally {
      messageRequests -= 1
      loadingOlder.value = false
    }
  }

  async function poll() {
    if (stopped || polling) return
    polling = true
    try {
      await refreshConversations(true)
      const roomId = selectedId.value
      if (roomId && historyLoaded.value[roomId] && messageRequests === 0) {
        // Send responses can jump past unseen incoming messages. Only fetched
        // history advances this cursor so every server message is synchronized.
        let afterId = synchronizedThrough[roomId] || 0
        let more = true
        messageRequests += 1
        try {
          // Catch up in bounded pages without skipping bursts larger than one page.
          while (more && !stopped && selectedId.value === roomId) {
            const result = await api.listMessages(roomId, { after_id: afterId, limit: 100 }, { silent: true })
            if (stopped) break
            mergeMessages(roomId, result.items)
            const nextId = result.items.at(-1)?.id
            more = result.has_more && nextId > afterId
            if (nextId) {
              afterId = nextId
              synchronizedThrough[roomId] = nextId
            }
          }
        } finally {
          messageRequests -= 1
        }
      }
      syncError.value = ''
    } catch (error) {
      if (!stopped) syncError.value = errorMessage(error)
    } finally {
      polling = false
    }
  }

  // 页面可见时按 pollInterval 同步，切到后台放慢到 hiddenInterval。
  function start() {
    stopped = false
    clearTimeout(timer)
    const tick = async () => {
      await poll()
      if (!stopped) timer = setTimeout(tick, isHidden() ? hiddenInterval : pollInterval)
    }
    timer = setTimeout(tick, pollInterval)
  }

  function stop() {
    stopped = true
    clearTimeout(timer)
  }

  async function markRead() {
    const roomId = selectedId.value
    const conversation = selected.value
    const latest = [...messages.value].reverse().find(isSaved)
    if (!conversation || !latest || latest.id <= Math.max(conversation.last_read_id || 0, readThrough[roomId] || 0)) return
    readThrough[roomId] = latest.id
    conversations.value = applyLocalRead(conversations.value)
    try {
      await api.markRead(roomId, latest.id)
    } catch {
      delete readThrough[roomId]  // 下次同步时重试
    }
  }

  async function openDirect(userId) {
    actionError.value = ''
    try {
      const conversation = await api.openDirect(userId)
      upsertConversation(conversation)
      await selectConversation(conversation.id)
      return conversation
    } catch (error) {
      actionError.value = errorMessage(error)
      throw error
    }
  }

  async function adopt(conversation) {
    upsertConversation(conversation)
    await selectConversation(conversation.id)
    await poll()
    return conversation
  }

  function canSendTo(conversation) {
    if (!conversation) return false
    if (conversation.kind === 'group') return !conversation.dissolved
    return Boolean(conversation.peer?.available)
  }

  async function deliver(roomId, pending) {
    mergeMessages(roomId, [{ ...pending, status: 'sending' }])
    try {
      const saved = await api.sendMessage(roomId, {
        content: pending.content, client_id: pending.client_id, mentions: pending.mentions || [],
      })
      if (!stopped) {
        mergeMessages(roomId, [saved])
        const conversation = conversations.value.find(item => item.id === roomId)
        if (conversation) {
          conversation.last_message = saved
          conversation.last_read_id = Math.max(conversation.last_read_id || 0, saved.id)
        }
      }
    } catch (error) {
      const existing = (messagesByRoom.value[roomId] || []).find(item => sameMessage(item, pending))
      // A poll may already have recovered a successful send whose response was lost.
      if (!stopped && existing && !isSaved(existing)) {
        mergeMessages(roomId, [{ ...pending, status: 'failed', error: errorMessage(error) }])
      }
    }
  }

  async function sendMessage({ roomId, content, mentions = [] }) {
    content = content.trim()
    actionError.value = ''
    if (!content || content.length > 4000) {
      actionError.value = '请输入 1–4000 字符的文字消息'
      return
    }
    roomId = Number(roomId)
    const conversation = conversations.value.find(item => item.id === roomId)
    if (!canSendTo(conversation)) {
      actionError.value = conversation?.kind === 'group' ? '群聊已解散，不能再发送消息' : '该员工已停用，暂时无法发送消息'
      return
    }
    const clientId = createUuid()
    const user = toValue(currentUser)
    await deliver(roomId, {
      id: `pending:${clientId}`, sender_id: user.id, sender_type: 'user', kind: 'text',
      sender: { id: user.id, username: user.username, name: user.name, avatar: user.avatar },
      content, mentions, created_at: new Date().toISOString(), client_id: clientId,
    })
  }

  async function retryMessage(clientId) {
    const pending = messages.value.find(item => item.client_id === clientId && item.status === 'failed')
    if (pending) await deliver(selectedId.value, pending)
  }

  return {
    conversations, selectedId, selected, messages, hasOlder, failedMessages, unreadTotal,
    loadingContacts, loadingMessages, loadingOlder, syncError, actionError,
    initialize, selectConversation, loadOlder, poll, start, stop, markRead,
    openDirect, adopt, forgetConversation, upsertConversation, canSendTo,
    sendMessage, retryMessage,
  }
}
