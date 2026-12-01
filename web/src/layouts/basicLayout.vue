<template>
  <a-layout>
    <a-layout-header class="header" style="display: flex">
      <div class="left-header">
        <a-button class="mobile-menu" aria-label="导航菜单" aria-controls="erp-nav"
          :aria-expanded="mobileMenuOpen" @click="mobileMenuOpen = !mobileMenuOpen">
          <icons.MenuOutlined />
        </a-button>
        <a-button type="link" class="logo-btn">
          <a-image src="/logo.png" :preview="false" :width="28" :height="28" />
          <h1 style="margin-left: 10px;">{{ displayName() }}</h1>
        </a-button>
      </div>
      <div style="flex: 1 0 0%"></div>
      <div class="right-header">
        <a-button
          v-if="route.path !== '/chat'" type="text" class="mobile-chat" @click="router.push('/chat')"
          :aria-label="chatUnread.total ? `员工聊天，${chatUnread.total} 条未读` : '员工聊天'"
        >
          <a-badge :count="chatUnread.total" :overflow-count="99" :offset="[4, -2]">
            <icons.MessageOutlined class="mobile-chat-icon" />
          </a-badge>
        </a-button>
        <a-dropdown>
          <a class="ant-dropdown-link" @click.prevent>
            <a-avatar :src="store.state.user.basicInfo.avatar" :size="30" ></a-avatar>
            <span style="margin-left: 10px;">{{ store.state.user.basicInfo.username }}</span>
          </a>
          <template #overlay>
            <a-menu @click="dropDownClick">
              <a-menu-item key="1">个人中心</a-menu-item>
              <a-menu-item key="3">公司资料</a-menu-item>
              <a-menu-item key="2">退出登录</a-menu-item>
            </a-menu>
          </template>
        </a-dropdown>
      </div>
    </a-layout-header>
    <a-layout>
      <a-layout-sider id="erp-nav" width="200" :class="{ 'mobile-open': mobileMenuOpen }">
        <a-menu v-model:openKeys="menuState.openKeys" v-model:selectedKeys="menuState.selectedKeys" mode="inline" theme="light"
          :style="{ height: '100%', borderRight: 0 }" :items="menuState.menus" @click="handleClick"></a-menu>
      </a-layout-sider>
      <a-layout class="page-content">
        <a-layout-content :style="{ minHeight: 'calc(100vh - 64px)' }">
          <router-view v-slot="{ Component, route }">
            <keep-alive v-if="route.meta.keepAlive">
              <component :is="Component" />
            </keep-alive>
            <component :is="Component" v-if="!route.meta.keepAlive" />
          </router-view>
        </a-layout-content>
      </a-layout>
    </a-layout>
  </a-layout>
</template>

<script lang="ts" setup>
import { ref, reactive, watch, onMounted, onBeforeUnmount } from "vue";
import type { MenuProps } from "ant-design-vue";
import { useRouter, useRoute } from "vue-router";
import storage from '@/auth/storage'
import { logoutDevice } from '@/api/auth'
import store from '@/store'
import * as icons from '@ant-design/icons-vue';
import { h } from 'vue'
import { listToTree } from '@/utils/util'
import request from '@/utils/axios'
import { displayName, setCompanyName } from '@/auth/branding'
import { navItems, openKeysFor } from './navMenu.js'
import ChatNavLabel from '@/modules/chat/ChatNavLabel.vue'
import { chatApi } from '@/modules/chat/api.js'
import { chatUnread, setChatUnread } from '@/modules/chat/unread.js'
import { disablePush, syncPush } from '@/modules/chat/push.js'

const router = useRouter();
const route = useRoute();
const mobileMenuOpen = ref(false);

const menuState = reactive({
  collapsed: false,
  openKeys: [],
  selectedKeys: [route.path],
  menus: []
})

const dropDownClick: MenuProps["onClick"] = async ({ key }) => {
  if (key == 1) {
    router.push('/profile')
  } else if (key == 3) {
    router.push('/company-profile')
  } else {
    // 退出后这台设备不再收到该账号的新消息通知
    await Promise.race([disablePush({ optOut: false }), new Promise(resolve => setTimeout(resolve, 2000))]).catch(() => {})
    setChatUnread(0)
    const marker = storage.get('Refresh-Token')
    if (marker?.startsWith('device.')) await logoutDevice(marker)
    storage.endSession();
    store.dispatch('clearUserInfo').then(() => {
      router.push('/login');
    })
  }
};

const handleClick: MenuProps['onClick'] = (menuInfo: any) => {
  mobileMenuOpen.value = false;
  menuState.openKeys = openKeysFor(menuState.menus, menuInfo.key) || []
  router.push(menuInfo.key)
}

watch(() => route.path, (newPath) => {
  const found = openKeysFor(menuState.menus, newPath)
  menuState.selectedKeys = found ? [newPath] : [];
  menuState.openKeys = found ? [...new Set([...menuState.openKeys, ...found])] : []
})

const iconOf = (name: string) => icons[name] ? () => h(icons[name]) : undefined

onMounted(() => {
  request.get('/api/system/auth/config', { silent: true })
    .then(response => setCompanyName(response.data.data.company_name)).catch(() => {})
  const menuTree = listToTree(store.state.user.routeList);
  menuState.menus = [
    { key: '/chat', title: '员工聊天', label: h(ChatNavLabel), icon: () => h(icons.MessageOutlined) },
    ...navItems(menuTree, { icon: iconOf })
  ];
  menuState.openKeys = openKeysFor(menuState.menus, route.path) || []
  refreshUnread()
  unreadTimer = setInterval(refreshUnread, 15000)
  document.addEventListener('visibilitychange', refreshUnread)
  navigator.serviceWorker?.addEventListener('message', onWorkerMessage)
  syncPush()
})

// 聊天页自己按会话列表更新未读数，其他页面每 15 秒和回到前台时查询一次总数。
let unreadTimer
function refreshUnread() {
  if (route.path === '/chat' || document.visibilityState === 'hidden') return
  chatApi.unread().then(result => setChatUnread(result.total)).catch(() => {})
}

// 点新消息通知时，已打开的 App 跳到对应会话
function onWorkerMessage(event: MessageEvent) {
  if (event.data?.type !== 'open-url') return
  const url = new URL(event.data.url, window.location.origin)
  if (url.origin === window.location.origin) router.push(url.pathname + url.search)
}

onBeforeUnmount(() => {
  clearInterval(unreadTimer)
  document.removeEventListener('visibilitychange', refreshUnread)
  navigator.serviceWorker?.removeEventListener('message', onWorkerMessage)
})
</script>

<style lang="scss" scoped>
.page-content { padding: 0 24px; min-width: 0; }
.mobile-menu, .mobile-chat { display: none; }
@media (max-width: 760px) {
  .mobile-menu { display: inline-flex; align-items: center; }
  .mobile-chat { display: inline-flex; align-items: center; flex-shrink: 0; margin-right: 6px; padding-inline: 8px; }
  .mobile-chat-icon { font-size: 20px; color: rgba(0, 0, 0, 0.65); }
  #erp-nav { display: none; }
  #erp-nav.mobile-open { display: block; position: absolute; z-index: 10; max-height: 65dvh; overflow-y: auto; box-shadow: 0 6px 16px #0002; }
  .page-content { padding: 0 12px env(safe-area-inset-bottom); }
  .left-header .logo-btn { width: auto; }
  .left-header .logo-btn h1 { font-size: 16px; }
  .header .right-header { min-width: 0; margin-right: 8px; }
  .right-header .ant-dropdown-link { display: flex; align-items: center; min-width: 0; }
  .right-header .ant-avatar { flex-shrink: 0; }
  .right-header .ant-dropdown-link > span:last-child { overflow: hidden; white-space: nowrap; text-overflow: ellipsis; }
}
.left-header {
  display: flex;
  align-items: center;
  height: 100%;
  padding-left: 10px;
}

.right-header {
  display: flex;
  align-items: center;
  margin-right: 20px;
}

.ant-dropdown-trigger {
  height: 50px;
  line-height: 50px;
}

.ant-dropdown-trigger:hover {
  border-radius: 10px;
  background-color: rgba(0, 0, 0, 0.03);
}

.ant-dropdown-link {
  color: rgba(0, 0, 0, 0.65);
}

.logo-btn {
  display: flex;
  align-items: center;
  width: 300px;
}

.header {
  background: rgba(255, 255, 255, 0.6);
}

.ant-btn-link {
  color: rgba(0, 0, 0, 0.65);
}

.ant-btn-link:hover {
  color: rgba(0, 0, 0, 0.65);
}

.ant-layout-header {
  padding-inline: 0;
}
.ant-layout-sider-children .ant-menu-light {
  color: rgba(0, 0, 0, 0.65);
}
:deep(.ant-layout-sider-children .ant-menu-light .ant-menu-item-selected) {
  color: rgba(0, 0, 0, 0.95);
  background-color: rgba(0, 0, 0, 0.04);
}
:deep(.ant-layout-sider-children .ant-menu-light .ant-menu-submenu-selected >.ant-menu-submenu-title) {
  color: rgba(0, 0, 0, 0.95);
}
:deep(.ant-layout-sider-children .ant-menu-light:not(.ant-menu-horizontal) .ant-menu-item:not(.ant-menu-item-selected):active) {
  background-color: rgba(0, 0, 0, 0.15);
}
:deep(.ant-layout-sider-children .ant-menu-light:not(.ant-menu-horizontal) .ant-menu-submenu-title:active) {
  background-color: rgba(0, 0, 0, 0.15);
}
</style>
