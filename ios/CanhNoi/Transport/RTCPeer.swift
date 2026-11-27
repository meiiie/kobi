import Foundation
import WebRTC

enum MonitorIssue: LocalizedError {
    case cameraDenied, microphoneDenied, noCamera, peerFailed, noDescription, iceTimeout

    var errorDescription: String? {
        switch self {
        case .cameraDenied: return "Chưa cấp quyền camera. Bạn có thể bật quyền trong Cài đặt."
        case .microphoneDenied: return "Chưa cấp quyền mic. Bỏ chọn âm thanh để phát hình."
        case .noCamera: return "Thiết bị không có camera phù hợp."
        case .peerFailed: return "Không khởi tạo được phiên WebRTC."
        case .noDescription: return "WebRTC chưa tạo được mô tả phiên."
        case .iceTimeout: return "Hết thời gian thu thập địa chỉ WebRTC."
        }
    }
}

final class RTCEvents: NSObject, RTCPeerConnectionDelegate {
    var video: ((RTCVideoTrack) -> Void)?
    var audio: ((RTCAudioTrack) -> Void)?
    var state: ((RTCPeerConnectionState) -> Void)?

    func peerConnection(_ peerConnection: RTCPeerConnection, didStartReceivingOn transceiver: RTCRtpTransceiver) {
        let track = transceiver.receiver.track
        if let track = track as? RTCVideoTrack { video?(track) }
        if let track = track as? RTCAudioTrack { audio?(track) }
    }

    func peerConnection(_ peerConnection: RTCPeerConnection, didChange newState: RTCPeerConnectionState) {
        state?(newState)
    }

    func peerConnection(_ peerConnection: RTCPeerConnection, didChange stateChanged: RTCSignalingState) {}
    func peerConnection(_ peerConnection: RTCPeerConnection, didAdd stream: RTCMediaStream) {}
    func peerConnection(_ peerConnection: RTCPeerConnection, didRemove stream: RTCMediaStream) {}
    func peerConnectionShouldNegotiate(_ peerConnection: RTCPeerConnection) {}
    func peerConnection(_ peerConnection: RTCPeerConnection, didChange newState: RTCIceConnectionState) {}
    func peerConnection(_ peerConnection: RTCPeerConnection, didChange newState: RTCIceGatheringState) {}
    func peerConnection(_ peerConnection: RTCPeerConnection, didGenerate candidate: RTCIceCandidate) {}
    func peerConnection(_ peerConnection: RTCPeerConnection, didRemove candidates: [RTCIceCandidate]) {}
    func peerConnection(_ peerConnection: RTCPeerConnection, didOpen dataChannel: RTCDataChannel) {}
}

@MainActor
final class RTCPeer {
    let connection: RTCPeerConnection
    private let events: RTCEvents
    private let constraints: RTCMediaConstraints
    var sentLocal = false
    var setRemote = false
    var failedAt: Double?

    init(factory: RTCPeerConnectionFactory, events: RTCEvents) throws {
        let config = RTCConfiguration()
        config.iceServers = []
        config.sdpSemantics = .unifiedPlan
        config.bundlePolicy = .maxBundle
        let constraints = RTCMediaConstraints(mandatoryConstraints: nil, optionalConstraints: nil)
        guard let connection = factory.peerConnection(with: config, constraints: constraints, delegate: events) else {
            throw MonitorIssue.peerFailed
        }
        self.connection = connection
        self.events = events
        self.constraints = constraints
    }

    func setDescription(_ signal: SignalDescription, role: DeviceRole) async throws {
        let type: RTCSdpType = role == .source ? .answer : .offer
        let description = RTCSessionDescription(type: type, sdp: signal.sdp)
        try await withCheckedThrowingContinuation { (resume: CheckedContinuation<Void, Error>) in
            connection.setRemoteDescription(description) { error in
                if let error { resume.resume(throwing: error) }
                else { resume.resume() }
            }
        }
        setRemote = true
    }

    func makeDescription(role: DeviceRole) async throws -> SignalDescription {
        let description = try await withCheckedThrowingContinuation { (resume: CheckedContinuation<RTCSessionDescription, Error>) in
            let complete: (RTCSessionDescription?, Error?) -> Void = { description, error in
                if let description { resume.resume(returning: description) }
                else { resume.resume(throwing: error ?? MonitorIssue.noDescription) }
            }
            if role == .source { connection.offer(for: constraints, completionHandler: complete) }
            else { connection.answer(for: constraints, completionHandler: complete) }
        }
        try await withCheckedThrowingContinuation { (resume: CheckedContinuation<Void, Error>) in
            connection.setLocalDescription(description) { error in
                if let error { resume.resume(throwing: error) }
                else { resume.resume() }
            }
        }
        let deadline = ProcessInfo.processInfo.systemUptime + 5
        while connection.iceGatheringState != .complete {
            guard ProcessInfo.processInfo.systemUptime < deadline else { throw MonitorIssue.iceTimeout }
            try await Task.sleep(for: .milliseconds(80))
        }
        guard let local = connection.localDescription else { throw MonitorIssue.noDescription }
        return SignalDescription(type: role == .source ? "offer" : "answer", sdp: local.sdp)
    }

    func close() { connection.close() }
}
