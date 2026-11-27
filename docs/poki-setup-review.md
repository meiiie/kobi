# Khảo sát Poki Setup trên Windows

Bản tham khảo nằm ở `.local/references/poki`, commit `bc22d6f11ec158cbc2de0aa0745c1a557eca3594`. Tôi dùng ba ảnh người dùng gửi để lần từ giao diện tới mã xử lý.

| Màn hình | Hành vi trong Poki | Áp dụng cho KoBi |
| --- | --- | --- |
| Setup | Tự dò thiết bị và đọc trạng thái tài khoản. Nút chính gọi một tác vụ cài. Danh sách tiến trình chỉ xuất hiện sau khi tác vụ bắt đầu. | Một nút **Cài KoBi**. Tiến trình có năm mốc tương ứng với hoạt động thật. Một dòng chỉ rõ người dùng cần làm gì khi USB, quyền tin cậy hoặc đăng nhập chặn bước tiếp theo. |
| Phones | Lấy bản ghi lần cài trước, tính thời gian còn lại từ thời điểm profile hết hạn và cho phép gia hạn. | Hiện ngày giờ hết hạn từ kết quả iPASide sau khi cài. Dùng lại nút cài để ký lại khi cần. |
| Apple ID | Đăng nhập và hoàn tất xác minh trước khi trang Setup mở nút cài. Có tuỳ chọn giữ mật khẩu phục vụ việc tự ký lại. | KoBi mở iPASide để đăng nhập trước. Nút **Cài KoBi** hiện khi iPASide báo đã đăng nhập và có phiên dùng để ký. |

[Màn hình Setup của Poki](https://github.com/JosssphZhou/poki/blob/bc22d6f11ec158cbc2de0aa0745c1a557eca3594/desktop/app/src/screens/Setup.tsx) · [Phones](https://github.com/JosssphZhou/poki/blob/bc22d6f11ec158cbc2de0aa0745c1a557eca3594/desktop/app/src/screens/Phones.tsx) · [Apple ID](https://github.com/JosssphZhou/poki/blob/bc22d6f11ec158cbc2de0aa0745c1a557eca3594/desktop/app/src/screens/Account.tsx)

Poki tách cửa sổ Tauri khỏi phần cài bằng Rust. Lệnh cài gọi quy trình ghép thiết bị, kiểm tra Developer Mode, chọn gói, cấp profile, ký, cài và chuyển dữ liệu ghép cặp. Một kênh sự kiện riêng chuyển trạng thái từng bước về cửa sổ. Poki ghi lại hạn profile để xử lý gia hạn sau đó. [Lệnh desktop](https://github.com/JosssphZhou/poki/blob/bc22d6f11ec158cbc2de0aa0745c1a557eca3594/desktop/app/src-tauri/src/commands.rs) · [Quy trình cài](https://github.com/JosssphZhou/poki/blob/bc22d6f11ec158cbc2de0aa0745c1a557eca3594/desktop/core/src/setup.rs) · [Bản ghi gia hạn](https://github.com/JosssphZhou/poki/blob/bc22d6f11ec158cbc2de0aa0745c1a557eca3594/desktop/core/src/keeper.rs)

KoBi chỉ chuyển bước khi xác minh xong, đọc được kết quả kiểm tra hoặc nhận sự kiện thật từ iPASide. Dấu hoàn tất cuối chỉ hiện khi cả ứng dụng và thiết bị trong kết quả khớp với lượt cài. Bảng giữ nguyên vị trí các dòng khi cập nhật. Nút phản hồi bằng đổi màu ngay lúc nhấn để bàn phím và chuột đều có thể thao tác mà không phải chờ hiệu ứng. [Emil Kowalski về phản hồi và chuyển động](https://github.com/emilkowalski/skills/blob/64eb3deb9a5fbfa041faf783e0bc3fd635872e9c/skills/emil-design-eng/SKILL.md)

Setup dùng Allo Regular và Bold từ bản 1.0.3. Font được nạp riêng cho tiến trình Windows. Bản xem trên trình duyệt dùng WOFF2 được phục vụ cục bộ. Giấy phép SIL OFL 1.1 đi kèm ở `web/fonts/OFL.txt`. [Bản phát hành Allo](https://github.com/joshpuckett/allo/releases/tag/v1.0.3)
