# KoBi · Craft Ledger (UX/UI)

Sổ tay chất lượng trải nghiệm. Điểm 1–10 tính theo người dùng thật: phụ huynh mở trên điện thoại hoặc PC, lúc tối, đang mệt. 10 nghĩa là không còn điều gì phải nghĩ. Chỉ chấm trên app đang chạy (cảnh thử, không có trẻ), không chấm theo mã nguồn.

Cách chấm: bắt đầu từ 10, trừ điểm cho mỗi lần người dùng phải đoán, phải đọc lại, bị chặn, hoặc thấy lời nhắn trái với thực tế. Không làm tròn lên cho đẹp số.

## Điểm hiện tại (30/11/2026, sau PR #4–#6)

| Bề mặt | Trước | Sau | Còn thiếu (lý do còn bị trừ điểm) |
|---|---|---|---|
| Ghép QR trên PC | 4 | 6 | Phải mở 2 tab QR. Chứng chỉ lần đầu vẫn là 3–5 bước trong Cài đặt iOS. Chưa có trạng thái "điện thoại đã quét". |
| Camera nguồn (điện thoại) | 4 | 6 | Nút "Bắt đầu phát" bị mờ khi đang phát mà vẫn hiện, nếu có lỗi. Chưa có giữ màn hình sáng (Wake Lock). |
| Xem trên PC | 5 | 7 | Thanh công cụ có 6 nút ngang hàng nhau, chưa có nhóm. "Bật tiếng" và "Phóng to" nặng thị giác như "Ngắt kết nối". |
| Xem trên điện thoại (Safari) | 1 | 6 | Trước đây không kết nối được khi PC đang xem. Máy xem qua relay chưa hiện sự kiện AI từ PC Hub. |
| Mất mạng / nối lại | 3 | 6 | Thông báo đúng và đã là tiếng Việt, nhưng hiện thành chữ đỏ trong khung kết nối, chưa có dải trạng thái riêng. Chưa đo trường hợp Wi-Fi rớt thật trên iPad. |
| Chọn vùng | 6 | 6 | Thông báo hướng dẫn dạng toast còn hiện cả khi đã kéo xong. Chưa có tay nắm để chỉnh vùng. |
| Ghi 8 giây | 5 | 6 | Đã có đếm ngược. Chưa có vòng tiến độ, chưa báo khi bản ghi vượt 2,5 MB và bị bỏ. |
| Nhật ký | 5 | 6 | Đã bỏ nút chấm điểm ở sự kiện hệ thống. Các sự kiện lặp ("chuyển động" ×N) chưa được gộp. Thẻ cao, phải cuộn nhiều. |
| Cài đặt | 6 | 6 | Gọn hơn sau #4. Chưa xem lại thứ tự theo tần suất dùng. |
| Hướng dẫn | 4 | 6 | Bước 1 đã khớp luồng QR. Phần phím tắt hiện cả trên điện thoại, nơi không dùng được. |
| Chuyển động / micro-interaction | 4 | 4 | Chưa làm gì. Chưa có chuyển cảnh nhất quán giữa chờ → nối → trực tiếp, chưa tôn trọng `prefers-reduced-motion`. |

Trung bình sau: khoảng 6/10. Ứng dụng đã dùng được và nói thật, nhưng chưa tinh tế.

## Đã làm

- #4: cắt copy dài, ẩn khung kết nối khi đang có phiên, sửa hộp QR bị tràn trên điện thoại.
- #5: máy xem web trên LAN tự đi qua relay của PC Hub; khóa được nhớ khi tải lại trang (sessionStorage, tab đóng thì mất); lỗi mạng hiện bằng tiếng Việt.
- #6: chỉ chấm điểm sự kiện do mô hình phát hiện; ghi 8 giây có đếm ngược; sửa bước 1 của Hướng dẫn.

## Tiếp theo (theo mức khác biệt cho người dùng)

1. Wake Lock trên camera nguồn và cảnh báo khi màn hình sắp tắt: điện thoại tự khóa là nguyên nhân mất hình phổ biến nhất.
2. Máy xem qua relay hiện sự kiện và trạng thái AI từ `/api/hub/sync`.
3. Dải trạng thái kết nối riêng (thay cho chữ đỏ), chuyển cảnh chờ → nối → trực tiếp có cùng nhịp, kèm `prefers-reduced-motion`.
4. Gộp sự kiện lặp trong nhật ký, làm thẻ gọn hơn trên điện thoại.
5. Nhóm thanh công cụ theo mục đích: quan sát (tiếng, vùng, ghi) và cửa sổ (phóng to, ngắt).
