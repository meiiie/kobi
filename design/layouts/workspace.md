# Layout contract

| Kích thước CSS | Cấu trúc |
|---|---|
| >1190 px | Rail 192 px; lề canvas 24–48 px; video co giãn + cột phiên/nhật ký 280 px; gap 32 px. |
| 1001–1190 px | Rail 166 px, cột phụ 240 px, gap 22 px. |
| 761–1000 px | Rail thành header; điều hướng vai trò ở hàng riêng; video + cột phụ 250 px. |
| ≤760 px | Một cột: video → thao tác phiên → ghi mốc → nhật ký. Không đổi thứ tự bàn phím so với DOM. |
| ≤480 px | Lề 20 px; công cụ header chỉ hiện icon có tên truy cập; mô tả xuống dòng tự nhiên. |

## Camera và nội dung

Viewport 16:10 tạo khoảng thở cho màn chờ. Video dùng `object-fit: contain`, không cắt hình gốc. Toàn màn hình dùng toàn diện tích và giữ tỉ lệ nguồn. Khi phiên LAN đã bắt đầu, khung nhập khóa ẩn như trước; trạng thái và nút ngắt vẫn ở cạnh hình.

## Chữ và nhịp

Be Vietnam Pro 400/500/600, Latin + Vietnamese offline. Tiêu đề 25–34 px; nội dung 12–14 px; metadata nhỏ hơn, không dùng cho chỉ dẫn chính. Nhịp khoảng cách 4/8/12/16/20/24/32/48 px. Bán kính 6 px cho nút, 10 px cho khung hình, 12 px cho dialog. Nét chia 1 px thay cho card shadow.

## Co giãn và truy cập

Không khóa chiều cao trang; phóng to trình duyệt phải xuống một cột thay vì cuộn ngang. Màn cảm ứng có target cao ít nhất 44 px. Dialog dùng phần tử native để giữ focus và Escape. Có skip link, focus ring rõ, trạng thái gồm chữ và dấu chấm (không chỉ dựa vào màu). Luồng nguồn trên Safari/iPad thật phải nghiệm thu riêng; viewport giả lập không thay cho thiết bị.
