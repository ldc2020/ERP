# ERP iPhone 客户端

使用 Xcode 27 打开 `ERP.xcodeproj`，选择 ERP 目标。最低系统版本为 iOS 17，目标设备为 iPhone。应用使用 SwiftUI 场景生命周期和 WKWebView。首次启动会加载 ERP 登录页，菜单由服务器按账号返回。页面需要连接服务器。

## 构建与分发

1. 在 macOS 的 Xcode 27 中选择已安装的 iOS 27 模拟器，运行 ERP。打开登录、工作台和聊天，检查键盘弹出、横竖屏、返回手势和断网重试。
2. 在 Signing & Capabilities 中选择自己的 Team，将示例 Bundle Identifier 改为已注册的标识。每次上传前递增 Build。
3. 选择 Any iOS Device，执行 Product → Archive。在 Organizer 选择 Distribute App → App Store Connect，上传后在 TestFlight 选择构建和测试组。导出供指定设备安装的 IPA 时选择对应的调试或 Ad Hoc 分发方式，使用包含目标设备的描述文件。

服务入口在 `Config/Info.plist` 的 `ERPStartURL`。当前服务器使用 HTTP，因此仅为该服务器 IP 配置了 ATS 例外。切换到生产 HTTPS 地址时同步删除这条例外。登录凭据和 Apple 签名资料均在运行或分发时提供。
