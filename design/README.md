# KoBi — Quiet Instrument

Một bộ thiết kế cho công cụ quan sát ở nhà, không phải dashboard số liệu hay landing page. Phạm vi triển khai: web PC, máy xem và nguồn camera web. SwiftUI chưa thay đổi trong đợt này.

## Bản đồ

| Phần | Nguồn chuẩn |
|---|---|
| Màu sáng/đêm, kiểu chữ, bán kính, chuyển động | [foundations/tokens.css](foundations/tokens.css), dùng trực tiếp khi chạy |
| Nghiên cứu và quyết định thẩm mỹ | [research/references.md](research/references.md) |
| Lưới desktop, tablet, mobile và thứ tự nội dung | [layouts/workspace.md](layouts/workspace.md) |
| Component và trạng thái | [components/README.md](components/README.md) |
| Mẫu sống dùng CSS thật | Mở `/design` trên máy chủ KoBi — [components/index.html](components/index.html) |
| Nhật ký đánh giá nghiêm khắc | [Craft Ledger](../docs/ux-craft-ledger.md) |

## Nguyên tắc

1. Camera là nội dung chính. Kết nối và nhật ký là một cột phụ có đường chia, không xếp thẻ bo tròn lồng nhau.
2. Một hành động chính cho mỗi trạng thái: chọn video hoặc kết nối. Điều khiển phiên là nút nhẹ, ngắt dùng màu cảnh báo.
3. Màu mang nghĩa. Trung tính cho chờ; xanh cho khung mới; hổ phách cho nối lại; đỏ cho mất hình. Không chấm xanh giả để trông an tâm.
4. Khoảng trắng thay cho đổ bóng. Chỉ hộp thoại nổi và toast có bóng. Không gradient, kính mờ, biểu đồ giả, ảnh trẻ trang trí hay thẻ điểm AI.
5. Kiểu chữ Be Vietnam Pro phục vụ dấu tiếng Việt. Font nằm trong gói, không gọi Google/CDN lúc chạy.
6. Chuyển động chỉ giải thích thay đổi: 140 ms phản hồi, 220 ms xuất hiện. Tắt với `prefers-reduced-motion`.

## Ràng buộc kỹ thuật

Giữ mã định danh, khóa lưu trữ, giao thức và logic AI. Asset được khai báo tường minh trong `server.mjs`; gói Windows phải mang cả thư mục `design`. Không có framework hay bước build mới. Không dùng subagent; khảo sát, code và kiểm thử tự thực hiện theo AGENTS.md.
