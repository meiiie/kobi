# Kết quả kiểm thử ngày 18/11/2026

## Bản Windows phân tích video

Đã kiểm tra gói `KoBi-Video-Windows-x64.zip` trên Windows x64, Intel Core i7-11800H. Gói mang sẵn Node, worker LiteRT và hai mô hình. Chrome phát MP4 H.264 tốc độ 1×. Bài kiểm tra dương ghép chuyển động người nhảy từ TensorFlow với bản ghi âm tiếng khóc ESC-50 `1-60997-B-20.wav` để kiểm tra hai đường xử lý. Đây là hai bản thu riêng. Phiên từ gói ZIP nhận 4 kết quả âm thanh, 10 kết quả điểm khớp và đúng một sự kiện tiếng khóc trong lần đo có thao tác tạm dừng và phát tiếp. Số cửa sổ nhận được phụ thuộc thời điểm thao tác. Khi tạm dừng 2,85 giây, thời gian phát giữ nguyên. Khi hết tệp, giao diện hiện **Đã phát hết**.

Đã kiểm tra thêm tệp hỏng rồi mở lại tệp hợp lệ, tệp bỏ hẳn track âm thanh, và đổi tệp giữa chừng. Với video thiếu track, bộ phát không gửi yêu cầu chấm tiếng khóc. Toàn bộ yêu cầu trong phiên phân tích tệp đều ở loopback. 15 ca Node đạt. Kiểm tra WebRTC HTTPS, ngắt và phục hồi nguồn trong bộ hồi quy đạt. Trình kiểm tra C# xác nhận cổng đăng nhập, nhắm đúng thiết bị và đọc hạn chữ ký. Đợt này chạy trên PC. Mã iOS đã bỏ màn hình giả lập, chưa build bằng Xcode và chưa triển khai lại điện thoại. [Phương pháp và kết quả so sánh mô hình](ai-research.md)

## Các lần chạy trước khi bỏ chế độ mẫu

Môi trường gồm Windows, Node.js 24.22.3, Chrome 157.0.8103.79 và Python 3.10. Kết quả áp dụng cho mã trong thư mục dự án ở thời điểm bàn giao.

| Kiểm tra | Kết quả | Phạm vi |
|---|---|---|
| `node --test` | PASS, 9 ca | Trạng thái hình mới và hình cũ, bỏ callback phiên cũ, phục hồi sau gián đoạn, thiếu sáng, lọc điểm khóc, lưu/xóa nhật ký, vai trò và hợp đồng HTTP. |
| Bản demo Chrome | PASS | Truyền WebRTC bằng cảnh mẫu. Khi dừng khung mới, WebRTC vẫn kết nối và màn hình báo mất hình đúng một lần. Khi phát lại, màn hình phục hồi. Có kiểm tra cảnh tối, vùng chuyển động mặc định, sự kiện âm thanh mẫu, thông báo, phát lại clip, lọc, lưu phản hồi, xóa nhật ký và chiều rộng 390 px. |
| Kết nối HTTPS và YAMNet trong Chrome | PASS | Từ chối khóa sai vai trò. Hai trang truyền camera và mic giả lập với hai khóa riêng. Mô hình trả điểm qua API. Máy xem báo mất hình khi nguồn rời và phục hồi khi nguồn kết nối lại. |
| YAMNet từ tệp | PASS | Chạy mô hình thật trên hai cửa sổ PCM mẫu từ WAV im lặng. Mỗi cửa sổ trả về một điểm hữu hạn trong khoảng 0–1. |
| Cấu trúc iOS | PASS tĩnh | Parse cú pháp 11 tệp Swift, project OpenStep, scheme, package path và khai báo quyền trong plist. Tệp WebRTC M157 tải về khớp SHA-256 của package. |
| Xcode và `swift test` trên Windows | BLOCKED | Lượt kiểm tra cục bộ chạy trên Windows. Kết quả trên runner macOS được ghi bên dưới. |
| iPad và camera đang gắn | HOÃN | Chưa xin quyền camera, mic hoặc mạng trên iPad thật. Chưa thực hiện phép đo Wi-Fi, nhiệt, độ trễ, góc nhìn hoặc độ chính xác ngoài hiện trường. |

Bài kiểm tra Chrome chạy với `python tools/browser-check.py --https --model <đường dẫn tflite> --screenshots .local/screenshots`. Hai ảnh đầu ra là `.local/screenshots/desktop.png` và `.local/screenshots/mobile.png`. Chứng chỉ gốc của hệ điều hành không thay đổi trong quá trình kiểm thử.

Nhánh nghiên cứu âm thanh web dùng một cửa sổ PCM có kích thước cố định. Bộ thu hiện dùng `ScriptProcessorNode` để chạy được trong Chrome trên máy kiểm thử, sau khi đối chiếu việc nạp AudioWorklet bị treo trên cả HTTP loopback và HTTPS. API này đã bị đánh dấu deprecated. Nhánh thử cần kiểm tra lại trên trình duyệt mục tiêu trước khi bật thường xuyên.

## Bộ Setup Windows và đo tiếng khóc

| Kiểm tra bổ sung | Kết quả | Phạm vi |
|---|---|---|
| `node --test` | PASS, 12 ca | Gồm 3 ca mới về ghép đợt khóc, đuôi chưa chấm và từ chối kết quả thiếu cửa sổ. |
| `python tools/check-windows-setup.py --archive <zip>` | PASS | Giải nén ZIP, dùng chính Node đi kèm, đọc manifest và icon. Chạy lại giữ profile, đổi IP cấp leaf mới. Kiểm chứng TLS/PFX trên loopback bằng CA sinh từ Setup. |
| Tiền kiểm IPA trên Windows | PASS với fixture | Chấp nhận gói arm64 cấu trúc mẫu. Phát hiện checksum sai và từ chối gói Simulator. |
| WAV → YAMNet → số đo theo đợt | PASS với mẫu | WAV im lặng tổng hợp 3 giây đi qua mô hình thật và công cụ báo cáo. Mẫu này kiểm tra đường dữ liệu và cách tính. |
| Workflow Xcode | PASS trên macOS | Xcode 27.1 build app cho thiết bị arm64. Bốn kiểm thử Swift đạt. IPA tải về đã qua kiểm tra Windows. |

Bộ Setup chạy thử dưới Windows PowerShell 5.1 và Node.js 24.22.3. Kiểm thử trình duyệt tự động dùng ứng viên ICE loopback với mDNS tắt trong Chrome test. Mạng Wi-Fi, Safari và iPhone 14 Pro iOS 27.0 vẫn là các ca nghiệm thu trên thiết bị thật.

## IPA native từ GitHub Actions

Một lượt build chạy trên repo riêng tư `meiiie/canh-noi` ngày 18/11/2026. Commit `61638451e954c5e583ba237a120761ec9134f8a9` dùng Xcode 27.1, build `27A9275`. Kết quả là Canh Nôi **0.1.0 (1)**, bundle `local.canhnoi.monitor` và deployment target iOS 17.0. Windows đã xác minh checksum, cấu trúc ZIP, binary iPhoneOS arm64, WebRTC framework đi kèm và trạng thái chưa ký. Nghiệm thu cài đặt và chạy trên iPhone 14 Pro vẫn cần ký và thử trên máy thật. [Lượt build đã hoàn tất](https://github.com/meiiie/canh-noi/actions/runs/44329535869)

Lượt build KoBi từ commit `f99f481c0d2e3d7610becb3146c0a4c59163155b` xuất IPA **0.1.0 (2)**. Cả 4 Swift tests đạt. Tiền kiểm Windows xác minh bundle, tên hiển thị KoBi, iPhoneOS arm64, SHA-256 và WebRTC. Luồng Windows được thử bằng phiên iPASide giả lập, gồm mở đăng nhập, trở lại KoBi và đăng xuất ngay trước khi bấm cài. Đăng nhập Apple và cài trên iPhone thật vẫn là các ca nghiệm thu riêng. [Lượt build KoBi](https://github.com/meiiie/canh-noi/actions/runs/44336232548)
