import MonitorCore
import SwiftUI
import WebRTC

struct MonitorView: View {
    @StateObject private var model = MonitorModel()
    @Environment(\.scenePhase) private var phase
    @State private var role: DeviceRole = .watch
    @State private var address = ""
    @State private var key = ""
    @State private var microphone = false
    @State private var showFull = false
    @State private var showErase = false
    @State private var showGuide = false
    @State private var kind: EventKind?
    @State private var dateOnly = false
    @State private var day = Date()
    private let accent = Color(red: 0.06, green: 0.38, blue: 0.84)

    var body: some View {
        NavigationStack {
            ScrollView {
                VStack(alignment: .leading, spacing: 20) {
                    title
                    feed
                    controls
                    if role == .watch { journal }
                    Text("Hỗ trợ quan sát trẻ. Luôn cần người chăm sóc.")
                        .font(.footnote)
                        .foregroundStyle(.secondary)
                    if let version = Bundle.main.object(forInfoDictionaryKey: "CFBundleShortVersionString") as? String,
                       let build = Bundle.main.object(forInfoDictionaryKey: "CFBundleVersion") as? String {
                        Text("KoBi \(version) (\(build))")
                            .font(.caption)
                            .foregroundStyle(.secondary)
                    }
                }
                .frame(maxWidth: 820)
                .padding(.horizontal, 20)
                .padding(.vertical, 16)
                .frame(maxWidth: .infinity)
            }
            .navigationTitle("KoBi")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .topBarTrailing) {
                    Button("Hướng dẫn", systemImage: "questionmark.circle") { showGuide = true }
                }
            }
            .background(Color(uiColor: .systemGroupedBackground))
            .sheet(isPresented: $showGuide) {
                NavigationStack {
                    List {
                        Section("1. Kết nối trong mạng nhà") {
                            Text("Nhập địa chỉ HTTPS hiện trên cửa sổ KoBi của máy tính và khóa truy cập tương ứng với vai trò phát hoặc xem.")
                        }
                        Section("2. Khi dùng làm nguồn camera") {
                            Text("Giữ màn hình KoBi mở trong lúc phát. Ứng dụng sẽ dừng phiên an toàn khi chuyển xuống nền.")
                        }
                        Section("3. Quyền riêng tư & phạm vi") {
                            Text("Hình ảnh và âm thanh chỉ truyền trực tiếp trong mạng nội bộ. KoBi chỉ hỗ trợ quan sát, luôn cần người chăm sóc.")
                        }
                    }
                    .navigationTitle("Hướng dẫn nhanh")
                    .navigationBarTitleDisplayMode(.inline)
                    .toolbar {
                        ToolbarItem(placement: .confirmationAction) {
                            Button("Đóng") { showGuide = false }
                        }
                    }
                }
                .presentationDetents([.medium])
            }
            .safeAreaInset(edge: .bottom, spacing: 0) {
                if let text = model.notice {
                    Text(text).font(.callout.weight(.semibold))
                        .foregroundStyle(.white)
                        .frame(maxWidth: .infinity)
                        .padding(14)
                        .background(accent)
                        .accessibilityAddTraits(.updatesFrequently)
                }
            }
            .fullScreenCover(isPresented: $showFull) {
                VStack {
                    HStack {
                        statusBadge
                        Spacer()
                        Button("Đóng", systemImage: "xmark") { showFull = false }
                            .labelStyle(.iconOnly)
                            .accessibilityLabel("Đóng toàn màn hình")
                            .padding(10)
                    }
                    Spacer()
                    surface
                    Spacer()
                }
                .padding(18)
                .foregroundStyle(.white)
                .background(Color.black.ignoresSafeArea())
            }
            .alert("Xóa nhật ký trên thiết bị này?", isPresented: $showErase) {
                Button("Xóa", role: .destructive) { model.erase() }
                Button("Hủy", role: .cancel) {}
            }
        }
        .tint(accent)
        .onChange(of: phase) { _, newPhase in
            if newPhase == .background && (model.active || model.busy) { model.stop() }
        }
    }

    private var title: some View {
        VStack(alignment: .leading, spacing: 4) {
            Text(role == .watch ? "Xem camera" : "Nguồn camera")
                .font(.title.weight(.bold))
                .accessibilityAddTraits(.isHeader)
            Text(role == .watch ? "Theo dõi hình ảnh và trạng thái ngay trong mạng nhà."
                                : "Giữ màn hình mở trong lúc phát camera.")
                .foregroundStyle(.secondary)
        }
    }

    private var feed: some View {
        VStack(alignment: .leading, spacing: 12) {
            HStack(alignment: .center) {
                VStack(alignment: .leading, spacing: 4) {
                    Text(role == .source ? "Xem trước" : "Camera").font(.headline)
                    if let frame = model.lastFrame {
                        Text("Khung cuối · \(frame.formatted(date: .omitted, time: .standard))")
                            .contentTransition(.numericText())
                    } else { Text("Chưa có khung hình") }
                }
                .foregroundStyle(.secondary)
                .font(.caption)
                Spacer()
                statusBadge
            }
            if !showFull { surface }
            HStack {
                if role == .watch && model.audioAvailable {
                    Button(model.muted ? "Bật tiếng" : "Tắt tiếng",
                           systemImage: model.muted ? "speaker.slash" : "speaker.wave.2") { model.toggleAudio() }
                }
                Spacer()
                Button("Toàn màn hình", systemImage: "arrow.up.left.and.arrow.down.right") { showFull = true }
            }
            .font(.callout)
        }
        .padding(15)
        .background(.background, in: RoundedRectangle(cornerRadius: 16))
    }

    private var statusBadge: some View {
        let label = model.active ? model.state.title : model.busy ? "Đang kết nối" : "Chưa kết nối"
        let color: Color = model.state == .live ? accent : model.state == .unavailable && model.active ? .red : .secondary
        return Label(label, systemImage: model.state == .live ? "dot.radiowaves.left.and.right" : "circle")
            .font(.caption.weight(.semibold))
            .foregroundStyle(color)
            .padding(.horizontal, 9).padding(.vertical, 5)
            .background(.regularMaterial, in: Capsule())
    }

    private var surface: some View {
        ZStack(alignment: .topLeading) {
            Color(red: 0.071, green: 0.12, blue: 0.15)
            if let camera = model.cameraView { CameraSurface(view: camera) }
            if model.state != .live || !model.active {
                Color(red: 0.071, green: 0.12, blue: 0.15)
                VStack(spacing: 8) {
                    Image(systemName: "video.slash").font(.title2)
                    Text(model.active ? model.state.title : "Chưa có hình ảnh")
                        .font(.title3.weight(.semibold))
                }
                .foregroundStyle(.white)
                .frame(maxWidth: .infinity, maxHeight: .infinity)
            }
            VStack(alignment: .leading, spacing: 4) {
                if model.dim && model.state == .live { chip("Hình không đủ rõ") }
            }
            .padding(10)
        }
        .aspectRatio(16.0 / 9.0, contentMode: .fit)
        .clipShape(RoundedRectangle(cornerRadius: 11))
        .accessibilityLabel(model.active ? model.state.title : "Chưa có hình ảnh")
    }

    private func chip(_ text: String) -> some View {
        Text(text).font(.caption.weight(.medium)).foregroundStyle(.white)
            .padding(.vertical, 4).padding(.horizontal, 8)
            .background(.black.opacity(0.75), in: RoundedRectangle(cornerRadius: 6))
    }

    private var controls: some View {
        VStack(alignment: .leading, spacing: 12) {
            if model.active || model.busy {
                Button("Ngắt kết nối", systemImage: "stop.circle", role: .destructive) { model.stop() }
                    .buttonStyle(.bordered)
            } else {
                Picker("Vai trò", selection: $role) {
                    ForEach(DeviceRole.allCases) { Text($0.title).tag($0) }
                }
                .pickerStyle(.segmented)
                TextField("Địa chỉ máy tính (vd: https://192.168.1.20:8787)", text: $address)
                    .textInputAutocapitalization(.never)
                    .autocorrectionDisabled()
                    .keyboardType(.URL)
                    .textFieldStyle(.roundedBorder)
                SecureField("Khóa truy cập", text: $key)
                    .textInputAutocapitalization(.never)
                    .textFieldStyle(.roundedBorder)
                if role == .source { Toggle("Phát kèm âm thanh", isOn: $microphone) }
                HStack {
                    Button(role == .watch ? "Kết nối" : "Bắt đầu phát") {
                        model.connect(address: address.trimmingCharacters(in: .whitespacesAndNewlines),
                                      key: key.trimmingCharacters(in: .whitespacesAndNewlines),
                                      as: role, withAudio: microphone)
                        key = ""
                    }
                    .buttonStyle(.borderedProminent)
                }
            }
            if let error = model.error { Text(error).font(.callout).foregroundStyle(.red) }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .padding(15)
        .background(.background, in: RoundedRectangle(cornerRadius: 16))
    }

    private var journal: some View {
        let visible = model.rows.filter { row in
            (kind == nil || row.kind == kind) && (!dateOnly || Calendar.current.isDate(row.date, inSameDayAs: day))
        }
        return VStack(alignment: .leading, spacing: 11) {
            Text("Nhật ký").font(.title3.weight(.semibold)).accessibilityAddTraits(.isHeader)
            Toggle("Báo mất hình khi đang xem", isOn: $model.lossNotices)
            HStack {
                Spacer()
                Picker("Loại sự kiện", selection: $kind) {
                    Text("Tất cả").tag(EventKind?.none)
                    ForEach(EventKind.allCases.filter { $0 != .test }, id: \.self) { Text($0.title).tag(Optional($0)) }
                }
            }
            Toggle("Lọc theo ngày", isOn: $dateOnly)
            if dateOnly { DatePicker("Ngày", selection: $day, displayedComponents: .date) }
            if visible.isEmpty {
                Text(model.rows.isEmpty ? "Chưa có sự kiện." : "Không có sự kiện theo bộ lọc.")
                    .font(.callout).foregroundStyle(.secondary)
            }
            ForEach(visible) { row in
                Divider()
                VStack(alignment: .leading, spacing: 4) {
                    Text(row.kind.title).font(.callout.weight(.semibold))
                    Text(row.date.formatted(date: .abbreviated, time: .standard))
                        .font(.caption).foregroundStyle(.secondary)
                    Picker("Đánh dấu", selection: Binding(
                        get: { model.rows.first(where: { $0.id == row.id })?.feedback },
                        set: { model.mark(row.id, feedback: $0) }
                    )) {
                        Text("Chưa đánh dấu").tag(EventFeedback?.none)
                        ForEach(EventFeedback.allCases, id: \.self) { Text($0.title).tag(Optional($0)) }
                    }
                    .font(.caption)
                }
            }
            if !model.rows.isEmpty { Button("Xóa nhật ký", role: .destructive) { showErase = true } }
        }
        .padding(15)
        .background(.background, in: RoundedRectangle(cornerRadius: 16))
    }
}

private struct CameraSurface: UIViewRepresentable {
    let view: RTCMTLVideoView
    func makeUIView(context: Context) -> UIView { view }
    func updateUIView(_ uiView: UIView, context: Context) {}
}

private extension FeedState {
    var title: String {
        switch self {
        case .waiting: return "Chờ nguồn"
        case .connecting: return "Đang kết nối"
        case .live: return "Trực tiếp"
        case .reconnecting: return "Đang kết nối lại"
        case .unavailable: return "Không thể quan sát"
        }
    }
}

private extension EventKind {
    var title: String {
        switch self {
        case .lost: return "Mất hình"
        case .restored: return "Hình đã trở lại"
        case .motion: return "Phát hiện chuyển động"
        case .dim: return "Hình không đủ rõ"
        case .cry: return "Có thể có tiếng khóc"
        case .test: return "Thông báo thử"
        }
    }
}

private extension EventFeedback {
    var title: String {
        switch self {
        case .correct: return "Đúng"
        case .incorrect: return "Báo nhầm"
        case .unknown: return "Không rõ"
        }
    }
}
