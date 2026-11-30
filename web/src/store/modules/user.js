import { getCurrentUserInfo } from '@/api/user'

const user = {
  state: {
    basicInfo: {},
    routeList: [],
    permissions: [],
    hasGetRoute: false
  },
  mutations: {
    setPermissions(state, menus) {
      state.permissions = [...new Set(menus.map(menu => menu.permission).filter(Boolean))]
    },
    setRoute(state, routers) {
      const pages = routers.filter(menu => [1, 2].includes(menu.type) && menu.route_path)
      state.routeList = [...new Map(pages.map(menu => [menu.id, menu])).values()]
    },
    routesRegistered(state) {
      state.hasGetRoute = true
    },
    setAvatar(state, avatar) {
      state.basicInfo.avatar = avatar
    }
  },
  actions: {
    getUserInfo({ commit, state }) {
      return new Promise((resolve, reject) => {
        getCurrentUserInfo().then(response => {
          const result = response.data;
          const routers = result.data.menus;
          delete result.data.menus;
          commit('setPermissions', routers)
          commit('setRoute', routers)
          state.basicInfo = Object.assign(state.basicInfo || {}, result.data);
          resolve()
        }).catch(error => {
          reject(error)
        })
      })
    },

    clearUserInfo({ state }) {
      state.basicInfo = {};
      state.routeList = [];
      state.permissions = [];
      state.hasGetRoute = false;
    }
  }
}

export default user
