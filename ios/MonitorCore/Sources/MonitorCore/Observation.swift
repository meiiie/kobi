import Foundation

public enum EventKind: String, Codable, CaseIterable, Sendable {
    case lost, restored, motion, dim, cry, test
}

public enum EventFeedback: String, Codable, CaseIterable, Sendable {
    case correct, incorrect, unknown
}

public struct MonitorEvent: Codable, Identifiable, Sendable {
    public let id: UUID
    public let kind: EventKind
    public let date: Date
    public let fixture: Bool
    public let score: Double?
    public var feedback: EventFeedback?

    public init(kind: EventKind, date: Date = Date(), fixture: Bool, score: Double? = nil) {
        id = UUID()
        self.kind = kind
        self.date = date
        self.fixture = fixture
        self.score = score
    }
}

public struct MotionDetector: Sendable {
    private var previous: [UInt8]?
    private var active = false
    private var high = 0
    private var low = 0

    public init() {}

    public mutating func sample(_ luma: [UInt8]) -> (clear: Bool, began: Bool) {
        guard let minimum = luma.min(), let maximum = luma.max(),
              luma.reduce(0, { $0 + Int($1) }) >= luma.count * 22, maximum - minimum >= 16 else {
            self = MotionDetector()
            return (false, false)
        }
        let moving = previous.map { earlier in
            let changed = zip(earlier, luma).reduce(0) { count, pair in
                count + (abs(Int(pair.0) - Int(pair.1)) >= 25 ? 1 : 0)
            }
            return earlier.count == luma.count && changed * 100 >= luma.count * 12
        } ?? false
        previous = luma
        high = moving ? min(high + 1, 2) : 0
        low = moving ? 0 : min(low + 1, 5)
        if low >= 5 { active = false }
        let began = high >= 2 && !active
        active = active || began
        return (true, began)
    }
}

public struct CryEpisodes: Sendable {
    private var high = 0
    private var low = 0
    private var active = false

    public init() {}

    public mutating func sample(_ score: Double) -> Bool {
        guard score.isFinite, (0...1).contains(score) else {
            self = CryEpisodes()
            return false
        }
        high = score >= 0.35 ? min(high + 1, 2) : 0
        low = score <= 0.20 ? min(low + 1, 4) : 0
        if low >= 4 { active = false }
        let began = high == 2 && !active
        active = active || began
        return began
    }
}
