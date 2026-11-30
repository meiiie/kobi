import Foundation
import MonitorCore
import SwiftUI
import UIKit
import WebRTC

@MainActor
final class MonitorModel: ObservableObject {
    @Published private(set) var state = FeedState.waiting
    @Published private(set) var lastFrame: Date?
    @Published private(set) var dim = false
    @Published private(set) var active = false
    @Published private(set) var busy = false
    @Published private(set) var cameraView: RTCMTLVideoView?
    @Published private(set) var rows: [MonitorEvent] = []
    @Published private(set) var hubOnline = false
    @Published private(set) var hubState: HubState?
    @Published private(set) var hubEvents: [HubEvent] = []
    @Published private(set) var error: String?
    @Published private(set) var notice: String?
    @Published private(set) var audioAvailable = false
    @Published private(set) var muted = true
    @Published var lossNotices = true

    private var monitor = LiveMonitor(staleAfter: 2.75)
    private var motion = MotionDetector()
    private var dimSamples = 0
    private var signal: Signaling?
    private var rtc: RTCPeer?
    private var epoch: String?
    private var renderer: FrameRenderer?
    private var videoTrack: RTCVideoTrack?
    private var audioTrack: RTCAudioTrack?
    private var camera: CameraSource?
    private var task: Task<Void, Never>?
    private var ticker: Task<Void, Never>?
    private var hubTask: Task<Void, Never>?
    private var toast: Task<Void, Never>?
    private var lastHubSeq = 0
    private var hubSeeded = false
    private var waitForPeer = false
    private var networkOK = true
    private var role: DeviceRole = .watch
    private var runningID: UUID?
    private let storeKey = "canh-noi-journal-v1"

    private lazy var factory: RTCPeerConnectionFactory = {
        RTCInitializeSSL()
        return RTCPeerConnectionFactory(encoderFactory: RTCDefaultVideoEncoderFactory(),
                                        decoderFactory: RTCDefaultVideoDecoderFactory())
    }()

    init() {
        if let data = UserDefaults.standard.data(forKey: storeKey),
           let saved = try? JSONDecoder().decode([MonitorEvent].self, from: data) {
            rows = saved.filter { !$0.fixture && $0.kind != .test }
            persist()
        }
    }

    func connect(address: String, key: String, as role: DeviceRole, withAudio: Bool, pinnedFingerprint: String? = nil) {
        guard !active, !busy else { return }
        guard Self.isValidEndpoint(address),
              key.range(of: #"^[A-Za-z0-9_-]{43,86}$"#, options: .regularExpression) != nil,
              let url = URL(string: address) else {
            error = "Nhập địa chỉ HTTPS trong LAN và khóa của đúng vai trò."
            return
        }
        reset()
        busy = true
        self.role = role
        let id = UUID()
        runningID = id
        task = Task { [weak self] in
            guard let self else { return }
            do {
                var useRelay = false
                if role == .watch {
                    let probe = Signaling(endpoint: url, key: key, role: role, pinnedFingerprint: pinnedFingerprint)
                    if let snap = try? await probe.hubSync(), snap.hubOnline {
                        useRelay = true
                        applyHubSnapshot(snap, initial: true)
                    }
                    await probe.leave()
                    try Task.checkCancellation()
                }
                let signal = Signaling(endpoint: url, key: key, role: role, pinnedFingerprint: pinnedFingerprint, useRelay: useRelay)
                self.signal = signal
                var first = try await signal.join()
                try Task.checkCancellation()
                if role == .source {
                    try await CameraSource.requestAccess(withAudio: withAudio)
                    try Task.checkCancellation()
                    let source = CameraSource(factory: factory, withAudio: withAudio)
                    camera = source
                    let preview = UUID().uuidString
                    monitor.replace(with: preview)
                    attach(source.video, epoch: preview)
                    try await source.start()
                    if Task.isCancelled {
                        source.stop()
                        return
                    }
                    do { first = try await signal.state() }
                    catch let issue as SignalingError where issue.status == 409 { first = try await signal.join() }
                }
                try Task.checkCancellation()
                active = true
                busy = false
                startTicker()
                if role == .watch { startHubSync(signal) }
                await run(signal, first: first)
            } catch {
                guard runningID == id, !Task.isCancelled else { return }
                stop()
                self.error = Self.friendlyError(error)
            }
        }
    }

    func stop() {
        let oldSignal = signal
        task?.cancel()
        ticker?.cancel()
        hubTask?.cancel()
        task = nil
        ticker = nil
        hubTask = nil
        signal = nil
        runningID = nil
        hubOnline = false
        hubState = nil
        hubSeeded = false
        lastHubSeq = 0
        closeRTC()
        camera?.stop()
        camera = nil
        detachVideo()
        reset()
        active = false
        busy = oldSignal != nil
        if let oldSignal {
            Task { [weak self] in
                await oldSignal.leave()
                self?.busy = false
            }
        }
    }

    func sendHubCommand(_ action: String) {
        guard let signal, role == .watch, hubOnline else { return }
        Task { await signal.sendHubCommand(action) }
    }

    func markHubEvent(_ id: String, feedback: EventFeedback?) {
        guard let signal, role == .watch else { return }
        let raw = feedback?.rawValue
        if let idx = hubEvents.firstIndex(where: { $0.id == id }) {
            hubEvents[idx].feedback = raw
        }
        Task { await signal.sendHubFeedback(id: id, feedback: raw) }
    }

    private func startHubSync(_ signal: Signaling) {
        hubTask?.cancel()
        hubTask = Task { [weak self] in
            while !Task.isCancelled {
                if let snap = try? await signal.hubSync() {
                    self?.applyHubSnapshot(snap, initial: !(self?.hubSeeded ?? false))
                }
                try? await Task.sleep(for: .milliseconds(900))
            }
        }
    }

    private func applyHubSnapshot(_ snap: HubSnapshot, initial: Bool) {
        hubOnline = snap.hubOnline
        hubState = snap.state
        hubEvents = snap.events
        if initial {
            lastHubSeq = snap.events.map(\.seq).max() ?? snap.seq
            hubSeeded = true
            return
        }
        let fresh = snap.events.filter { $0.seq > lastHubSeq }
        if let newest = fresh.first {
            lastHubSeq = max(lastHubSeq, snap.events.map(\.seq).max() ?? snap.seq)
            if newest.kind == "crySustained" {
                let src = Self.sourceLabel(newest.source)
                UINotificationFeedbackGenerator().notificationOccurred(.warning)
                announce(src.isEmpty ? "Có tiếng khóc lặp lại" : "Có tiếng khóc lặp lại · \(src)")
            } else if newest.kind == "faceLost" {
                announce("Chưa theo dõi được mũi và mắt")
            }
        }
    }

    static func sourceLabel(_ source: String?) -> String {
        switch source {
        case "inFrame": return "Trong khung hình"
        case "multiFace": return "Nhiều khuôn mặt"
        case "unknown": return "Chưa rõ nguồn"
        default: return ""
        }
    }

    static func friendlyError(_ error: Error) -> String {
        if let urlErr = error as? URLError,
           [.notConnectedToInternet, .cannotConnectToHost, .timedOut, .networkConnectionLost].contains(urlErr.code) {
            return "Không chạm được máy tính trong Wi-Fi nhà. Kiểm tra cùng Wi-Fi, tắt VPN và bật Cài đặt → Ứng dụng → KoBi → Mạng cục bộ."
        }
        return error.localizedDescription
    }

    func toggleAudio() {
        guard let audioTrack else { return }
        muted.toggle()
        audioTrack.isEnabled = !muted
    }

    func mark(_ id: UUID, feedback: EventFeedback?) {
        guard let index = rows.firstIndex(where: { $0.id == id }) else { return }
        rows[index].feedback = feedback
        persist()
    }

    func erase() {
        rows = []
        persist()
    }

    private func run(_ signal: Signaling, first: SignalingState) async {
        var next: SignalingState? = first
        var joined = true
        while !Task.isCancelled {
            do {
                let incoming: SignalingState
                if let next { incoming = next }
                else if joined { incoming = try await signal.state() }
                else { incoming = try await signal.join() }
                next = nil
                try Task.checkCancellation()
                joined = true
                networkOK = true
                error = nil
                try await sync(incoming, signal: signal)
            } catch {
                if Task.isCancelled { return }
                if let issue = error as? SignalingError {
                    if issue.status == 401 {
                        stop()
                        self.error = issue.localizedDescription
                        return
                    }
                    if issue.status == 409 {
                        joined = false
                        changeEpoch(nil)
                    }
                }
                networkOK = false
                self.error = error.localizedDescription
            }
            try? await Task.sleep(for: .milliseconds(650))
        }
    }

    private func sync(_ incoming: SignalingState, signal: Signaling) async throws {
        changeEpoch(incoming.call)
        guard let epoch else { return }
        if rtc == nil { try openRTC(epoch: epoch) }
        guard let rtc else { return }
        if let failed = rtc.failedAt, uptime - failed > 5 {
            try await signal.restart(call: epoch)
            return
        }
        do {
            if role == .source, !rtc.sentLocal {
                let offer = try await rtc.makeDescription(role: role)
                try Task.checkCancellation()
                try await signal.signal(call: epoch, description: offer)
                rtc.sentLocal = true
            }
            if let description = incoming.description, !rtc.setRemote {
                try await rtc.setDescription(description, role: role)
                if role == .watch {
                    let answer = try await rtc.makeDescription(role: role)
                    try Task.checkCancellation()
                    try await signal.signal(call: epoch, description: answer)
                    rtc.sentLocal = true
                }
            }
        } catch {
            if !Task.isCancelled { try? await signal.restart(call: epoch) }
            throw error
        }
    }

    private func openRTC(epoch: String) throws {
        let events = RTCEvents()
        events.video = { [weak self] track in
            Task { @MainActor [weak self] in
                guard let self, self.epoch == epoch, role == .watch else { return }
                attach(track, epoch: epoch)
            }
        }
        events.audio = { [weak self] track in
            Task { @MainActor [weak self] in
                guard let self, self.epoch == epoch, role == .watch else { return }
                audioTrack = track
                track.isEnabled = !muted
                audioAvailable = true
            }
        }
        events.state = { [weak self] state in
            Task { @MainActor [weak self] in
                guard let self, self.epoch == epoch else { return }
                if state == .failed || state == .disconnected {
                    if rtc?.failedAt == nil { rtc?.failedAt = uptime }
                } else { rtc?.failedAt = nil }
            }
        }
        let peer = try RTCPeer(factory: factory, events: events)
        if let camera {
            guard peer.connection.add(camera.video, streamIds: ["camera"]) != nil else { throw MonitorIssue.peerFailed }
            if let audio = camera.audio {
                guard peer.connection.add(audio, streamIds: ["camera"]) != nil else { throw MonitorIssue.peerFailed }
            }
        }
        rtc = peer
    }

    private func changeEpoch(_ call: String?) {
        guard epoch != call else { return }
        closeRTC()
        epoch = call
        if role == .watch {
            detachVideo()
            monitor.replace(with: call)
            waitForPeer = call == nil
            evaluate()
        }
    }

    private func closeRTC() {
        rtc?.close()
        rtc = nil
        audioTrack = nil
        audioAvailable = false
    }

    private func attach(_ track: RTCVideoTrack, epoch: String) {
        detachVideo()
        let renderer = FrameRenderer(sample: role == .watch) { [weak self] time, luma in
            Task { @MainActor [weak self] in self?.observe(epoch: epoch, at: time, luma: luma) }
        }
        self.renderer = renderer
        videoTrack = track
        cameraView = renderer.view
        track.add(renderer)
    }

    private func detachVideo() {
        if let renderer { videoTrack?.remove(renderer) }
        videoTrack = nil
        renderer = nil
        cameraView = nil
        dim = false
        dimSamples = 0
        motion = MotionDetector()
    }

    private var uptime: Double { ProcessInfo.processInfo.systemUptime }

    private func startTicker() {
        ticker?.cancel()
        ticker = Task { [weak self] in
            while !Task.isCancelled {
                guard let self else { return }
                evaluate()
                try? await Task.sleep(for: .milliseconds(200))
            }
        }
    }

    private func observe(epoch: String, at time: Double, luma: [UInt8]?) {
        guard monitor.present(epoch: epoch, at: time) else { return }
        lastFrame = Date()
        if let luma {
            let result = motion.sample(luma)
            dimSamples = result.clear ? 0 : min(dimSamples + 1, 3)
            if dimSamples >= 3 && !dim { dim = true; add(.dim) }
            if result.clear { dim = false }
            if result.began { add(.motion) }
        }
        evaluate()
    }

    private func evaluate() {
        let update = monitor.evaluate(at: uptime, waiting: waitForPeer, interrupted: role == .watch && !networkOK)
        if state != update.state { state = update.state }
        if role == .watch, update.lost {
            motion = MotionDetector()
            add(.lost)
            if lossNotices { announce("Không thể quan sát") }
        }
        if role == .watch, update.restored { add(.restored) }
    }

    private func reset() {
        epoch = nil
        monitor = LiveMonitor(staleAfter: 2.75)
        motion = MotionDetector()
        waitForPeer = true
        networkOK = true
        state = .waiting
        lastFrame = nil
        dim = false
        dimSamples = 0
        muted = true
        error = nil
    }

    private func add(_ kind: EventKind, score: Double? = nil) {
        rows.insert(MonitorEvent(kind: kind, fixture: false, score: score), at: 0)
        persist()
    }

    private func persist() {
        let oldest = Date().addingTimeInterval(-7 * 24 * 60 * 60)
        rows = Array(rows.filter { $0.date >= oldest }.prefix(100))
        if let data = try? JSONEncoder().encode(rows) { UserDefaults.standard.set(data, forKey: storeKey) }
    }

    private func announce(_ text: String) {
        toast?.cancel()
        notice = text
        toast = Task { [weak self] in
            try? await Task.sleep(for: .seconds(4))
            if !Task.isCancelled { self?.notice = nil }
        }
    }

    static func isValidEndpoint(_ value: String) -> Bool {
        guard let parts = URLComponents(string: value), parts.scheme == "https",
              let host = parts.host, parts.user == nil, parts.password == nil,
              parts.query == nil, parts.fragment == nil, ["", "/"].contains(parts.path),
              (1...65535).contains(parts.port ?? 443) else { return false }
        let octets = host.split(separator: ".").compactMap { UInt8($0) }
        guard octets.count == 4, octets.map(String.init).joined(separator: ".") == host else { return false }
        return octets[0] == 10 || (octets[0] == 192 && octets[1] == 168)
            || (octets[0] == 172 && (16...31).contains(octets[1]))
    }
}
