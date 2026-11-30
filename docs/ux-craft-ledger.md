# KoBi · Craft Ledger (UX/UI)

Sổ tay chất lượng trải nghiệm. Điểm 1–10 tính theo người dùng thật: phụ huynh mở trên điện thoại hoặc PC, lúc tối, đang mệt. 10 nghĩa là không còn điều gì phải nghĩ. Chỉ chấm trên app đang chạy (cảnh thử, không có trẻ), không chấm theo mã nguồn.

Cách chấm: bắt đầu từ 10, trừ điểm cho mỗi lần người dùng phải đoán, phải đọc lại, bị chặn, hoặc thấy lời nhắn trái với thực tế. Không làm tròn lên cho đẹp số.

## Điểm hiện tại (30/11/2026, sau PR #4–#9)

| Bề mặt | Trước (#4–#7) | Sau (#8–#9) | Còn thiếu (lý do còn bị trừ điểm) |
|---|---|---|---|
| Ghép QR trên PC | 6 | 6 | Không đổi. Phải mở 2 tab QR, chứng chỉ lần đầu trên iOS vẫn 3–5 bước, chưa có trạng thái "điện thoại đã quét". |
| Camera nguồn (điện thoại) | 6 | 6 | Đã có Wake Lock (#7) nhưng mới thử trên Chrome, chưa thử iPhone/iPad thật nên chưa cộng điểm. |
| Xem trên PC | 7 | 7 | Thanh công cụ vẫn 6 nút ngang hàng, chưa nhóm. Nút đã có phản hồi nhấn (scale .97, 95 ms). |
| Xem trên điện thoại (Safari) | 6 | 7 | Sự kiện AI, phản hồi và nút AI của PC Hub đã đồng bộ qua relay (#8, mỗi 2 giây). Chưa thử nút bật/tắt AI vì máy thử không có mô hình. Chưa thử Safari thật. |
| Mất mạng / nối lại | 6 | 6 | Chưa làm dải trạng thái riêng. Thông báo vẫn là chữ trong khung kết nối. Chưa đo Wi-Fi rớt thật. |
| Chọn vùng | 6 | 6 | Toast hướng dẫn đã tắt ngay khi kéo xong. Vẫn chưa có tay nắm để chỉnh vùng. |
| Ghi 8 giây | 6 | 6 | Không đổi. Chưa có vòng tiến độ, chưa báo khi bản ghi vượt 2,5 MB. |
| Nhật ký | 6 | 7 | Gộp sự kiện cùng loại liền nhau trong 2 phút ("×4", khoảng giờ); chấm điểm áp cho cả nhóm. 9 thẻ còn 5 trên cảnh thử. Thẻ vẫn khá cao. |
| Cài đặt | 6 | 6 | Không đổi. |
| Hướng dẫn | 6 | 6 | Ẩn phím tắt trên màn cảm ứng (`pointer: coarse`). Thay đổi nhỏ, không đủ để lên điểm. |
| Chuyển động / micro-interaction | 4 | 5 | Có một hệ chuyển động chung, lấy cảm hứng GravityHub (ease-out-expo, 140/220 ms): hộp thoại, toast, màn che, thẻ mới, nút nhấn. Đã tôn trọng `prefers-reduced-motion`. Chưa có chuyển cảnh chờ → nối → trực tiếp. |

Trung bình sau: 6,2/10 (68/11, trước đó 6,0). Ứng dụng đã dùng được và nói thật, nhưng chưa tinh tế.

## Đã làm

- #4: cắt copy dài, ẩn khung kết nối khi đang có phiên, sửa hộp QR bị tràn trên điện thoại.
- #5: máy xem web trên LAN tự đi qua relay của PC Hub; khóa được nhớ khi tải lại trang (sessionStorage, tab đóng thì mất); lỗi mạng hiện bằng tiếng Việt.
- #6: chỉ chấm điểm sự kiện do mô hình phát hiện; ghi 8 giây có đếm ngược; sửa bước 1 của Hướng dẫn.
- #7: giữ màn hình camera nguồn sáng khi phát (Wake Lock), nhả khóa khi ngắt.
- #8: máy xem qua relay nhận sự kiện AI, phản hồi và lệnh bật/tắt AI từ `/api/hub/sync`.
- #9: hệ chuyển động chung + `prefers-reduced-motion`; gộp sự kiện lặp; toast chọn vùng tắt đúng lúc; ẩn phím tắt trên màn cảm ứng; tách nhóm Phóng to/Ngắt sang phải, Bật tiếng/Phóng to nhẹ hơn.

## Tiếp theo (theo mức khác biệt cho người dùng)

1. Dải trạng thái kết nối riêng (thay cho chữ trong khung kết nối) và chuyển cảnh chờ → nối → trực tiếp cùng nhịp 220 ms.
2. Thử Wake Lock và xem qua relay trên iPhone/iPad thật khi có camera.
3. Tay nắm chỉnh vùng; vòng tiến độ khi ghi 8 giây.
4. Thẻ nhật ký thấp hơn trên điện thoại (gộp giờ và nút chấm điểm vào một hàng).
5. Ghép QR: hiện "điện thoại đã quét" để khỏi mở 2 tab.
