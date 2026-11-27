import CoreMedia
import CoreVideo
import Foundation
import UIKit
import WebRTC

final class FrameRenderer: NSObject, RTCVideoRenderer {
    let view: RTCMTLVideoView
    private let sink: RTCVideoRenderer
    private let lock = NSLock()
    private var lastReport = -1.0
    private var lastTimestamp: Int64?
    private let sample: Bool
    private let received: (Double, [UInt8]?) -> Void

    @MainActor
    init(sample: Bool, received: @escaping (Double, [UInt8]?) -> Void) {
        let view = RTCMTLVideoView(frame: .zero)
        self.view = view
        sink = view
        self.sample = sample
        self.received = received
        super.init()
        view.videoContentMode = .scaleAspectFit
        view.backgroundColor = .black
    }

    func setSize(_ size: CGSize) { sink.setSize(size) }

    func renderFrame(_ frame: RTCVideoFrame?) {
        sink.renderFrame(frame)
        guard let frame else { return }
        let now = ProcessInfo.processInfo.systemUptime
        lock.lock()
        guard now - lastReport >= 0.2, frame.timeStampNs != lastTimestamp else { lock.unlock(); return }
        lastReport = now
        lastTimestamp = frame.timeStampNs
        lock.unlock()
        received(now, sample ? luma(frame) : nil)
    }

    private func luma(_ frame: RTCVideoFrame) -> [UInt8]? {
        if let native = frame.buffer as? RTCCVPixelBuffer {
            let buffer = native.pixelBuffer
            if CVPixelBufferGetPlaneCount(buffer) >= 2,
               CVPixelBufferLockBaseAddress(buffer, .readOnly) == kCVReturnSuccess {
                defer { CVPixelBufferUnlockBaseAddress(buffer, .readOnly) }
                if let plane = CVPixelBufferGetBaseAddressOfPlane(buffer, 0)?.assumingMemoryBound(to: UInt8.self) {
                    return downsample(
                        plane, stride: CVPixelBufferGetBytesPerRowOfPlane(buffer, 0),
                        x: Int(native.cropX), y: Int(native.cropY),
                        width: Int(native.cropWidth), height: Int(native.cropHeight)
                    )
                }
            }
        }
        let planar = frame.buffer.toI420()
        return downsample(planar.dataY, stride: Int(planar.strideY), x: 0, y: 0,
                          width: Int(planar.width), height: Int(planar.height))
    }

    private func downsample(_ data: UnsafePointer<UInt8>, stride: Int, x: Int, y: Int, width: Int, height: Int) -> [UInt8]? {
        guard width > 0, height > 0, x >= 0, y >= 0, stride >= x + width else { return nil }
        return (0..<48 * 27).map { index in
            let row = y + (index / 48) * height / 27
            let column = x + (index % 48) * width / 48
            return data[row * stride + column]
        }
    }
}
