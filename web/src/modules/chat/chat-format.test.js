import test from 'node:test'
import assert from 'node:assert/strict'
import { buildTimeline, dayLabel, listTime, previewText } from './format.js'
import { renderMarkdown, textSegments } from './markdown.js'
import { activeMention, filterCandidates, insertMention, mentionsInText } from './mentions.js'

const at = (day, time) => new Date(`2026-11-${String(day).padStart(2, '0')}T${time}:00`).toISOString()
const now = new Date('2026-11-30T15:00:00')

test('time labels follow today, yesterday, this year and earlier years', () => {
  assert.equal(dayLabel(at(30, '09:00'), now), '今天')
  assert.equal(dayLabel(at(29, '23:59'), now), '昨天')
  assert.equal(dayLabel(at(12, '08:00'), now), '11月12日')
  assert.equal(dayLabel('2025-02-03T08:00:00', now), '2025年2月3日')
  assert.equal(listTime(at(30, '09:05'), now), '09:05')
  assert.equal(listTime(at(29, '09:05'), now), '昨天')
  assert.equal(listTime(at(2, '09:05'), now), '11/2')
})

test('timeline inserts day dividers and groups one sender within five minutes', () => {
  const user = (id, sender, time, day = 30) => ({ id, client_id: `c${id}`, sender_type: 'user', sender_id: sender, created_at: at(day, time), content: 'x' })
  const items = buildTimeline([
    user(1, 2, '09:00', 29),
    user(2, 2, '09:00'), user(3, 2, '09:03'), user(4, 2, '09:09'),
    { id: 5, client_id: 'c5', sender_type: 'system', created_at: at(30, '09:10'), content: '张三 邀请 李四 加入群聊' },
    user(6, 2, '09:11'), user(7, 1, '09:11'),
    { id: 8, client_id: 'c8', sender_type: 'bot', bot_id: 3, created_at: at(30, '09:12'), content: 'x' },
  ], 1)
  assert.deepEqual(items.map(item => item.type === 'message' ? `${item.message.id}${item.showSender ? '+' : '-'}${item.mine ? 'm' : ''}` : item.type),
    ['day', '1+', 'day', '2+', '3-', '4+', 'system', '6+', '7+m', '8+'])
})

test('previews name group senders and mark own messages', () => {
  const message = { sender_type: 'user', sender_id: 2, sender: { name: '鲍勃' }, kind: 'text', content: '你好\n大家' }
  assert.equal(previewText({ kind: 'group', last_message: message }, 1), '鲍勃：你好 大家')
  assert.equal(previewText({ kind: 'direct', last_message: message }, 1), '你好 大家')
  assert.equal(previewText({ kind: 'group', last_message: { ...message, sender_id: 1 } }, 1), '我：你好 大家')
  assert.equal(previewText({ kind: 'group', last_message: { sender_type: 'bot', sender: { name: '库存助手', bot: true }, kind: 'markdown', content: '## 日报\n- **入库**' } }, 1), '库存助手：日报 入库')
  assert.equal(previewText({ kind: 'group', last_message: null }, 1), '群聊已创建')
})

test('markdown escapes HTML and only links http addresses', () => {
  const html = renderMarkdown('## 今日入库\n- **螺纹钢** 10.5 吨\n- [明细](https://erp.example.com/a?b=1&c=2)\n\n<script>alert(1)</script> [x](javascript:alert(1)) `<b>`\n```\n<i>code</i>\n```')
  assert.match(html, /<h4>今日入库<\/h4>/)
  assert.match(html, /<ul><li><strong>螺纹钢<\/strong> 10.5 吨<\/li><li><a href="https:\/\/erp.example.com\/a\?b=1&amp;c=2" target="_blank" rel="noopener noreferrer">明细<\/a><\/li><\/ul>/)
  assert.doesNotMatch(html, /<script|<i>|<b>|javascript:/)
  assert.match(html, /&lt;script&gt;/)
  assert.match(html, /<pre><code>&lt;i&gt;code&lt;\/i&gt;<\/code><\/pre>/)
  assert.doesNotMatch(renderMarkdown('[x](https://a.com" onclick="alert(1))'), /onclick="/)
})

test('text segments highlight mentions and links without HTML', () => {
  assert.deepEqual(textSegments('@鲍勃 看 https://a.com/x。<b>', ['鲍勃']), [
    { type: 'mention', value: '@鲍勃' }, { type: 'text', value: ' 看 ' },
    { type: 'link', value: 'https://a.com/x' }, { type: 'text', value: '。<b>' },
  ])
  assert.deepEqual(textSegments('邮件 a@鲍勃', []), [{ type: 'text', value: '邮件 a@鲍勃' }])
})

test('mention typing, insertion and send-time filtering', () => {
  assert.deepEqual(activeMention('你好 @鲍', 5), { query: '鲍', start: 3, end: 5 })
  assert.equal(activeMention('mail@abc', 8), null)
  assert.deepEqual(activeMention('@', 1), { query: '', start: 0, end: 1 })
  const inserted = insertMention('你好 @鲍 在吗', { start: 3, end: 5 }, '鲍勃')
  assert.deepEqual(inserted, { text: '你好 @鲍勃  在吗', caret: 7 })
  const candidates = [{ type: 'user', id: 2, label: '鲍勃', username: 'bob' }, { type: 'bot', id: 3, label: '库存助手' }]
  assert.deepEqual(filterCandidates(candidates, 'BO').map(item => item.id), [2])
  assert.deepEqual(mentionsInText('@鲍勃 你好', [...candidates, candidates[0]]), [{ type: 'user', id: 2 }])
})
