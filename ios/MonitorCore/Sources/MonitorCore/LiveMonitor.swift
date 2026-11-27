public enum FeedState: String, Equatable, Sendable {
    case waiting, connecting, live, reconnecting, unavailable
}

public struct FeedUpdate: Equatable, Sendable {
    public let state: FeedState
    public let lost: Bool
    public let restored: Bool
}

public struct LiveMonitor: Sendable {
    private let staleAfter: Double
    private var epoch: String?
    private var lastFrame: Double?
    private var hadVideo = false
    private var outage = false

    public init(staleAfter: Double = 3) {
        self.staleAfter = staleAfter
    }

    public mutating func replace(with epoch: String?) {
        guard epoch != self.epoch else { return }
        self.epoch = epoch
        lastFrame = nil
    }

    @discardableResult
    public mutating func present(epoch: String, at now: Double) -> Bool {
        guard epoch == self.epoch, lastFrame.map({ now >= $0 }) ?? true else { return false }
        lastFrame = now
        hadVideo = true
        return true
    }

    public mutating func evaluate(at now: Double, waiting: Bool = false, interrupted: Bool = false) -> FeedUpdate {
        if interrupted { lastFrame = nil }
        if let lastFrame, !interrupted, now - lastFrame < staleAfter {
            let restored = outage
            outage = false
            return FeedUpdate(state: .live, lost: false, restored: restored)
        }
        let unavailable = interrupted || lastFrame != nil || (hadVideo && epoch == nil)
        let lost = hadVideo && !outage && (lastFrame == nil || unavailable)
        if lost { outage = true }
        let state: FeedState
        if unavailable { state = .unavailable }
        else if hadVideo { state = .reconnecting }
        else { state = waiting ? .waiting : .connecting }
        return FeedUpdate(state: state, lost: lost, restored: false)
    }
}
