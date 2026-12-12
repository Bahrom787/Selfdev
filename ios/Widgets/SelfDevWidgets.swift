import SwiftUI
import WidgetKit

private struct Entry: TimelineEntry {
    let date: Date
    let snapshot: WidgetSnapshot
}

private struct Provider: TimelineProvider {
    func placeholder(in context: Context) -> Entry { Entry(date: Date(), snapshot: .example) }

    func getSnapshot(in context: Context, completion: @escaping (Entry) -> Void) {
        completion(Entry(date: Date(), snapshot: context.isPreview ? .example : WidgetStore.read()))
    }

    func getTimeline(in context: Context, completion: @escaping (Timeline<Entry>) -> Void) {
        let now = Date()
        let snapshot = WidgetStore.read()
        let calendar = Calendar.current
        let midnight = calendar.date(byAdding: .day, value: 1, to: calendar.startOfDay(for: now))
            ?? now.addingTimeInterval(3600)
        let beforeMidnight = snapshot.alarmTimes(after: now).map { $0.date.addingTimeInterval(1) }
            .filter { $0 < midnight }
        let entries = ([now] + Set(beforeMidnight + [midnight]).sorted())
            .map { Entry(date: $0, snapshot: snapshot) }
        completion(Timeline(entries: entries, policy: .after(midnight.addingTimeInterval(60))))
    }
}

private enum Category: String {
    case sleep, water, alarms

    var title: String {
        switch self {
        case .sleep: "Сон"
        case .water: "Вода"
        case .alarms: "Будильник"
        }
    }

    var icon: String {
        switch self {
        case .sleep: "moon.stars.fill"
        case .water: "drop.fill"
        case .alarms: "alarm.fill"
        }
    }

    var color: Color {
        switch self {
        case .sleep: .indigo
        case .water: .teal
        case .alarms: .orange
        }
    }

    var description: String {
        switch self {
        case .sleep: "Последняя запись сна и его качество."
        case .water: "Сколько стаканов воды выпито сегодня."
        case .alarms: "Время ближайшего будильника SelfDev."
        }
    }
}

private struct WidgetCard: View {
    let category: Category
    let entry: Entry

    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            Label(category.title, systemImage: category.icon)
                .font(.caption.weight(.semibold))
                .foregroundStyle(category.color)
            Spacer(minLength: 0)
            switch category {
            case .sleep:
                if let sleep = entry.snapshot.sleep {
                    let minutes = max(0, Int((min(sleep.hours, 24) * 60).rounded()))
                    headline(minutes.isMultiple(of: 60)
                             ? "\(minutes / 60) ч"
                             : "\(minutes / 60) ч \(minutes % 60) мин")
                    if let quality = sleep.quality {
                        Text("Качество \(quality)/5").font(.caption).foregroundStyle(.secondary)
                    } else {
                        Text("Последняя запись").font(.caption).foregroundStyle(.secondary)
                    }
                } else {
                    Text("Пока нет записей").font(.headline)
                    Text("Открыть трекер сна").font(.caption).foregroundStyle(.secondary)
                }
            case .water:
                let glasses = max(0, entry.snapshot.glasses(at: entry.date))
                headline("\(glasses) / 8")
                ProgressView(value: Double(min(glasses, 8)), total: 8)
                    .tint(category.color)
                    .accessibilityLabel("Стаканов воды сегодня")
                Text("Стаканов сегодня").font(.caption).foregroundStyle(.secondary)
            case .alarms:
                if let alarm = entry.snapshot.nextAlarm(after: entry.date) {
                    headline(alarm.alarm.time)
                    if entry.snapshot.canNotify == false {
                        Text("Включи уведомления").font(.caption).foregroundStyle(.secondary)
                    } else {
                        Text(alarm.date, style: .relative)
                            .font(.caption).foregroundStyle(.secondary)
                        Text(alarm.alarm.label ?? "Будильник")
                            .font(.caption).lineLimit(1).privacySensitive()
                    }
                } else {
                    Text("Будильник не задан").font(.headline)
                    Text("Открыть будильники").font(.caption).foregroundStyle(.secondary)
                }
            }
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .leading)
        .containerBackground(for: .widget) { category.color.opacity(0.12) }
        .widgetURL(URL(string: "selfdevapp://\(category.rawValue)"))
    }

    private func headline(_ text: String) -> some View {
        Text(text)
            .font(.system(size: 29, weight: .bold, design: .rounded))
            .monospacedDigit()
            .lineLimit(1)
            .minimumScaleFactor(0.55)
    }
}

private struct SelfDevWidget: Widget {
    let category: Category

    var body: some WidgetConfiguration {
        StaticConfiguration(kind: "SelfDev.\(category.rawValue)", provider: Provider()) {
            WidgetCard(category: category, entry: $0)
        }
        .configurationDisplayName(category.title)
        .description(category.description)
        .supportedFamilies([.systemSmall, .systemMedium])
    }
}

@main
struct SelfDevWidgets: WidgetBundle {
    var body: some Widget {
        SelfDevWidget(category: .sleep)
        SelfDevWidget(category: .water)
        SelfDevWidget(category: .alarms)
    }
}
