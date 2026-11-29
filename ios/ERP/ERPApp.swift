import SwiftUI

@main
struct ERPApp: App {
    var body: some Scene {
        WindowGroup {
            if let value = Bundle.main.object(forInfoDictionaryKey: "ERPStartURL") as? String,
               let url = URL(string: value), url.host != nil,
               ["http", "https"].contains(url.scheme ?? "") {
                WorkspaceView(startURL: url)
            } else {
                ContentUnavailableView("ERP 地址无效", systemImage: "network.slash")
            }
        }
    }
}
