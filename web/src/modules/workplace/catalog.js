const common = [
  { path: '/chat', name: '员工聊天' },
  { path: '/profile', name: '个人中心' },
  { path: '/company-profile', name: '公司资料' },
]

export function serviceEntries(menuTree, currentPath) {
  const entries = new Map(common.map(entry => [entry.path, entry]))
  function visit(menu) {
    if (menu.hidden || menu.available === false) return
    if (menu.type === 2 && menu.component_path && menu.route_path && !entries.has(menu.route_path)) {
      entries.set(menu.route_path, { path: menu.route_path, name: menu.name })
    }
    menu.children?.forEach(visit)
  }
  menuTree.forEach(visit)
  entries.delete(currentPath)
  return [...entries.values()]
}

export function searchServices(entries, query) {
  const keyword = query.trim().toLowerCase()
  return entries.filter(entry => entry.name.toLowerCase().includes(keyword))
}
