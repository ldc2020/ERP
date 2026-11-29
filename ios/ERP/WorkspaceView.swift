import SwiftUI
import WebKit

struct WorkspaceView: View {
    let startURL: URL
    @State private var failure: String?
    @State private var attempt = 0

    var body: some View {
        ZStack {
            WorkspaceBrowser(startURL: startURL, failure: $failure)
                .id(attempt)
            if let failure {
                VStack(spacing: 16) {
                    Text("工作台加载失败").font(.headline)
                    Text(failure).multilineTextAlignment(.center)
                    Button("重新连接") {
                        self.failure = nil
                        attempt += 1
                    }
                }
                .padding()
                .frame(maxWidth: .infinity, maxHeight: .infinity)
                .background(.background)
            }
        }
    }
}

private struct WorkspaceBrowser: UIViewRepresentable {
    let startURL: URL
    @Binding var failure: String?

    func makeCoordinator() -> Coordinator {
        Coordinator(origin: startURL, failure: $failure)
    }

    func makeUIView(context: Context) -> WKWebView {
        let view = WKWebView()
        view.navigationDelegate = context.coordinator
        view.allowsBackForwardNavigationGestures = true
        view.load(URLRequest(url: startURL))
        return view
    }

    func updateUIView(_ view: WKWebView, context: Context) {}

    @MainActor
    final class Coordinator: NSObject, WKNavigationDelegate {
        let origin: URL
        @Binding var failure: String?

        init(origin: URL, failure: Binding<String?>) {
            self.origin = origin
            self._failure = failure
        }

        func webView(_ webView: WKWebView, decidePolicyFor action: WKNavigationAction,
                     decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
            guard let url = action.request.url else { decisionHandler(.cancel); return }
            let sameOrigin = url.scheme == origin.scheme && url.host == origin.host && url.port == origin.port
            if sameOrigin && action.targetFrame != nil {
                decisionHandler(.allow)
                return
            }
            decisionHandler(.cancel)
            if action.navigationType == .linkActivated && ["https", "http"].contains(url.scheme ?? "") {
                UIApplication.shared.open(url)
            }
        }

        func webView(_ webView: WKWebView, didFailProvisionalNavigation navigation: WKNavigation!,
                     withError error: Error) {
            if (error as NSError).code != NSURLErrorCancelled { failure = error.localizedDescription }
        }

        func webView(_ webView: WKWebView, didFail navigation: WKNavigation!, withError error: Error) {
            if (error as NSError).code != NSURLErrorCancelled { failure = error.localizedDescription }
        }

        func webViewWebContentProcessDidTerminate(_ webView: WKWebView) {
            failure = "页面已关闭，请重新连接。"
        }
    }
}
