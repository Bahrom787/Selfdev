import SwiftUI
import UIKit
import WebKit
import WidgetKit

struct WebContainer: UIViewRepresentable {
    let destination: Route?

    func makeCoordinator() -> Coordinator { Coordinator() }

    func makeUIView(context: Context) -> WKWebView {
        let coordinator = context.coordinator
        coordinator.destination = destination
        let config = WKWebViewConfiguration()
        let content = config.userContentController
        content.add(coordinator, name: "selfdev")
        content.addUserScript(WKUserScript(source: coordinator.bootstrap(),
            injectionTime: .atDocumentStart, forMainFrameOnly: true))
        let web = WKWebView(frame: .zero, configuration: config)
        web.navigationDelegate = coordinator
        web.uiDelegate = coordinator
        coordinator.web = web
        if let index = coordinator.index {
            web.loadFileURL(index, allowingReadAccessTo: index.deletingLastPathComponent())
        } else {
            web.loadHTMLString("<p>Файлы SelfDev не вошли в сборку приложения.</p>", baseURL: nil)
        }
        return web
    }

    func updateUIView(_ web: WKWebView, context: Context) {
        if context.coordinator.destination != destination {
            context.coordinator.destination = destination
            context.coordinator.openDestination()
        }
    }

    static func dismantleUIView(_ web: WKWebView, coordinator: Coordinator) {
        web.configuration.userContentController.removeScriptMessageHandler(forName: "selfdev")
        coordinator.removeObservers()
    }

    @MainActor
    final class Coordinator: NSObject, WKScriptMessageHandler, WKNavigationDelegate, WKUIDelegate {
        weak var web: WKWebView?
        let index = Bundle.main.url(forResource: "index", withExtension: "html", subdirectory: "web")
        private let reminders = Reminders()
        private let file: URL
        private var values: [String: String]
        private var syncTask: Task<Void, Never>?
        private var observer: NSObjectProtocol?
        private var ready = false
        private var lastPermission: String?
        var destination: Route?

        override init() {
            let stateFile = URL.applicationSupportDirectory
                .appendingPathComponent("SelfDev", isDirectory: true).appendingPathComponent("web-state.json")
            file = stateFile
            if let data = try? Data(contentsOf: stateFile),
               let decoded = try? JSONDecoder().decode([String: String].self, from: data) {
                values = decoded
            } else {
                values = [:]
            }
            super.init()
            observer = NotificationCenter.default.addObserver(forName: UIApplication.didBecomeActiveNotification,
                object: nil, queue: .main) { [weak self] _ in
                Task { @MainActor in self?.sync() }
            }
        }

        func removeObservers() {
            if let observer { NotificationCenter.default.removeObserver(observer) }
            syncTask?.cancel()
        }

        func bootstrap() -> String {
            func wrap(_ data: Data?) -> String { data?.base64EncodedString() ?? "" }
            let saved = wrap(try? JSONEncoder().encode(values))
            let quotes = index.map { $0.deletingLastPathComponent().appendingPathComponent("quotes.json") }
                .flatMap { try? Data(contentsOf: $0) }
            return """
            (() => {
              const decode = text => JSON.parse(new TextDecoder().decode(Uint8Array.from(atob(text), c => c.charCodeAt(0))));
              const state = decode("\(saved)");
              const send = (action, fields = {}) => window.webkit.messageHandlers.selfdev.postMessage({action, ...fields});
              window.selfdevIOS = {
                getItem: key => Object.hasOwn(state, key) ? state[key] : null,
                setItem: (key, value) => { send("store", {key, value: String(value)}); state[key] = String(value); },
                quotes: () => decode("\(wrap(quotes))"),
                send
              };
            })();
            """
        }

        func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) {
            ready = true
            lastPermission = nil
            openDestination()
            sync()
        }

        func webView(_ webView: WKWebView, decidePolicyFor action: WKNavigationAction,
                     decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
            guard let url = action.request.url else { decisionHandler(.cancel); return }
            if isLocalPage(url) || (index == nil && url.absoluteString == "about:blank") {
                decisionHandler(.allow)
                return
            }
            if action.navigationType == .linkActivated, ["https", "http", "mailto"].contains(url.scheme ?? "") {
                UIApplication.shared.open(url)
            }
            decisionHandler(.cancel)
        }

        private func isLocalPage(_ url: URL) -> Bool {
            url.isFileURL && url.standardizedFileURL.path == index?.standardizedFileURL.path
        }

        func webView(_ webView: WKWebView, runJavaScriptConfirmPanelWithMessage message: String,
                     initiatedByFrame frame: WKFrameInfo, completionHandler: @escaping (Bool) -> Void) {
            guard let presenter = webView.window?.rootViewController else { completionHandler(false); return }
            let alert = UIAlertController(title: "SelfDev", message: message, preferredStyle: .alert)
            alert.addAction(UIAlertAction(title: "Отмена", style: .cancel) { _ in completionHandler(false) })
            alert.addAction(UIAlertAction(title: "Подтвердить", style: .default) { _ in completionHandler(true) })
            presenter.present(alert, animated: true)
        }

        func openDestination() {
            guard ready, let destination else { return }
            web?.evaluateJavaScript("location.hash = '#/\(destination.page)'")
        }

        func userContentController(_ controller: WKUserContentController, didReceive message: WKScriptMessage) {
            guard message.frameInfo.isMainFrame, let url = message.frameInfo.request.url, isLocalPage(url),
                  let body = message.body as? [String: Any], let action = body["action"] as? String else { return }
            switch action {
            case "store":
                guard let key = body["key"] as? String, let value = body["value"] as? String,
                      ["selfdev.data", "selfdev.backup", "selfdev.pomodoro.state"].contains(key)
                        || key.hasPrefix("selfdev.corrupt-") else { return }
                store(value, for: key)
            case "permission":
                Task {
                    do { try await reminders.requestPermission() }
                    catch { report("Не удалось запросить разрешение на уведомления.") }
                    sync()
                }
            case "notificationSettings":
                if let url = URL(string: UIApplication.openNotificationSettingsURLString) {
                    UIApplication.shared.open(url)
                }
            case "export":
                if let json = body["json"] as? String { exportBackup(json) }
            default: break
            }
        }

        private func store(_ value: String, for key: String) {
            var next = values
            next[key] = value
            do {
                try FileManager.default.createDirectory(at: file.deletingLastPathComponent(), withIntermediateDirectories: true)
                try JSONEncoder().encode(next).write(to: file, options: [.atomic, .completeFileProtectionUntilFirstUserAuthentication])
                values = next
                if key == "selfdev.data" { sync() }
            } catch {
                report("Не удалось записать данные на iPhone. Экспортируй резервную копию перед закрытием приложения.")
            }
        }

        private func sync() {
            guard ready else { return }
            let previous = syncTask
            previous?.cancel()
            syncTask = Task {
                await previous?.value
                guard !Task.isCancelled else { return }
                let permission = await reminders.permission()
                guard !Task.isCancelled else { return }
                if lastPermission != permission {
                    lastPermission = permission
                    web?.evaluateJavaScript("window.selfdevIOSNotificationStatus = '\(permission)'; window.dispatchEvent(new Event('selfdev:notification-status'));")
                }
                guard let records = values["selfdev.data"].flatMap({ try? JSONDecoder().decode(SelfDevRecords.self, from: Data($0.utf8)) })
                else { return }
                var snapshot = records.snapshot
                snapshot.canNotify = permission == "granted"
                if WidgetStore.update(snapshot) { WidgetCenter.shared.reloadAllTimelines() }
                do { try await reminders.synchronize(records) }
                catch is CancellationError { return }
                catch { report("Не удалось запланировать одно или несколько напоминаний.") }
            }
        }

        private func exportBackup(_ json: String) {
            guard let web, let presenter = web.window?.rootViewController else { return }
            let folder = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
            let backup = folder.appendingPathComponent("selfdev-backup-\(WidgetSnapshot.dayKey(Date())).json")
            do {
                try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
                try Data(json.utf8).write(to: backup, options: .atomic)
                let sheet = UIActivityViewController(activityItems: [backup], applicationActivities: nil)
                sheet.popoverPresentationController?.sourceView = web
                sheet.popoverPresentationController?.sourceRect = CGRect(x: web.bounds.midX, y: web.bounds.midY, width: 1, height: 1)
                sheet.completionWithItemsHandler = { _, _, _, _ in try? FileManager.default.removeItem(at: folder) }
                presenter.present(sheet, animated: true)
            } catch {
                report("Не удалось подготовить файл резервной копии.")
            }
        }

        private func report(_ text: String) {
            guard let encoded = try? JSONEncoder().encode(text),
                  let literal = String(data: encoded, encoding: .utf8) else { return }
            web?.evaluateJavaScript("toast(\(literal), false)")
        }
    }
}
