# Component contract

Mẫu tương tác ở `/design` dùng chính `web/style.css` và token runtime, không một bộ mock CSS khác.

| Component | Quy tắc và trạng thái |
|---|---|
| Rail / header | KoBi + Neko Core, vai trò máy có `aria-current`; công cụ phụ xuống cuối rail. |
| State | `idle` trung tính, `connecting` trung tính, `live` xanh chỉ khi nhận khung mới, `reconnecting` hổ phách, `unavailable` đỏ, `paused` trung tính. Không animation nhấp nháy. |
| Viewport / cover | Chờ có minh họa nét riêng và một chỉ dẫn. Không ảnh nền/ảnh trẻ giả. Hình thật giữ tỉ lệ. |
| Primary action | Một nút đặc: chọn video, kết nối hoặc bắt đầu phát. Disabled không mang nghĩa đã thành công. |
| Toolbar | Nút nhẹ, `aria-pressed` cho chế độ; phóng to đẩy sang phải; ngắt mang màu đỏ. Wrap ở màn hẹp. |
| Journal | Danh sách phẳng, chấm màu có tiêu đề chữ; timestamp tabular; có rỗng, có dữ liệu, không khớp lọc. Gộp sự kiện và feedback giữ hành vi hiện có. |
| Fields | Label luôn hiện; khóa dùng password; select/date giữ điều khiển native. |
| Sheet | Native dialog, tiêu đề + đóng; nhóm bằng đường chia. QR giữ nền trắng để quét được ở cả hai theme. |
| Toast | Chỉ thông tin tạm, không che CTA; cảnh báo quan trọng ở vùng lỗi riêng. |

## Kiểm tra khi thay đổi

- Thử cả theme, focus bàn phím, Escape và reduced motion.
- Thử 320, 390, 768, 1024 và 1440 px; 200% zoom không cuộn ngang.
- Phải có ảnh màn rỗng, đang phát và sự kiện, không chỉ một hero screenshot.
- Không sửa trạng thái bằng DOM để làm ảnh trông trực tiếp; thử bằng media synthetic không có trẻ.
