# ERP 模块与目录

| 职责 | 前端入口及实现 | 后端入口及实现 |
| --- | --- | --- |
| 工作台、个人待办、任务分配 | `web/src/views/dashboard/workplace.vue` 组合 `web/src/modules/workplace/` 中的组件 | `backend/app/modules/workplace/` 中的 router、tasks、assignments 和 models |
| 员工聊天、联系人、消息同步 | `web/src/modules/chat/` 中的 ChatPage、useChat 和 api | `backend/app/modules/chat/` 中的 router、service、schemas 和 models |
| 登录、账号、角色、菜单及组织架构 | `web/src/views/system/`、`web/src/api/`；会话存储在 `web/src/auth/`，用户状态在 `web/src/store/` | `backend/app/{api,services,crud,schemas}/system/` 和 `backend/app/models/` |
| 个人中心与公司资料 | `web/src/views/current/` | `backend/app/api/system/user.py`、`company.py` |
| 页面框架和导航 | `web/src/layouts/`、`web/src/router/`、`web/src/components/` | 数据库菜单配置来自 `backend/app/scripts/initialize/data/` |
| iPhone 原生客户端 | `ios/ERP.xcodeproj/` 管理构建目标；`ios/ERP/` 包含 SwiftUI 应用入口、WebKit 容器和图标；`ios/Config/` 管理应用配置 | 通过同源 ERP 页面复用登录、权限和业务 API |

## 新功能放在哪里

- 工作台卡片放在 `modules/workplace/`，聊天交互放在 `modules/chat/`。独立业务增长到需要自己的页面和接口时，在前后端各自的 `modules/<业务名>/` 建立对应模块。
- 前端请求沿用 `web/src/utils/axios.js`，后端路由在 `backend/app/api/__init__.py` 注册。数据库表由初始化流程纳入建表清单。入口 `web/src/main.js` 和 `backend/main.py` 负责启动。
- 后端回归用例放在 `backend/tests/`；前端跨模块用例放在 `web/tests/`，聊天状态测试与实现相邻。部署入口在根目录的 Compose 文件与 `scripts/`，设计和部署说明在 `docs/`。

## 调整已有目录时

菜单的 `component_path` 会由路由生成器解析为 `web/src/views/` 中的真实文件。若以后抽取页面逻辑，先保留原路径的入口组件，再通过它引入业务模块。变更前后检查直接访问、刷新、旧账号角色菜单、API 路径，以及数据库初始化对旧实例的兼容性。
