import AVFoundation
import CoreMedia
import WebRTC

@MainActor
final class CameraSource {
    let video: RTCVideoTrack
    let audio: RTCAudioTrack?
    private let capture: RTCCameraVideoCapturer

    init(factory: RTCPeerConnectionFactory, withAudio: Bool) {
        let source = factory.videoSource()
        capture = RTCCameraVideoCapturer(delegate: source)
        video = factory.videoTrack(with: source, trackId: "camera")
        if withAudio {
            let source = factory.audioSource(with: RTCMediaConstraints(mandatoryConstraints: nil, optionalConstraints: nil))
            audio = factory.audioTrack(with: source, trackId: "microphone")
        } else {
            audio = nil
        }
    }

    static func requestAccess(withAudio: Bool) async throws {
        guard await AVCaptureDevice.requestAccess(for: .video) else { throw MonitorIssue.cameraDenied }
        if withAudio {
            guard await AVCaptureDevice.requestAccess(for: .audio) else { throw MonitorIssue.microphoneDenied }
        }
    }

    func start() async throws {
        let devices = RTCCameraVideoCapturer.captureDevices()
        guard let device = devices.first(where: { $0.position == .back }) ?? devices.first else {
            throw MonitorIssue.noCamera
        }
        let preferred = capture.preferredOutputPixelFormat()
        let available = RTCCameraVideoCapturer.supportedFormats(for: device)
        let formats = available.filter { $0.videoSupportedFrameRateRanges.contains { $0.maxFrameRate >= 15 && $0.minFrameRate <= 30 } }
        func cost(_ format: AVCaptureDevice.Format) -> Int {
            let size = CMVideoFormatDescriptionGetDimensions(format.formatDescription)
            let conversion = CMFormatDescriptionGetMediaSubType(format.formatDescription) == preferred ? 0 : 100
            return abs(Int(size.width) - 1280) + abs(Int(size.height) - 720) + conversion
        }
        guard let format = formats.min(by: { cost($0) < cost($1) }),
              let range = format.videoSupportedFrameRateRanges.first(where: { $0.maxFrameRate >= 15 && $0.minFrameRate <= 30 }) else {
            throw MonitorIssue.noCamera
        }
        let fps = Int(min(range.maxFrameRate.rounded(.down), max(range.minFrameRate.rounded(.up), 20)))
        try await withCheckedThrowingContinuation { (resume: CheckedContinuation<Void, Error>) in
            capture.startCapture(with: device, format: format, fps: fps) { error in
                if let error { resume.resume(throwing: error) }
                else { resume.resume() }
            }
        }
    }

    func stop() { capture.stopCapture() }
}
