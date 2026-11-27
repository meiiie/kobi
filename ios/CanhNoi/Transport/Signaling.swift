import Foundation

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

final class Signaling: NSObject, URLSessionTaskDelegate {
    private let endpoint: URL
    private let key: String
    private let role: DeviceRole
    private let client = UUID().uuidString.lowercased()
    private let session: URLSession

    init(endpoint: URL, key: String, role: DeviceRole) {
        self.endpoint = endpoint
        self.key = key
        self.role = role
        let config = URLSessionConfiguration.ephemeral
        config.timeoutIntervalForRequest = 6
        config.timeoutIntervalForResource = 9
        config.httpShouldSetCookies = false
        config.urlCache = nil
        session = URLSession(configuration: config)
    }

    func join() async throws -> SignalingState {
        try JSONDecoder().decode(SignalingState.self, from: await exchange("join", data: Data("{}".utf8)))
    }

    func state() async throws -> SignalingState {
        try JSONDecoder().decode(SignalingState.self, from: await exchange("state"))
    }

    func signal(call: String, description: SignalDescription) async throws {
        struct Request: Encodable {
            let call: String
            let description: SignalDescription
        }
        let data = try JSONEncoder().encode(Request(call: call, description: description))
        _ = try await exchange("signal", data: data)
    }

    func restart(call: String) async throws {
        let data = try JSONEncoder().encode(["call": call])
        _ = try await exchange("restart", data: data)
    }

    func leave() async {
        _ = try? await exchange("leave", data: Data("{}".utf8))
        session.finishTasksAndInvalidate()
    }

    private func exchange(_ path: String, data: Data? = nil) async throws -> Data {
        let url = endpoint.appendingPathComponent("api").appendingPathComponent(path)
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
        _ session: URLSession, task: URLSessionTask, willPerformHTTPRedirection response: HTTPURLResponse,
        newRequest request: URLRequest, completionHandler: @escaping (URLRequest?) -> Void
    ) {
        completionHandler(nil)
    }
}
