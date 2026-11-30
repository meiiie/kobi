import CryptoKit
import Foundation
import Security

enum DeviceRole: String, CaseIterable, Identifiable {
    case watch, source
    var id: Self { self }
    var title: String { self == .watch ? "Thiết bị xem" : "Nguồn camera" }
}

struct SignalingState: Decodable {
    let call: String?
    let description: SignalDescription?
}

struct SignalDescription: Codable {
    let type: String
    let sdp: String
}

struct SignalingError: LocalizedError {
    let status: Int
    let detail: String
    var errorDescription: String? { detail }
}

struct HubState: Decodable, Equatable {
    let feedState: String
    let audioEngine: String
    let faceLabel: String
    let aiAudioOn: Bool
    let aiPoseOn: Bool
    let relayReady: Bool
}

struct HubEvent: Decodable, Identifiable, Equatable {
    let id: String
    let at: Double
    let kind: String
    let source: String?
    var feedback: String?
    let seq: Int
}

struct HubSnapshot: Decodable {
    let seq: Int
    let hubOnline: Bool
    let state: HubState?
    let events: [HubEvent]
}

final class Signaling: NSObject, URLSessionDelegate, URLSessionTaskDelegate {
    private let endpoint: URL
    private let key: String
    private let role: DeviceRole
    private let pinnedFingerprint: String?
    private let useRelay: Bool
    private let client = UUID().uuidString.lowercased()
    private var session: URLSession!

    init(endpoint: URL, key: String, role: DeviceRole, pinnedFingerprint: String? = nil, useRelay: Bool = false) {
        self.endpoint = endpoint
        self.key = key
        self.role = role
        self.pinnedFingerprint = pinnedFingerprint?.lowercased()
        self.useRelay = useRelay
        super.init()
        let config = URLSessionConfiguration.ephemeral
        config.timeoutIntervalForRequest = 6
        config.timeoutIntervalForResource = 9
        config.httpShouldSetCookies = false
        config.urlCache = nil
        session = URLSession(configuration: config, delegate: self, delegateQueue: nil)
    }

    private func route(_ path: String) -> String {
        useRelay ? "relay/\(path)" : path
    }

    func join() async throws -> SignalingState {
        try JSONDecoder().decode(SignalingState.self, from: await exchange(route("join"), data: Data("{}".utf8)))
    }

    func state() async throws -> SignalingState {
        try JSONDecoder().decode(SignalingState.self, from: await exchange(route("state")))
    }

    func signal(call: String, description: SignalDescription) async throws {
        struct Request: Encodable {
            let call: String
            let description: SignalDescription
        }
        let data = try JSONEncoder().encode(Request(call: call, description: description))
        _ = try await exchange(route("signal"), data: data)
    }

    func restart(call: String) async throws {
        let data = try JSONEncoder().encode(["call": call])
        _ = try await exchange(route("restart"), data: data)
    }

    func leave() async {
        _ = try? await exchange(route("leave"), data: Data("{}".utf8))
        session.finishTasksAndInvalidate()
    }

    func hubSync() async throws -> HubSnapshot {
        try JSONDecoder().decode(HubSnapshot.self, from: await exchange("hub/sync"))
    }

    func sendHubFeedback(id: String, feedback: String?) async {
        struct Payload: Encodable { let id: String; let feedback: String? }
        guard let data = try? JSONEncoder().encode(Payload(id: id, feedback: feedback)) else { return }
        _ = try? await exchange("hub/feedback", data: data)
    }

    func sendHubCommand(_ action: String) async {
        guard let data = try? JSONEncoder().encode(["action": action]) else { return }
        _ = try? await exchange("hub/command", data: data)
    }

    private func exchange(_ path: String, data: Data? = nil) async throws -> Data {
        var url = endpoint.appendingPathComponent("api")
        for segment in path.split(separator: "/") {
            url.appendPathComponent(String(segment))
        }
        var request = URLRequest(url: url, cachePolicy: .reloadIgnoringLocalCacheData)
        request.setValue("Bearer " + key, forHTTPHeaderField: "Authorization")
        request.setValue(role.rawValue, forHTTPHeaderField: "X-Monitor-Role")
        request.setValue(client, forHTTPHeaderField: "X-Monitor-Client")
        if let data {
            request.httpMethod = "POST"
            request.setValue("application/json", forHTTPHeaderField: "Content-Type")
            request.httpBody = data
        }
        let (body, response) = try await session.data(for: request, delegate: self)
        guard let http = response as? HTTPURLResponse else { throw URLError(.badServerResponse) }
        guard (200..<300).contains(http.statusCode) else {
            struct ErrorBody: Decodable { let error: String }
            let detail = (try? JSONDecoder().decode(ErrorBody.self, from: body))?.error ?? "Máy chủ trả lỗi."
            throw SignalingError(status: http.statusCode, detail: detail)
        }
        return body
    }

    func urlSession(
        _ session: URLSession, didReceive challenge: URLAuthenticationChallenge,
        completionHandler: @escaping (URLSession.AuthChallengeDisposition, URLCredential?) -> Void
    ) {
        guard challenge.protectionSpace.authenticationMethod == NSURLAuthenticationMethodServerTrust,
              let trust = challenge.protectionSpace.serverTrust else {
            completionHandler(.performDefaultHandling, nil)
            return
        }
        guard let expected = pinnedFingerprint else {
            completionHandler(.performDefaultHandling, nil)
            return
        }
        guard let chain = SecTrustCopyCertificateChain(trust) as? [SecCertificate],
              let leaf = chain.first else {
            completionHandler(.cancelAuthenticationChallenge, nil)
            return
        }
        let der = SecCertificateCopyData(leaf) as Data
        let digest = SHA256.hash(data: der).map { String(format: "%02x", $0) }.joined()
        if digest == expected {
            completionHandler(.useCredential, URLCredential(trust: trust))
        } else {
            completionHandler(.cancelAuthenticationChallenge, nil)
        }
    }

    func urlSession(
        _ session: URLSession, task: URLSessionTask, willPerformHTTPRedirection response: HTTPURLResponse,
        newRequest request: URLRequest, completionHandler: @escaping (URLRequest?) -> Void
    ) {
        completionHandler(nil)
    }
}
