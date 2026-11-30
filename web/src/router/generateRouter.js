const views = import.meta.glob("../views/**/**.vue")
// 业务模块页面放在 src/modules/<模块>/pages/，菜单组件路径写作 modules/<模块>/pages/<页面>。
const modulePages = import.meta.glob("../modules/*/pages/*.vue")

export function resolveComponent(componentPath, pages = { views, modulePages }) {
  if (!componentPath) return null
  if (componentPath.startsWith('modules/')) return pages.modulePages[`../${componentPath}.vue`] || null
  return pages.views[`../views/${componentPath}.vue`] || null
}

export const generator = (routers) => {
  return routers.map(item => {
    const currentRouter = {
      path: item.route_path,
      name: item.route_name,
      component: resolveComponent(item.component_path),
      redirect: item.redirect,
      meta: {
        title: item.name,
        icon: item.icon || undefined,
        keepAlive: item.cache,
        hidden: item.hidden,
        order: item.order
      },
    }
    if (item.children && item.children.length > 0) {
      currentRouter.children = generator(item.children)
    }
    return currentRouter
  });
}
