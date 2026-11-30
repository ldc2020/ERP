// 机器人消息支持的安全 Markdown 子集。先整体转义 HTML，只生成白名单内的标签；
// 链接只接受 http/https，新窗口打开。输出可以直接用于 v-html。

const ESCAPES = { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }
export const escapeHtml = text => String(text).replace(/[&<>"']/g, char => ESCAPES[char])

const SAFE_URL = /^https?:\/\/[^\s<>"']+$/i

function inline(text) {
  const codes = []
  let html = escapeHtml(text).replace(/`([^`]+)`/g, (_, code) => {
    codes.push(`<code>${code}</code>`)
    return `\u0000${codes.length - 1}\u0000`
  })
  html = html.replace(/\[([^\]]+)\]\(([^)\s]+)\)/g, (match, label, url) => {
    const raw = url.replace(/&amp;/g, '&')
    return SAFE_URL.test(raw) ? `<a href="${url}" target="_blank" rel="noopener noreferrer">${label}</a>` : label
  })
  html = html.replace(/(^|[\s(（])(https?:\/\/[^\s<]+[^\s<.,;:!?)）。，；：！？])/g,
    (match, lead, url) => `${lead}<a href="${url}" target="_blank" rel="noopener noreferrer">${url}</a>`)
  html = html.replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>')
    .replace(/(^|[^*])\*([^*\s][^*]*)\*/g, '$1<em>$2</em>')
  return html.replace(/\u0000(\d+)\u0000/g, (_, index) => codes[Number(index)])
}

export function renderMarkdown(source) {
  const lines = String(source).replace(/\r\n?/g, '\n').split('\n')
  const out = []
  let list = null
  let paragraph = []
  const flushParagraph = () => {
    if (paragraph.length) out.push(`<p>${paragraph.map(inline).join('<br>')}</p>`)
    paragraph = []
  }
  const flushList = () => {
    if (list) out.push(`<${list.tag}>${list.items.map(item => `<li>${inline(item)}</li>`).join('')}</${list.tag}>`)
    list = null
  }
  for (let index = 0; index < lines.length; index += 1) {
    const line = lines[index]
    if (/^```/.test(line)) {
      flushParagraph(); flushList()
      const code = []
      for (index += 1; index < lines.length && !/^```/.test(lines[index]); index += 1) code.push(lines[index])
      out.push(`<pre><code>${escapeHtml(code.join('\n'))}</code></pre>`)
      continue
    }
    const heading = line.match(/^(#{1,6})\s+(.*)$/)
    const bullet = line.match(/^\s*[-*+]\s+(.*)$/)
    const ordered = line.match(/^\s*\d+[.)]\s+(.*)$/)
    const quote = line.match(/^>\s?(.*)$/)
    if (heading) {
      flushParagraph(); flushList()
      const level = Math.min(heading[1].length + 2, 6)  // 消息里的标题不宜过大
      out.push(`<h${level}>${inline(heading[2])}</h${level}>`)
    } else if (bullet || ordered) {
      flushParagraph()
      const tag = bullet ? 'ul' : 'ol'
      if (list?.tag !== tag) { flushList(); list = { tag, items: [] } }
      list.items.push((bullet || ordered)[1])
    } else if (quote) {
      flushParagraph(); flushList()
      out.push(`<blockquote>${inline(quote[1])}</blockquote>`)
    } else if (!line.trim()) {
      flushParagraph(); flushList()
    } else {
      flushList()
      paragraph.push(line)
    }
  }
  flushParagraph(); flushList()
  return out.join('')
}

// 员工文字消息按片段渲染（不用 v-html）：普通文字、@ 提及、网址。
export function textSegments(content, mentionNames = []) {
  const names = [...new Set(mentionNames.filter(Boolean))].sort((a, b) => b.length - a.length)
  const escaped = names.map(name => name.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'))
  const pattern = new RegExp([
    '(https?:\\/\\/[^\\s<]+[^\\s<.,;:!?)）。，；：！？])',
    ...(escaped.length ? [`(@(?:${escaped.join('|')}))`] : []),
  ].join('|'), 'g')
  const segments = []
  let last = 0
  for (const match of content.matchAll(pattern)) {
    if (match.index > last) segments.push({ type: 'text', value: content.slice(last, match.index) })
    segments.push({ type: match[1] ? 'link' : 'mention', value: match[0] })
    last = match.index + match[0].length
  }
  if (last < content.length) segments.push({ type: 'text', value: content.slice(last) })
  return segments
}
