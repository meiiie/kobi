# Phạm vi KoBi

KoBi hỗ trợ người chăm sóc xem một nguồn camera trên mạng nội bộ. Giao diện tiếng Việt ưu tiên hình hiện tại, trạng thái quan sát và nhật ký sự kiện.

| Trạng thái | Điều người xem thấy |
|---|---|
| Chờ nguồn | Có phiên xem nhưng chưa có thiết bị phát. |
| Đang kết nối | Hai thiết bị bắt đầu phiên. Màn hình chờ khung đầu tiên. |
| Trực tiếp | Trình phát vừa có khung mới từ phiên hiện tại. |
| Đang kết nối lại | Phiên vừa đổi và đang chờ khung mới. |
| Không thể quan sát | Hình đã cũ hoặc phiên bị gián đoạn. Hình cũ bị che. |
| Hình không đủ rõ | Vẫn có khung mới. Phân tích độ sáng và độ tương phản báo hình khó quan sát. |

Web có xem toàn màn hình, âm thanh tùy quyền, chọn vùng chuyển động, nhật ký lọc theo ngày hoặc loại, đánh dấu sự kiện và xóa. Clip hình tám giây được tạo theo yêu cầu, giới hạn năm clip trong RAM của tab. App native có hai vai trò, xem toàn màn hình, âm thanh tùy quyền, kiểm tra độ rõ và chuyển động toàn khung, và nhật ký. Thông báo mất hình xuất hiện trong phiên đang mở.

Giai đoạn nghiên cứu tiếng khóc dùng YAMNet trên PC khi đã bật mic và bật kiểm tra trong trang xem. Kết quả có điểm mô hình và nằm trong nhật ký để đánh giá. Khi mở một tệp trên Windows, nhật ký hiển thị vị trí của sự kiện trong video và tùy chọn điểm khớp chạy bằng MoveNet. Thông báo từ xa, đánh giá tư thế và ước lượng ngủ/thức cần các đợt nghiệm thu riêng. Theo dõi sinh hiệu, phát hiện ngưng thở và tuyên bố phòng SIDS nằm ngoài phạm vi.
