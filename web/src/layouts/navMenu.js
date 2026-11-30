// 左侧导航由已授权菜单树生成。顶层目录是可折叠的子菜单；目录下的目录（如「进销存」下的
// 「采购」「库存」）显示成分组标题，页面直接列在标题下，避免三层展开。

export function navItems(tree, { icon = () => undefined, depth = 0 } = {}) {
  const items = []
  for (const item of tree) {
    if (item.hidden) continue
    const children = item.children?.length ? navItems(item.children, { icon, depth: depth + 1 }) : null
    if (children && depth >= 1) {
      if (children.length) items.push({ type: 'group', key: `group:${item.route_path}`, label: item.name, children })
      continue
    }
    const entry = { key: item.route_path, title: item.name, label: item.name, icon: item.icon ? icon(item.icon) : undefined }
    if (children) entry.children = children
    items.push(entry)
  }
  return items
}

// 当前页面所在的可折叠目录链（分组不计入），没有找到时返回 null。
export function openKeysFor(items, path, trail = []) {
  for (const item of items) {
    if (!item.children) {
      if (item.key === path) return trail
      continue
    }
    const next = item.type === 'group' ? trail : [...trail, item.key]
    const found = openKeysFor(item.children, path, next)
    if (found) return found
  }
  return null
}
