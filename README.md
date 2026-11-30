# ERP 管理底座

每家客户部署一套应用、PostgreSQL 和 Redis。仓库基于
[fastapi-vue-admin 86d2479](https://github.com/SenQi-666/fastapi-vue-admin/tree/86d247981b43ef89c139c2e913a0e6f6f678e212)，
保留 [MIT 许可和版权声明](LICENSE)。

员工聊天支持在 HTTP 部署中添加联系人并发送文字消息，失败重试复用原消息编号。

项目模块入口、依赖关系及新增功能的目录约定见 [模块与目录](docs/module-map.md)。

iPhone 主屏幕版：在 Safari 打开工作台，选择「分享 → 添加到主屏幕」，开启「作为网页 App 打开」并添加。点「ERP 工作台」图标后用原账号登录。日常使用需要联网，页面重新加载时获取已部署的更新。
默认勾选「记住此设备 180 天」。自密码登录起计时，关闭重开后自动恢复；退出登录立即撤销该设备会话。设备按浏览器或主屏幕 App 的站点存储区区分，清除站点数据后需重新登录。旧会话在下一次密码登录时可启用此功能。
手机版按设备宽度以一倍比例显示。用户、角色、岗位、菜单和操作日志在窄屏按记录展示，标题下纵向列出字段，操作放在记录底部。用户与日志的次要字段可点「查看」读取；电脑端保留原有表格。
前端镜像预压缩带内容哈希的 JS 和 CSS；支持 gzip 的浏览器可以下载压缩版本并长期缓存，入口 HTML 每次重新验证版本。
手机记录卡的标题、字段和操作统一左对齐。岗位、角色和菜单的列表省略排序值，编辑页仍可调整显示顺序。

iPhone 原生客户端位于 [ios](ios/README.md)，使用 SwiftUI 和 WKWebView 加载 ERP。手机导航沿用已授权菜单，登录、聊天和任务数据由现有服务提供。
WebKit 环境缺少音频接口时，聊天页使用文字会话视图，继续复用原联系人和消息接口。

## 工作台任务分配

员工首次登录时，前端按角色授权加载目录和页面；按钮权限与重复的菜单授权均不参与路由注册。
从工作台链接进入登录页时，登录成功后会返回工作台。网页入口在刷新时重新验证版本；镜像构建时为公开静态资源设置读取权限。

在「员工服务台 → 任务分配」选择「分配任务」，按姓名或账号搜索负责人，可填写截止日期。
负责人在「分配给我」更新任务状态，发起人在「我发出的」刷新查看进度。
任务仅对这两人可见。升级运行后端初始化流程时自动创建任务分配表，个人待办继续独立保存。

## 运行依赖

Docker Engine 与 Docker Compose v2。应用镜像使用 Python 3.12、Node.js 22 和 Nginx，
数据服务使用 PostgreSQL 16 和 Redis 7。前端依赖由 `web/package-lock.json` 锁定，
后端依赖位于 `backend/requirements.txt`。

## 新客户部署

将下例中的 `baini` 替换为该客户唯一的 Compose 项目名。为每个项目创建独立配置目录，
以便分别管理凭据和备份。以下命令在仓库根目录执行。

```sh
mkdir -p .deploy/baini
chmod 700 .deploy/baini
umask 077
cp .env.example .deploy/baini/.env
```

编辑 `.deploy/baini/.env`，为 `ERP_DB_PASSWORD` 和 `ERP_SECRET_KEY` 分别生成独立值，
例如分别运行一次 `openssl rand -hex 32`。数据库密码使用十六进制字符。
同一主机上第二套部署应另选 `ERP_PORT`，例如 `5181`。默认地址仅对本机开放，
对外访问时可在宿主机反向代理上配置 HTTPS。

先构建镜像，使用管理员凭据初始化空数据库，再启动服务。
初始密码至少需 12 个字符，上限为 72 个 UTF-8 字节。以下命令在 POSIX shell 中读取口令。

```sh
erp() {
  docker compose -p baini --env-file .deploy/baini/.env "$@"
}

erp build
printf '初始管理员密码: '
stty -echo
read -r ADMIN_PASSWORD
stty echo
printf '\n'
export ADMIN_PASSWORD
if erp run --rm -e ADMIN_USERNAME=admin -e ADMIN_PASSWORD backend python main.py init; then
  unset ADMIN_PASSWORD
  erp up -d
else
  unset ADMIN_PASSWORD
fi
```

打开 [ERP 登录页](http://127.0.0.1:5180)，用初始化时指定的管理员账号和密码登录。
可通过 [API 文档](http://127.0.0.1:5180/docs) 核对本实例的接口。
用 `erp ps` 查看状态，用 `erp logs backend` 检查启动日志。
关闭应用时用 `erp down`，数据库保存在项目专属的命名卷中。

第二家客户使用另一组项目名、配置目录、端口及独立凭据执行同样的流程。
Compose 项目名决定独立网络与数据卷，避免在不同部署间复用项目名。
升级前先备份各实例的 PostgreSQL 数据。数据库初始化用于新实例。

## 腾讯云服务器部署与升级

在本机仓库根目录执行一条命令，即可把源码上传到服务器并完成部署或升级。
服务器需为 Ubuntu，登录账号可免密 `sudo`；建议先在 `~/.ssh/config` 中为服务器配置密钥登录的别名，例如 `erp-server`。

```sh
scripts/deploy-tencent.sh erp-server   # macOS / Linux：上传当前提交（HEAD），未提交的改动不包含在内
scripts/deploy-tencent.ps1             # Windows PowerShell：上传工作区中的文件
```

macOS / Linux 脚本的参数依次为 SSH 目标、网页端口（默认 `80`）、Compose 项目名（默认 `tencent-erp`）和公网地址；
PowerShell 脚本对应 `-SshUser`、`-ServerAddress`、`-WebPort`、`-ProjectName`。
源码解压到服务器的 `~/erp-releases/<发布名>`，再由 `scripts/deploy-server.sh` 完成：

1. 首次部署时在 `~/.config/erp/<项目名>/.env` 生成数据库密码和签名密钥，之后每次升级沿用；
2. 构建镜像（旧版本在构建期间继续服务）；
3. 用 `pg_dump` 备份数据库到 `~/.config/erp/<项目名>/backups/`；
4. 执行 `python main.py init` 安装或升级模块；首次部署生成的管理员初始密码保存在同一配置目录的 `admin-password`；
5. 重启后端与前端并等待健康检查，访问首页和接口自检，记录当前发布目录到 `current-release`。

`compose.server.yaml` 叠加重启策略、日志轮转与健康检查，并让构建走腾讯云内网镜像
（基础镜像、PyPI、npm），这些地址只在腾讯云服务器内可访问。部署到其他云厂商时替换其中的构建参数；
本机直接用 `compose.yaml` 构建时仍使用官方源。

回退时用上一个发布目录重新执行 `bash ~/erp-releases/<上一个发布名>/scripts/deploy-server.sh <项目名> <端口>`。
新版本已执行的数据库升级（新表、新菜单）不会自动撤销；跨越模块安装的回退应先从部署前的备份恢复数据库。

## 业务模块与升级

标准业务模块按部署配置中的 `ERP_MODULES` 启用，默认 `basedata,inventory,purchase`：

| 模块 | 内容 | 依赖 |
| --- | --- | --- |
| `basedata` 基础资料 | 商品、计量单位、往来单位（客户与供应商）、仓库 | — |
| `inventory` 库存 | 分仓结存、库存流水、期初库存 | basedata |
| `purchase` 采购 | 采购收货单：采购员录草稿，仓管核对后确认入库，已确认单整单冲销 | basedata、inventory |

账号、聊天和工作台始终启用。依赖缺失或模块名写错时，初始化和后端启动都会报错，不会改动数据库。
停用模块后其菜单和接口不再提供，数据表与历史单据保留，重新启用即可查询。

新实例和已有实例都通过 `python main.py init` 完成安装或升级：建立新表、执行未完成的迁移、补齐新模块的菜单与权限。
已有账号、角色和管理员调整过的菜单保持不变，被管理员删除的模块菜单不会重建。升级已有实例前先备份数据库：

```sh
erp build
erp run --rm backend python main.py init
erp up -d
```

首次安装业务模块时会各创建一次三个预置岗位，之后由管理员在「角色管理」中维护。以后升级新增的权限需要管理员手动分配。

| 岗位 | 可以做什么 |
| --- | --- |
| 采购员 | 录入收货单并填写采购价格，查看库存结存 |
| 仓管员 | 核对实物后确认收货，维护期初库存，查看结存与流水；看不到采购价格 |
| 业务负责人 | 查看全部采购与库存数据，冲销已确认的错误单据 |

数量保留三位小数，单价四位小数，行金额四舍五入到分。收货单确认前每行都要有单价；同一张单重复确认或并发确认只入库一次。
商品产生库存流水后基础单位锁定，已被单据引用的资料只能停用。从旧账切换时，先在「库存 → 期初库存」按仓库登记切换日的库存，同一仓库的同一商品只能结转一次。

## 客户专属模块

客户实例保有独立应用配置和数据库。新增业务能力时，在后端 `app/modules/<模块>/` 写 `manifest.py`，
声明稳定标识、依赖、路由、数据表、菜单与迁移版本，并登记到 `app/modules/registry.py`；
前端页面放在 `web/src/modules/<模块>/pages/`，菜单组件路径写作 `modules/<模块>/pages/<页面>`。
共同账号、角色和审计逻辑留在核心模块中。登录页与顶栏显示「公司资料」中的公司名称。

## 员工服务台

登录后，从「仪表盘 → 工作台」进入服务台。管理员可在角色菜单中授予工作台访问权限。
员工可以添加、完成、重新打开和删除自己的待办，跨设备登录同一账号即可继续处理。
服务目录支持按名称搜索，汇总个人中心、聊天、公司资料和当前账号可见的业务页面。
公司联系信息卡片展示本实例维护的电话与地址。

升级已有实例时，先备份数据库并构建新镜像，再执行
`erp run --rm backend python main.py init` 创建个人待办表，然后执行 `erp up -d`。
初始化会保留已有账号及业务记录。

工作台页面负责组合卡片，通用卡片位于 `web/src/modules/workplace`，待办接口与模型位于
`backend/app/modules/workplace`。企业专属页面可按现有菜单机制注册并分配角色，
可见页面会自动加入服务目录。需要直接展示业务摘要时，可在客户模块中实现卡片并在工作台页面引入。
菜单创建、更新接口在成功响应中返回菜单 ID，可用于后续详情查询和编辑。
请求事务在响应发送前提交，后续请求可立即读到已确认的变更，包括账号停用和权限调整。

## 员工聊天

聊天界面复用 [vue-advanced-chat 2.1.2](https://github.com/advanced-chat/advanced-chat-components/tree/v2)，
随前端分发的许可位于 `web/public/licenses/vue-advanced-chat.txt`。

后端模块位于 `backend/app/modules/chat`，前端模块位于 `web/src/modules/chat`。
登录标签页隔离由 `web/src/auth/storage.js` 统一处理。聊天沿用本实例的员工账号和数据库。
新库与已有数据库都需运行 `python main.py init` 创建聊天表，已有账号与资料会保留。

登录后打开“聊天”，按账号或姓名搜索启用的员工，点击添加即可建立双方可见的联系人会话。
普通新标签页可恢复设备记住的账号。聊天页「打开第二个登录页」用于独立的临时账号，仅在该标签页内保存登录状态。
消息保存到 PostgreSQL，每两秒同步新消息，发送失败后可使用同一消息标识重试。

`chat_demo` 是本机验收时通过账号管理接口创建的普通员工。
其凭据只保存在本机忽略目录 `.deploy/local-preview`，新客户初始化时由管理员创建员工。

## 登录验证码开关

验证码默认关闭。后端环境变量 `CAPTCHA_ENABLE=false` 关闭验证码，
设为 `true` 后开启。Docker Compose 从部署配置文件读取该变量，修改后重新创建后端容器。
前端从登录配置接口读取同一开关，关闭时隐藏验证码输入框并停止获取验证码。

PostgreSQL 16 初始化时，ORM 会为用户表名 `system_user` 加上 SQL 标识符引号，以兼容该版本的保留关键字。
