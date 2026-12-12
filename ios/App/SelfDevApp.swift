import SwiftUI
import UIKit
import UserNotifications

struct Route: Equatable {
    let page: String
    private let requestID = UUID()
}

@MainActor
final class AppDelegate: NSObject, UIApplicationDelegate, UNUserNotificationCenterDelegate, ObservableObject {
    @Published private(set) var destination: Route?

    func application(_ application: UIApplication, didFinishLaunchingWithOptions options:
        [UIApplication.LaunchOptionsKey: Any]? = nil) -> Bool {
        UNUserNotificationCenter.current().delegate = self
        return true
    }

    func open(_ page: String?) {
        guard let page, ["home", "sleep", "water", "alarms", "tasks"].contains(page) else { return }
        destination = Route(page: page)
    }

    nonisolated func userNotificationCenter(_ center: UNUserNotificationCenter,
        willPresent notification: UNNotification,
        withCompletionHandler completion: @escaping (UNNotificationPresentationOptions) -> Void) {
        completion([.banner, .sound])
    }

    nonisolated func userNotificationCenter(_ center: UNUserNotificationCenter,
        didReceive response: UNNotificationResponse, withCompletionHandler completion: @escaping () -> Void) {
        let page = response.notification.request.content.userInfo["route"] as? String
        Task { @MainActor in self.open(page) }
        completion()
    }
}

@main
struct SelfDevApp: App {
    @UIApplicationDelegateAdaptor(AppDelegate.self) private var delegate

    var body: some Scene {
        WindowGroup {
            WebContainer(destination: delegate.destination)
                .onOpenURL { url in
                    if url.scheme == "selfdevapp" { delegate.open(url.host) }
                }
        }
    }
}
