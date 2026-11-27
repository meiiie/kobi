# KoBi · Đánh giá kỹ thuật ngày 24/11/2026

Đây là ảnh chụp trạng thái trước đợt phát triển camera trên PC. Gói v5 đã đưa bốn bộ dò vào phiên WebRTC và bổ sung worker BEATs viết bằng C++17. [Kết quả kiểm chứng sau khi triển khai](live-camera-validation.md)

KoBi hiện làm được hai việc trên hai đường chạy khác nhau. Gói Video trên Windows phát và phân tích tệp tại chỗ. App iPhone/iPad phát hoặc xem camera qua WebRTC trong mạng nhà, nhận biết mất hình và ghi nhật ký. Bốn bộ phân tích trong gói Windows chưa được nối trọn vẹn vào phiên camera trực tiếp hoặc đóng trong IPA. Đây là khoảng thiếu lớn nhất so với mục tiêu dùng hằng ngày.

## Bản nào đang có?

| Thành phần | Đã xác minh | Phần còn thiếu |
|---|---|---|
| KoBi Video cho Windows x64 | ZIP 216 MiB, giải nén khoảng 480 MiB. Tất cả tệp web, thư viện JS và máy chủ trong ZIP khớp với mã hiện tại. YAMNet ghi mốc sớm, BEATs xác nhận tiếng khóc lặp lại, YuNet dò mặt, MoveNet dò điểm khớp. | Thông báo khóc xuất hiện trong trang đang mở. Chưa có bằng chứng chạy ổn định xuyên đêm hoặc gửi cảnh báo tới điện thoại đang khóa. |
| Phiên camera LAN | HTTPS ghép một nguồn với một máy xem. WebRTC truyền hình và tiếng giữa hai đầu. Trang xem có thể yêu cầu YAMNet trên PC khi có mic. Giao diện xét khung mới để báo trực tiếp, gián đoạn hoặc phục hồi. | Các API phân tích tệp cho BEATs, mặt và tư thế chỉ nhận yêu cầu loopback. Hệ thống camera gắn tường chưa xác minh model hay ngõ RTSP/ONVIF. |
| KoBi Setup và IPA | Setup dùng C# WinForms. Nó chứa IPA KoBi 0.1.0 build 2, đúng từng byte với artifact macOS đã lưu. Kiểm tra lại trên Windows đạt cho IPA arm64 chưa ký. Ảnh chụp ở lần thử trước xác nhận app từng mở được trên iPhone 14 Pro. | Bản build 2 còn nút chạy mẫu. Trong mã iOS hiện tại, màn chạy mẫu đã được bỏ. Có bốn tệp Swift khác snapshot đã build, gồm model ứng dụng, view, dữ liệu quan sát và bài test. Chưa có IPA mới tương ứng trong gói Setup. |

Ngày 24/11, Node 24.22.3 chạy đạt **20/20** kiểm thử về phiên, máy chủ, luồng âm thanh, nhật ký và điều kiện phát hiện. Windows và Ubuntu WSL này không có Swift trong PATH. Lượt macOS tạo build 2 đã đạt **4 kiểm thử Swift** trên snapshot đó. Không có lần build hay thử điện thoại mới trong đợt rà soát này. [Báo cáo build trước](test-report.md)

Tôi cũng chạy lại kiểm tra trình duyệt từ mã nguồn. Chrome phát, tạm dừng, tiếp tục và kết thúc tệp đúng trạng thái. Hai đầu WebRTC qua HTTPS trên cùng PC từ chối khóa sai vai trò, nhận được camera và mic thử của trình duyệt, báo khi ngắt nguồn và phục hồi khi nối lại. Phép thử này kiểm tra giao thức và hành vi màn hình. Chất lượng Wi-Fi và camera vật lý vẫn cần đo trên thiết bị.

## Thư mục và trách nhiệm

```text
D:\DuAnTreEm
├── server.mjs                  HTTP(S), ghép phiên, chuyển mẫu đến mô hình
├── lib/                        Phiên phát/xem và tiến trình chạy mô hình
├── web/                        Giao diện PC, WebRTC, phát tệp, lấy mẫu hình/tiếng
├── ios/
│   ├── CanhNoi/                App SwiftUI
│   │   ├── App/                Trạng thái màn hình và vòng đời phiên
│   │   ├── Capture/            Camera và mic
│   │   ├── Transport/          Báo hiệu HTTPS và WebRTC
│   │   └── LiveView/           Hiển thị hình, trạng thái và sự kiện
│   ├── MonitorCore/            Swift Package cho logic quan sát và kiểm thử
│   ├── Configuration/          Cấu hình, quyền iOS và mã định danh
│   └── CanhNoi.xcodeproj/     Project và scheme Xcode
├── tools/                      Worker Python, công cụ nghiên cứu, benchmark và build IPA
│   └── windows/                WinForms, ký IPA, PowerShell và đóng gói Video
├── test/                       Kiểm thử của Node
├── docs/                       Thiết kế, phạm vi, nghiên cứu và kết quả
├── .github/workflows/          Workflow build IPA theo yêu cầu
└── .local/                     Gói chạy, môi trường, trọng số và dữ liệu ngoài Git
```

Tên lịch sử `CanhNoi` còn trong đường dẫn, scheme và bundle ID `local.canhnoi.monitor`. Tên hiển thị của bản phát hành là KoBi. Thư mục gốc đang dùng không phải Git checkout. Bản iOS đã build có checkout riêng dưới `.local/`. Vì vậy mã đang sửa, mã đã build và phần mềm đã cài là ba trạng thái cần đối chiếu.

Khả năng dựng lại bộ phát hành Windows còn phụ thuộc máy này. Script đóng gói đã kiểm tra checksum các trọng số và Node, nhưng yêu cầu một thư mục có sẵn worker `kobi-model.exe`. Tệp `tools/requirements-cry.txt` chỉ ghim LiteRT và NumPy. Để một người trong Neko Core có thể dựng lại bộ Video trên máy sạch, nên lưu phiên bản mã của cả PC, lệnh dựng worker cùng phụ thuộc, và checksum gói cuối trong cùng một bản phát hành. [Script đóng gói Windows](../tools/windows/package-video.py) · [Các phụ thuộc đang ghim](../tools/requirements-cry.txt)

Đây là kiến trúc chia mô-đun theo chức năng, với các ứng dụng khách và một máy chủ cục bộ. Trên iOS, `MonitorCore` tách được logic khỏi SwiftUI, phần truyền và lưu trữ. Trên PC, `web/app.mjs` (749 dòng) điều phối phát tệp, phiên LAN, mô hình, sự kiện và giao diện. `tools/windows/CanhNoiSetup.cs` (1.091 dòng) giữ cả giao diện cài đặt lẫn điều phối thiết bị. Hai tệp này là chỗ hợp lý để tách trách nhiệm khi nối thêm nguồn camera. Việc đổi toàn bộ cây thư mục sang một mẫu DDD chưa đem thêm khả năng cho người dùng. [Kiến trúc đã ghi nhận](architecture-decision.md)

## C và C++ ở đâu?

Trong mã sản phẩm và công cụ do dự án quản lý, không có đơn vị biên dịch C/C++, header C/C++ hay target CMake của KoBi. iOS dùng SwiftUI, AVFoundation, CoreVideo, renderer Metal của WebRTC và Swift Package Manager. Windows dùng JavaScript/Node cho phát–xem, C#/.NET Framework cho Setup, Python cho worker và các phép đo. `kobi-model.exe` là worker đóng gói bằng PyInstaller. Khi chạy, YAMNet và MoveNet gọi runtime LiteRT, còn BEATs và YuNet gọi OpenVINO trên CPU. WebRTC và các runtime đã có mã native ở tầng thư viện. [API C++ của WebRTC](https://webrtc.googlesource.com/src/+/refs/heads/main/api/peer_connection_interface.h) · [Script đóng gói của KoBi](../tools/windows/package-video.py)

KoBi đã giảm tải có chủ đích. Ở iOS, ứng dụng ưu tiên camera gần 720p và 20 fps nếu phần cứng hỗ trợ. Renderer lấy độ sáng trực tiếp từ mặt phẳng Y khi có thể, lấy 48 × 27 điểm tối đa khoảng năm lần/giây. Ở PC, hai bộ dò hình dùng đầu vào 192 × 192 và 320 × 320. Trình phát lấy mẫu cách nhau ít nhất 210 ms, bỏ lượt khi bộ dò đang bận. Node giữ worker sống qua nhiều lần chấm. Đây là những chỗ đã kiểm soát được khối lượng công việc và độ dài hàng đợi. [Renderer iOS](../ios/CanhNoi/LiveView/FrameRenderer.swift) · [Lấy mẫu hình trên PC](../web/pose.mjs) · [Quản lý worker](../lib/cry-classifier.mjs)

Vẫn còn chi phí có thể đo và loại bỏ. Mỗi lần xét cả mặt và thân, trình duyệt đọc hai canvas, cấp phát mảng RGB mới và gửi tổng cộng **417.792 byte** ảnh qua hai HTTP POST nội bộ. Node chuyển tiếp qua pipe. Bước tạo đặc trưng của BEATs còn chuyển 32.000 mẫu âm thanh thành danh sách Python cho mỗi cửa sổ hai giây. Đây là các vị trí để so sánh trước/sau, chưa phải bằng chứng chúng chiếm phần lớn CPU. Google khuyến nghị đo toàn ứng dụng và giảm sao chép đầu vào, Intel phân biệt tối ưu độ trễ của một luồng với tối ưu thông lượng. [BEATs trong KoBi](../tools/cry_beats.py) · [Google LiteRT](https://ai.google.dev/edge/litert/models/best_practices) · [Hướng dẫn hiệu năng OpenVINO](https://docs.openvino.ai/2025/openvino-workflow/running-inference/optimize-inference/high-level-performance-hints.html)

## Đo trực tiếp bản Windows ngày 24/11

Tôi mở gói Video đã giải nén bằng Node đi kèm, qua cổng loopback riêng, dùng Chrome 157 chọn một tệp 720p, 30 fps. Tệp dài 60 giây gồm cảnh hoa lặp và âm đơn 440 Hz. Tôi phát hai lần ở 1×, hai trang mới, cùng máy chủ, trên CPU i7-11800H có 16 luồng logic. Mục đích là đo chi phí chạy đồng thời cả bốn bộ dò. Độ nhạy tiếng khóc được chấm trên video có nhãn ở mục sau.

| Chỉ số | Lượt 1 | Lượt 2 |
|---|---:|---:|
| Khung rơi / tổng số khung video | 4/1.800 | 0/1.800 |
| CPU trung bình của tiến trình phía máy chủ, quy ra số lõi bận liên tục | 0,51 | 0,51 |
| RAM vật lý riêng của các tiến trình phía máy chủ, trung vị | 358,8 MiB | 361,0 MiB |
| Bộ nhớ riêng Windows đã cam kết cấp, trung vị | 2.495,4 MiB | 2.496,5 MiB |
| YAMNet, thời gian một yêu cầu thành công, p95 | 5,8 ms | 5,9 ms |
| MoveNet, p95 | 10,5 ms | 10,3 ms |
| YuNet, p95 | 30,0 ms | 31,1 ms |
| BEATs, p95 | 43,5 ms | 44,3 ms |

CPU và bộ nhớ được lấy ở giây 5–58, cộng Node, bốn worker và các tiến trình console đi kèm. Khoảng 360 MiB là số trang vật lý dùng riêng tại lúc lấy mẫu. Con số khoảng 2,44 GiB là bộ nhớ cam kết, một phần có thể chưa nằm trong RAM. Hai số này đều chưa tính Chrome. Mỗi lượt còn có một yêu cầu bị Chrome hủy, không có mã lỗi HTTP. Các phân vị tính từ 121–258 yêu cầu thành công cho mỗi bộ dò trong mỗi lượt. Chúng tính từ khi trình duyệt gửi yêu cầu đến lúc nhận phản hồi, chưa bao gồm thời gian đợi đủ mẫu âm thanh, đổi điểm ảnh trước khi gửi hoặc vẽ lại giao diện. Hai phút phát không đại diện cho một đêm chạy liên tục. [Số đo gốc trên máy](../.local/status-20261124/results.json)

Trong phép đo này, bước nhận kết quả BEATs ở phân vị 95 khoảng 44 ms. Còn quy tắc xác nhận phải tích lũy cửa sổ âm thanh dài hai giây và có ít nhất hai lần đạt ngưỡng. Vì vậy giảm vài mili giây suy luận không giải quyết được toàn bộ độ trễ báo khóc hoặc một cơn quá ngắn. Cần chấm cả số lần bỏ sót lẫn số lần báo nhầm khi thay quy tắc xác nhận.

## Độ chính xác ngoài mã nguồn

- Ngày 19/11, 41 video có hình và âm thanh gốc đã phát hết trong 7 phút 39 giây. Trên 16 video AVE có khoảng tiếng khóc được gán nhãn, KoBi báo đúng khoảng ở **13/16**. Một clip báo sau khi hết khoảng, hai clip không hiện thông báo. Trung vị **2,69 giây** chỉ tính 13 lần báo đúng khoảng. 18 video đối chứng có 0 thông báo. Cả 34 mã AVE có trong danh sách huấn luyện AudioSet nên số này chưa ước lượng độ nhạy ở phòng ngủ mới. [Kết quả từng video](real-video-results.csv)
- Khi trộn âm nền có công suất ngang với bản thu nguồn, **35/60** tệp có mốc khóc và **24/60** đủ điều kiện thông báo. Khi thêm bộ lọc NVIDIA RE-USE phía trước, hai kết quả còn **15/60** và **10/60**. Gói phát hành giữ âm thanh gốc. [Thực nghiệm âm thanh](infant-observations.md)
- Trên 24 khung có thể xác định mặt trẻ trong lượt phát, bộ dò khoanh đúng **15**, bỏ sót **7**, khoanh người lớn **2**. Thời gian suy luận YuNet bốn góc trên ảnh trong phép đo trước là 19,5 ms trung vị và 26,5 ms ở phân vị 95. Đo tốc độ tìm mặt và đo đúng đối tượng là hai phép kiểm tra riêng. [Thử video](real-video-evaluation.md) · [So sánh bộ dò mặt](face-localization.md)
- Nằm sấp, che mặt, ngủ/thức hiện do người xem đánh dấu. Với BabyWatcher trên ảnh ma-nơ-canh không đắp chăn, 153/200 tư thế nghiêng bị gọi là ngửa. Với thử nghiệm trên đặc trưng SmallSleeps, 24/68 đoạn thức trong nhóm nhãn rõ nhất bị gọi là ngủ. Chưa có căn cứ để chuyển hai kết quả nghiên cứu đó thành cảnh báo tự động. [Phương pháp và nhãn](infant-observations.md)

## Thứ tự ưu tiên

1. Đưa âm thanh từ **nguồn WebRTC thật vào cùng đường ghi mốc và xác nhận trên PC**. Chạy so tệp và phiên trực tiếp với cùng hình/tiếng thử. Kiểm tra ngắt–nối, mất mic, nền ồn và kênh nhận thông báo. Khi đó mới có thể nói hệ thống dùng camera đạt tính năng tương ứng với bản Video.
2. Đo trên PC theo từng công đoạn và chạy kéo dài. Trên iPhone 14 Pro, khi đến đợt nghiệm thu thiết bị, đo trễ từ camera đến màn hình, rơi khung, pin, nhiệt và hành vi khi khóa màn hình. Tách ca trong nhà ban ngày, ban đêm và ca có người bế trẻ. [Apple về rơi khung](https://developer.apple.com/library/archive/technotes/tn2445/_index.html)
3. Nếu chi phí sao chép hoặc bộ nhớ là nút thắt, thử **một worker C++** cho một nhánh đã đo, tái sử dụng bộ đệm và cùng trọng số. Giữ dữ liệu đầu vào, ngưỡng và video so sánh cố định. Chỉ thay worker sau khi đã đối chiếu tọa độ/sự kiện, p95, CPU và bộ nhớ với bản hiện tại. Swift hỗ trợ gọi C++ nếu có phần lõi thực sự cần dùng chung trên iOS. [Swift và C++](https://www.swift.org/documentation/cxx-interop/)
