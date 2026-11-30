import Foundation

public struct PairingPayload: Equatable, Sendable {
    public let endpoint: String
    public let isSource: Bool
    public let key: String
    public let fingerprint: String?

    public init(endpoint: String, isSource: Bool, key: String, fingerprint: String?) {
        self.endpoint = endpoint
        self.isSource = isSource
        self.key = key
        self.fingerprint = fingerprint
    }

    public static func parse(_ raw: String) -> PairingPayload? {
        let trimmed = raw.trimmingCharacters(in: .whitespacesAndNewlines)
        guard let parts = URLComponents(string: trimmed),
              parts.scheme == "https",
              let host = parts.host,
              parts.user == nil, parts.password == nil,
              Self.isPrivateIPv4(host),
              let port = parts.port ?? Optional(443),
              (1...65535).contains(port),
              ["", "/", "/capture"].contains(parts.path) else {
            return nil
        }
        guard let fragment = parts.fragment else { return nil }
        var fragItems = URLComponents()
        fragItems.query = fragment
        guard let key = fragItems.queryItems?.first(where: { $0.name == "k" })?.value,
              key.range(of: #"^[A-Za-z0-9_-]{43,86}$"#, options: .regularExpression) != nil else {
            return nil
        }
        let fpRaw = parts.queryItems?.first(where: { $0.name == "fp" })?.value?.lowercased()
        let fingerprint: String?
        if let fpRaw, !fpRaw.isEmpty {
            guard fpRaw.range(of: #"^[0-9a-f]{64}$"#, options: .regularExpression) != nil else { return nil }
            fingerprint = fpRaw
        } else {
            fingerprint = nil
        }
        let endpoint = "https://\(host):\(port)"
        return PairingPayload(endpoint: endpoint, isSource: parts.path == "/capture", key: key, fingerprint: fingerprint)
    }

    public static func isPrivateIPv4(_ host: String) -> Bool {
        let octets = host.split(separator: ".").compactMap { UInt8($0) }
        guard octets.count == 4, octets.map(String.init).joined(separator: ".") == host else { return false }
        return octets[0] == 10 || (octets[0] == 192 && octets[1] == 168)
            || (octets[0] == 172 && (16...31).contains(octets[1]))
    }
}
