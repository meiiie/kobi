# Kiến trúc truyền và quan sát

KoBi chọn một app native theo mô-đun và một tiến trình Node trên PC để phục vụ giao diện web và ghép cặp. Windows dùng trực tiếp bản web. App iOS/iPadOS dùng chung giao thức ghép cặp.

Hai đầu lấy mã phiên qua HTTPS rồi trao đổi offer và answer sau khi gom ICE. Media WebRTC đi giữa nguồn và máy xem. Tiến trình Node chỉ xử lý ghép cặp, trừ khi người xem bật gửi từng cửa sổ âm thanh tới bộ phân tích thử. Máy chủ giữ một lease cho mỗi vai trò và thay mã phiên khi nguồn đổi, rời đi hoặc hai đầu yêu cầu tái kết nối. Trình phân tích tệp video chỉ nghe trên loopback. Chế độ LAN yêu cầu TLS và khóa riêng cho từng vai trò. [IETF RFC 8827](https://www.rfc-editor.org/rfc/rfc8827.html)

App native chia theo tính năng. `Capture` sở hữu quyền và vòng đời AVFoundation qua WebRTC. `Transport` sở hữu HTTPS và trao đổi WebRTC. `LiveView` sở hữu trình phát và bằng chứng khung mới. `MonitorCore` chứa loại trạng thái, nhật ký và xử lý mẫu, tách khỏi Apple UI và transport để có thể chạy `swift test`. `App` khởi tạo và nối các phần. Máy xem web dùng thời điểm trình phát trình bày khung mới, còn native dựa vào khung mới được đưa đến renderer. Hai bản đo tuổi khung bằng đồng hồ monotonic.

Phiên bản đầu giữ Swift và SDK media. Nhánh đo độ sáng và chuyển động chỉ đọc mẫu luma nhỏ ở khoảng 5 Hz. WebRTC M157 do stasel phân phối, pin phiên bản và checksum trong package gốc. Trên PC, LiteRT xử lý một cửa sổ YAMNet mỗi lần khi được bật. Đề xuất thử C++ cho phần xử lý số khi profiling trên iPad xác định được nút thắt và bài đo có thể lặp. [WebRTC M157](https://github.com/stasel/WebRTC/releases/tag/157.0.0) · [Apple TN2445](https://developer.apple.com/library/archive/technotes/tn2445/_index.html)

Thiết kế dùng lại PC và iPad sẵn có trong đợt thử. Chi phí phát sinh phụ thuộc vào quyền dùng macOS/Xcode và cách chuẩn bị chứng chỉ LAN. Tình trạng camera cũ và chi phí thay thế chưa có căn cứ xác minh.
