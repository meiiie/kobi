import XCTest
@testable import MonitorCore

final class MonitorCoreTests: XCTestCase {
    func testOnlyNewFramesRestoreAnOutage() {
        var monitor = LiveMonitor()
        monitor.replace(with: "first")
        XCTAssertEqual(monitor.evaluate(at: 0).state, .connecting)
        XCTAssertTrue(monitor.present(epoch: "first", at: 1))
        XCTAssertEqual(monitor.evaluate(at: 3.999).state, .live)
        XCTAssertTrue(monitor.evaluate(at: 4).lost)
        XCTAssertFalse(monitor.evaluate(at: 4.1).lost)
        monitor.replace(with: "second")
        XCTAssertFalse(monitor.present(epoch: "first", at: 5))
        XCTAssertEqual(monitor.evaluate(at: 5).state, .reconnecting)
        XCTAssertTrue(monitor.present(epoch: "second", at: 6))
        XCTAssertTrue(monitor.evaluate(at: 6).restored)
        XCTAssertFalse(monitor.evaluate(at: 6.1).restored)
    }

    func testDarkFrameIsNotMotion() {
        var detector = MotionDetector()
        XCTAssertFalse(detector.sample([1, 1, 2, 2]).clear)
        XCTAssertFalse(detector.sample([20, 120, 20, 120]).began)
        XCTAssertFalse(detector.sample([120, 20, 120, 20]).began)
        XCTAssertTrue(detector.sample([20, 120, 20, 120]).began)
        XCTAssertFalse(detector.sample([120, 20, 120, 20]).began)
    }

    func testSignalingRecoveryNeedsAnotherFrameInSameSession() {
        var monitor = LiveMonitor()
        monitor.replace(with: "one")
        monitor.present(epoch: "one", at: 1)
        XCTAssertEqual(monitor.evaluate(at: 1).state, .live)
        XCTAssertTrue(monitor.evaluate(at: 1.1, interrupted: true).lost)
        XCTAssertEqual(monitor.evaluate(at: 1.2).state, .reconnecting)
        monitor.present(epoch: "one", at: 1.3)
        XCTAssertTrue(monitor.evaluate(at: 1.3).restored)
    }

    func testSoundEventsRearmOnlyAfterQuiet() {
        var detector = CryEpisodes()
        let scores = [0.9, 0.8, 0.9, 0.8, 0.1, 0.1, 0.1, 0.1, 0.8, 0.8, 0.9]
        XCTAssertEqual(scores.map { detector.sample($0) }, [false, true, false, false, false, false, false, false, false, true, false])
    }

    func testPairingPayloadParsesLANQRAndRejectsInvalidInputs() {
        let key = String(repeating: "A", count: 43)
        let fp = String(repeating: "a1", count: 32)
        let cam = PairingPayload.parse("https://192.168.1.22:8788/capture?fp=\(fp)#k=\(key)")
        XCTAssertEqual(cam, PairingPayload(endpoint: "https://192.168.1.22:8788", isSource: true, key: key, fingerprint: fp))
        let watch = PairingPayload.parse("https://10.0.0.5:8788/#k=\(key)")
        XCTAssertEqual(watch, PairingPayload(endpoint: "https://10.0.0.5:8788", isSource: false, key: key, fingerprint: nil))
        XCTAssertNil(PairingPayload.parse("http://192.168.1.22:8788/#k=\(key)"))
        XCTAssertNil(PairingPayload.parse("https://8.8.8.8:8788/#k=\(key)"))
        XCTAssertNil(PairingPayload.parse("https://192.168.1.22:8788/?fp=bad#k=\(key)"))
        XCTAssertNil(PairingPayload.parse("https://192.168.1.22:8788/#k=short"))
    }
}
