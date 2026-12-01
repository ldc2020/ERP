import request from '@/utils/axios'

const base = '/api/chat'
const data = response => response.data.data

export const chatApi = {
  searchUsers(q) {
    return request({ url: `${base}/users`, params: { q } }).then(data)
  },
  listConversations({ silent = false } = {}) {
    return request({ url: `${base}/conversations`, silent }).then(data)
  },
  openDirect(userId) {
    return request({ url: `${base}/direct`, method: 'post', data: { user_id: userId } }).then(data)
  },
  unread() {
    return request({ url: `${base}/unread`, silent: true }).then(data)
  },
  listMessages(conversationId, params = {}, { silent = false } = {}) {
    return request({ url: `${base}/conversations/${conversationId}/messages`, params, silent }).then(data)
  },
  sendMessage(conversationId, body) {
    return request({ url: `${base}/conversations/${conversationId}/messages`, method: 'post', data: body, silent: true }).then(data)
  },
  markRead(conversationId, messageId) {
    return request({ url: `${base}/conversations/${conversationId}/read`, method: 'post', data: { message_id: messageId }, silent: true }).then(data)
  },
  members(conversationId) {
    return request({ url: `${base}/conversations/${conversationId}/members` }).then(data)
  },
  createGroup(body) {
    return request({ url: `${base}/groups`, method: 'post', data: body }).then(data)
  },
  updateGroup(id, body) {
    return request({ url: `${base}/groups/${id}`, method: 'patch', data: body }).then(data)
  },
  addMembers(id, userIds) {
    return request({ url: `${base}/groups/${id}/members`, method: 'post', data: { user_ids: userIds } }).then(data)
  },
  removeMember(id, userId) {
    return request({ url: `${base}/groups/${id}/members/${userId}`, method: 'delete' }).then(data)
  },
  transferOwner(id, userId) {
    return request({ url: `${base}/groups/${id}/transfer`, method: 'post', data: { user_id: userId } }).then(data)
  },
  dissolveGroup(id) {
    return request({ url: `${base}/groups/${id}`, method: 'delete' }).then(data)
  },
  listBots(id) {
    return request({ url: `${base}/groups/${id}/bots` }).then(data)
  },
  createBot(id, body) {
    return request({ url: `${base}/groups/${id}/bots`, method: 'post', data: body }).then(data)
  },
  updateBot(botId, body) {
    return request({ url: `${base}/bots/${botId}`, method: 'patch', data: body }).then(data)
  },
  resetBot(botId) {
    return request({ url: `${base}/bots/${botId}/reset`, method: 'post' }).then(data)
  },
  deleteBot(botId) {
    return request({ url: `${base}/bots/${botId}`, method: 'delete' }).then(data)
  },
  botCalls(botId) {
    return request({ url: `${base}/bots/${botId}/calls` }).then(data)
  },
  pushConfig() {
    return request({ url: `${base}/push/config`, silent: true }).then(data)
  },
  pushSubscribe(subscription) {
    return request({ url: `${base}/push/subscriptions`, method: 'post', data: subscription, silent: true }).then(data)
  },
  pushUnsubscribe(endpoint) {
    return request({ url: `${base}/push/unsubscribe`, method: 'post', data: { endpoint }, silent: true }).then(data)
  },
  pushTest(endpoint) {
    return request({ url: `${base}/push/test`, method: 'post', data: { endpoint }, silent: true }).then(data)
  },
}
