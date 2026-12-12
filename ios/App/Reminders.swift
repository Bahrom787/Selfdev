import CryptoKit
import Foundation
import UserNotifications

struct TaskReminder: Decodable {
    let text: String
    let date: String
    let reminder: String?
    let done: Bool?
}

struct SelfDevRecords: Decodable {
    let sleep: [SleepRecord]
    let water: [WaterRecord]
    let alarms: [AlarmRecord]
    let schedule: [TaskReminder]

    var snapshot: WidgetSnapshot {
        let today = WidgetSnapshot.dayKey(Date())
        return WidgetSnapshot(
            sleep: sleep.max(by: { $0.date < $1.date }),
            water: water.filter { $0.date == today }, alarms: alarms
        )
    }
}

@MainActor
final class Reminders {
    let center = UNUserNotificationCenter.current()

    func permission() async -> String {
        switch await center.notificationSettings().authorizationStatus {
        case .authorized, .provisional, .ephemeral: "granted"
        case .denied: "denied"
        case .notDetermined: "default"
        @unknown default: "denied"
        }
    }

    func requestPermission() async throws {
        if await permission() == "default" {
            _ = try await center.requestAuthorization(options: [.alert, .sound])
        }
    }

    func synchronize(_ records: SelfDevRecords) async throws {
        guard await permission() == "granted", !Task.isCancelled else { return }
        let now = Date()
        let alarms = Set(records.alarms).compactMap { alarm in
            alarm.clock.map { clock in
                request(
                    title: "Будильник SelfDev", body: alarm.label ?? "Пора вставать",
                    route: "alarms", components: clock, repeats: true
                )
            }
        }
        let tasks = records.schedule.compactMap { task -> UNNotificationRequest? in
            guard task.done != true, let reminder = task.reminder,
                  var parts = AlarmRecord(time: reminder, label: nil).clock else { return nil }
            let date = task.date.split(separator: "-").compactMap { Int($0) }
            guard date.count == 3 else { return nil }
            parts.calendar = Calendar(identifier: .gregorian)
            parts.year = date[0]; parts.month = date[1]; parts.day = date[2]
            return request(title: "Задача SelfDev", body: task.text, route: "tasks", components: parts, repeats: false)
        }
        let ordered = (alarms + tasks).compactMap { item -> (UNNotificationRequest, Date)? in
            guard let date = (item.trigger as? UNCalendarNotificationTrigger)?.nextTriggerDate(), date > now
            else { return nil }
            return (item, date)
        }.sorted {
            if $0.1 == $1.1 { return $0.0.identifier < $1.0.identifier }
            return $0.1 < $1.1
        }
        var scheduledIDs = Set<String>()
        let desired = ordered.compactMap { item in
            scheduledIDs.insert(item.0.identifier).inserted ? item.0 : nil
        }.prefix(60)
        let wanted = Set(desired.map(\.identifier))
        let pending = await center.pendingNotificationRequests()
        guard !Task.isCancelled else { return }
        let current = Set(pending.map(\.identifier))
        let obsolete = current.subtracting(wanted).filter {
            $0.hasPrefix("selfdev:")
        }
        center.removePendingNotificationRequests(withIdentifiers: Array(obsolete))
        for item in desired where !current.contains(item.identifier) {
            try Task.checkCancellation()
            try await center.add(item)
        }
    }

    private func request(
        title: String, body: String, route: String, components: DateComponents, repeats: Bool
    ) -> UNNotificationRequest {
        let parts = [route, title, body, String(describing: components)]
        let signature = (try? JSONEncoder().encode(parts)) ?? Data()
        let fingerprint = SHA256.hash(data: signature).prefix(16).map { String(format: "%02x", $0) }.joined()
        let content = UNMutableNotificationContent()
        content.title = title
        content.body = body
        content.sound = .default
        content.userInfo = ["route": route]
        return UNNotificationRequest(
            identifier: "selfdev:\(fingerprint)", content: content,
            trigger: UNCalendarNotificationTrigger(dateMatching: components, repeats: repeats)
        )
    }
}
