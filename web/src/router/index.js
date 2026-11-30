import { createRouter, createWebHistory } from 'vue-router'
import BasicLayout from '@/layouts/basicLayout.vue'
import Login from '@/views/system/auth/login.vue'
import storage from '@/auth/storage'
import store from '@/store'
import { generator } from './generateRouter'
import { listToTree } from '@/utils/util'


const routes = [
  { path: '/login', name: 'Login', component: Login },
  { path: '/:catchAll(.*)', name: '404', meta: { title: '404' }, component: () => import('../views/exception/404.vue') },
]

const rootRouter = {
  path: '/',
  name: 'Index',
  // 有工作台权限的员工默认进入工作台，其余进入聊天
  redirect: () => store.state.user.routeList.some(menu => menu.route_path === '/dashboard/workplace')
    ? '/dashboard/workplace' : '/chat',
  component: BasicLayout,
  children: [
    {
      path: '/chat',
      name: 'EmployeeChat',
      meta: { title: '员工聊天' },
      component: () => import('../modules/chat/ChatPage.vue')
    },
    {
      path: '/company-profile',
      name: 'CompanyProfile',
      meta: { title: '公司资料' },
      component: () => import('../views/current/companyProfile.vue')
    },
    {
      path: '/profile',
      name: 'Profile',
      meta: {
        title: '个人中心',
        keepAlive: true,
      },
      component: () => import('../views/current/profile.vue')
    }
  ]
}
const staticChildren = [...rootRouter.children]

const router = createRouter({
  history: createWebHistory(),
  routes
});

router.beforeEach(to => {
  const token = storage.get('Access-Token') || storage.get('Refresh-Token')?.startsWith('device.')

  if (!token && to.name !== 'Login') {
    return { name: 'Login', query: to.fullPath === '/' ? {} : { redirect: to.fullPath } }
  } else if (token && to.name === 'Login') {
    return '/'
  } else if (token && !store.state.user.hasGetRoute) {
    return store.dispatch('getUserInfo').then(() => {
      const routersTree = listToTree(store.state.user.routeList);
      const routerMap = generator(routersTree)
      rootRouter.children = [ ...staticChildren, ...routerMap ];
      router.addRoute(rootRouter)
      store.commit('routesRegistered')
      // 首页跳转取决于当前账号的菜单；菜单加载前已算出的跳转要重新计算
      return to.redirectedFrom?.fullPath === '/' ? '/' : to.fullPath
    })
  }
})
export default router
