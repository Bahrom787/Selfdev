import Foundation

struct SleepRecord: Codable, Equatable {
    let date: String
    let hours: Double
    let quality: Int?
}

struct WaterRecord: Codable, Equatable {
    let date: String
    let glasses: Int
}

struct AlarmRecord: Codable, Equatable, Hashable {
    let time: String
    let label: String?

    var clock: DateComponents? {
        let parts = time.split(separator: ":")
        guard parts.count == 2, let hour = Int(parts[0]), let minute = Int(parts[1]),
              (0...23).contains(hour), (0...59).contains(minute) else { return nil }
        return DateComponents(hour: hour, minute: minute, second: 0)
    }
}

struct WidgetSnapshot: Codable, Equatable {
    var sleep: SleepRecord?
    var water: [WaterRecord]
    var alarms: [AlarmRecord]
    var canNotify: Bool? = nil

    static let empty = WidgetSnapshot(sleep: nil, water: [], alarms: [])
    static let example = WidgetSnapshot(
        sleep: SleepRecord(date: "2026-01-01", hours: 7.5, quality: 4),
        water: [WaterRecord(date: dayKey(Date()), glasses: 5)],
        alarms: [AlarmRecord(time: "07:30", label: "Пробуждение")],
        canNotify: true
    )

    static func dayKey(_ date: Date) -> String {
        let parts = Calendar(identifier: .gregorian).dateComponents([.year, .month, .day], from: date)
        return String(format: "%04d-%02d-%02d", parts.year ?? 0, parts.month ?? 0, parts.day ?? 0)
    }

    func glasses(at date: Date) -> Int {
        water.first(where: { $0.date == Self.dayKey(date) })?.glasses ?? 0
    }

    func nextAlarm(after date: Date) -> (alarm: AlarmRecord, date: Date)? {
        alarmTimes(after: date).min { $0.date < $1.date }
    }

    func alarmTimes(after date: Date) -> [(alarm: AlarmRecord, date: Date)] {
        alarms.compactMap { alarm -> (alarm: AlarmRecord, date: Date)? in
            guard let clock = alarm.clock,
                  let next = Calendar.current.nextDate(after: date, matching: clock,
                    matchingPolicy: .nextTime, repeatedTimePolicy: .first) else { return nil }
            return (alarm, next)
        }
    }
}

enum WidgetStore {
    private static let key = "selfdev.widgets.snapshot"
    private static var suite: UserDefaults? {
        guard let id = Bundle.main.object(forInfoDictionaryKey: "SelfDevAppGroup") as? String,
              !id.isEmpty else { return nil }
        return UserDefaults(suiteName: id)
    }

    static func read() -> WidgetSnapshot {
        guard let data = suite?.data(forKey: key),
              let snapshot = try? JSONDecoder().decode(WidgetSnapshot.self, from: data) else { return .empty }
        return snapshot
    }

    static func update(_ snapshot: WidgetSnapshot) -> Bool {
        guard snapshot != read(), let encoded = try? JSONEncoder().encode(snapshot), let suite else { return false }
        suite.set(encoded, forKey: key)
        return true
    }
}
