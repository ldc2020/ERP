// 输入框里的 @ 提及：找到光标前正在输入的 @词，插入选中的成员，发送时只保留仍在正文中的提及。

export function activeMention(text, caret) {
  const before = text.slice(0, caret)
  const match = before.match(/(^|[\s，。,.!?！？])@([^\s@]{0,20})$/)
  if (!match) return null
  return { query: match[2], start: caret - match[2].length - 1, end: caret }
}

export function insertMention(text, mention, label) {
  const inserted = `@${label} `
  return {
    text: text.slice(0, mention.start) + inserted + text.slice(mention.end),
    caret: mention.start + inserted.length,
  }
}

export function filterCandidates(candidates, query, limit = 8) {
  const keyword = query.trim().toLowerCase()
  return candidates.filter(item => !keyword
    || item.label.toLowerCase().includes(keyword)
    || (item.username || '').toLowerCase().includes(keyword)).slice(0, limit)
}

export function mentionsInText(text, picked) {
  const result = []
  const seen = new Set()
  for (const item of picked) {
    const key = `${item.type}:${item.id ?? ''}`
    if (seen.has(key) || !text.includes(`@${item.label}`)) continue
    seen.add(key)
    result.push(item.type === 'all' ? { type: 'all' } : { type: item.type, id: item.id })
  }
  return result
}
