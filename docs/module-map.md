# ERP 模块与目录

| 职责 | 前端入口及实现 | 后端入口及实现 |
| --- | --- | --- |
| 工作台、个人待办、任务分配 | `web/src/views/dashboard/workplace.vue` 组合 `web/src/modules/workplace/` 中的组件 | `backend/app/modules/workplace/` 中的 router、tasks、assignments 和 models |
| 模块清单、启用校验与升级安装 | 路由生成器 `web/src/router/generateRouter.js` 解析 `modules/` 开头的组件路径 | `backend/app/modules/registry.py`、各模块 `manifest.py`、预置岗位 `presets.py` |
| 基础资料：商品、计量单位、往来单位、仓库 | `web/src/modules/basedata/`（页面在 `pages/`，共用维护组件 `MasterDataPage.vue`） | `backend/app/modules/basedata/` |
| 库存：结存、流水、期初库存 | `web/src/modules/inventory/` | `backend/app/modules/inventory/`，所有库存变动经 `service.apply_movements` |
| 采购收货单 | `web/src/modules/purchase/`，工作台卡片 `PendingReceipts.vue` | `backend/app/modules/purchase/`，建单与确认在 `service.py`，供智能进货复用 |
| 智能进货：照片识别、资料匹配、核对生成收货单 | `web/src/modules/intake/`（核对页 `components/ReviewPanel.vue`，必填规则 `validation.js`） | `backend/app/modules/intake/`：`vision.py` 调用模型，`schema.py` 解析结果，`matching.py` 对照资料，`validation.py` 必填规则，`service.py` 生成单据 |
| 进销存板块的导航归组 | `web/src/layouts/navMenu.js` 把目录下的目录显示为分组标题 | 「进销存」目录由 `basedata` 清单声明，其他模块用 `parent="basedata:section"` 挂在下面；`app/modules/menus.py` 负责升级时归组 |
| 员工聊天：单聊、群聊、未读、@、群机器人、新消息通知 | `web/src/modules/chat/`：ChatPage 组合 `components/` 中的会话列表、消息流、输入区、群设置和机器人面板，`useChat.js` 负责同步，`unread.js` 提供导航、顶栏与 App 图标角标，`push.js` 管理本设备的通知订阅；Service Worker 在 `web/public/sw.js` | `backend/app/modules/chat/`：`service.py` 会话与消息，`bots.py` 机器人推送与外呼，`push.py` 新消息的 Web Push 推送，`migrations.py` 从第一版升级 |
| 服务器主动发出的请求（机器人外呼、识别服务、新消息推送） | — | `backend/app/core/outbound.py`，外呼地址的内网与元数据地址防护 |
| 登录、账号、角色、菜单及组织架构 | `web/src/views/system/`、`web/src/api/`；会话存储在 `web/src/auth/`，用户状态在 `web/src/store/` | `backend/app/{api,services,crud,schemas}/system/` 和 `backend/app/models/` |
| 个人中心与公司资料 | `web/src/views/current/` | `backend/app/api/system/user.py`、`company.py` |
| 页面框架和导航 | `web/src/layouts/`、`web/src/router/`、`web/src/components/` | 数据库菜单配置来自 `backend/app/scripts/initialize/data/` |
| iPhone 原生客户端 | `ios/ERP.xcodeproj/` 管理构建目标；`ios/ERP/` 包含 SwiftUI 应用入口、WebKit 容器和图标；`ios/Config/` 管理应用配置 | 通过同源 ERP 页面复用登录、权限和业务 API |

## 新功能放在哪里

- 工作台卡片放在 `modules/workplace/`，聊天交互放在 `modules/chat/`。独立业务增长到需要自己的页面和接口时，在前后端各自的 `modules/<业务名>/` 建立对应模块。
- 前端请求沿用 `web/src/utils/axios.js`。后端模块在 `manifest.py` 中声明路由、数据表、菜单和迁移，登记到 `backend/app/modules/registry.py` 后由初始化流程建表和补齐菜单。按钮显示用 `web/src/auth/permissions.js`，接口仍由后端校验。入口 `web/src/main.js` 和 `backend/main.py` 负责启动。
- 后端回归用例放在 `backend/tests/`；前端跨模块用例放在 `web/tests/`，聊天状态测试与实现相邻。部署入口在根目录的 Compose 文件与 `scripts/`，设计和部署说明在 `docs/`。

## 调整已有目录时

菜单的 `component_path` 会由路由生成器解析为 `web/src/views/` 中的真实文件。若以后抽取页面逻辑，先保留原路径的入口组件，再通过它引入业务模块。变更前后检查直接访问、刷新、旧账号角色菜单、API 路径，以及数据库初始化对旧实例的兼容性。
