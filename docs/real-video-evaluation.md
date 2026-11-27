# KoBi trên 41 video có hình và âm thanh gốc

Ngày 19 tháng 11 năm 2026, tôi phát 41 video qua nút chọn tệp của KoBi Windows, ở tốc độ 1×, tổng cộng 7 phút 39 giây. Trên 16 video AVE có tiếng khóc, người xem thấy thông báo trong lúc trẻ còn khóc ở 13 video. Khi người lớn và trẻ cùng xuất hiện, KoBi có thể khoanh người lớn.

## Người xem nhận được thông báo nào?

“Ghi mốc” là một mục trong nhật ký để xem lại. “Hiện thông báo” là dòng *Tín hiệu khóc lặp lại* thực sự xuất hiện trên màn hình khi phát video, với tùy chọn thông báo được bật.

| Video | Số video | Có mốc khóc | Có thông báo khóc |
|---|---:|---:|---:|
| AVE, có nhãn tiếng khóc và thời điểm bắt đầu, kết thúc | 16 | 15 | 14, gồm 13 trong khoảng có nhãn |
| AVE, đối chứng có tiếng nói nam/nữ, chó, mèo, chiên thức ăn hoặc xả nước | 18 | 0 | 0 |
| Wikimedia Commons, trẻ sơ sinh khóc | 1 | 1 | 1, ở giây 2,28 |
| Wikimedia Commons, trẻ bập bẹ | 2 | 1 | 0 |
| Wikimedia Commons, bé 7 tuần trong giấc ngủ động | 1 | 1 | 1, ở giây 31,15 |
| PLOS ONE, trẻ khóc | 1 | 1 | 1, ở giây 3,35 |
| PLOS ONE, trẻ cười hoặc có nét mặt trung tính | 2 | 0 | 0 |

Trong 13 video AVE được báo đúng khoảng, thời gian từ khi nhãn tiếng khóc bắt đầu đến khi người xem thấy thông báo có trung vị **2,69 giây**, dao động từ 1,60 đến 3,34 giây. Tác giả AVE đánh dấu theo giây nguyên. Nhiều đoạn đã có tiếng khóc ngay từ khung đầu nên chỉ đo được thời gian kể từ đầu đoạn. [Nhãn gốc AVE](https://github.com/YapengTian/AVE-ECCV18/blob/93f843fed72fb17394df76330df958b0c2dbde76/data/Annotations.txt)

| Ba trường hợp không báo trong khoảng có nhãn | Kết quả người xem thấy |
|---|---|
| `0D5CBzE1trY`, khóc từ giây 0 đến 2 | Ghi mốc ở 2,03 giây, hiện thông báo ở 4,80 giây, muộn 2,80 giây so với lúc kết thúc nhãn. |
| `4EK_G7Kn8yU`, khóc từ giây 0 đến 10 | Ghi mốc ở 3,19 giây. Đến cuối video vẫn chưa có thông báo. |
| `25t5NYcGAb0`, khóc từ giây 8 đến 10 | Video kết thúc trước khi KoBi ghi mốc hoặc hiện thông báo. |

Một video CDC mô tả trẻ bập bẹ có mốc khóc ở giây 15,10. Ở video tác giả mô tả bé đang ngủ, KoBi hiện thông báo ở giây 31,15. Nguồn thứ hai mô tả trạng thái của bé trong cả đoạn, chưa có người gán nhãn âm thanh riêng tại giây 31. Vì vậy kết quả này được ghi là trường hợp cần nghe lại. Các video PLOS được so theo mô tả của nhóm nghiên cứu cho từng phim S1, S2, S3. [Video CDC](https://commons.wikimedia.org/wiki/File:4_Month_Milestone-_Babbles_with_expression_and_copies_sounds_he_hears.webm) · [Video bé đang ngủ](https://commons.wikimedia.org/wiki/File:Infantactivesleep.webm) · [Phim bổ sung của PLOS ONE](https://journals.plos.org/plosone/article?id=10.1371/journal.pone.0129672#sec014)

## KoBi khoanh đúng mặt ai?

Tôi xem hai khung được gửi vào bộ dò trên mỗi video khóc AVE, tại lần lấy mẫu đầu tiên từ giây 2 và giây 7. Tôi đánh dấu điểm giữa mặt trẻ trên ảnh gốc trước khi so với tọa độ KoBi trả về. Trong 32 khung, bốn khung có nhiều trẻ, hai khung chỉ có người dẫn chương trình và hai khung khó đặt điểm. Còn **24 khung có mục tiêu xác định được**.

| Kết quả khi xét toàn ảnh | Số khung |
|---|---:|
| Một khung bao chứa điểm giữa mặt trẻ | 15/24 |
| Bộ dò trả về khung rỗng | 7/24 |
| Bộ dò chỉ khoanh người lớn | 2/24 |

Cả hai lần khoanh người lớn đều xảy ra trong video `4V3TFiHFqDc`, khi một người đàn ông bế trẻ. Tôi phát lại nguyên video và dùng chuột kéo **Chọn vùng** quanh trẻ một lần. Ở cả hai mốc, vùng chọn có trẻ trong hình nhưng bộ dò vẫn trả về khung rỗng. Phép thử phụ này không cộng vào mẫu 24 khung.

Phép chấm này kiểm tra vị trí khung bao tại hai thời điểm, với một người chấm. Tính năng tự động hiện có là tìm mặt và ghi nhận khi mất dấu mặt. Mặt bị che, nằm sấp và ngủ/thức vẫn cần người xem xác nhận. Lượt phát chưa kiểm định các tình huống đó, cảnh hồng ngoại, hoặc số lần báo nhầm mỗi đêm.

## Nguồn và cách chạy lại

- AVE gồm toàn bộ tám video khóc ở phần test và tám ở phần validation. Mỗi loại âm đối chứng lấy ba video đầu tiên trong phần test, theo thứ tự tệp nhãn. Tất cả 34 mã video đều xuất hiện trong danh sách huấn luyện `unbalanced_train` của AudioSet, nguồn dữ liệu của YAMNet. Hai mã `2gZWXqZK18E` và `-AdbnNnQaEw` còn dùng lại cùng cảnh truyền hình. Vì vậy 13/16 là kết quả phát lại trên các tệp này và có thể lạc quan khi áp dụng cho phòng ngủ mới. [Bộ AVE của tác giả](https://github.com/YapengTian/AVE-ECCV18) · [Danh sách AudioSet](https://research.google.com/audioset/download.html) · [YAMNet](https://www.tensorflow.org/tutorials/audio/transfer_learning_audio)
- Bảy video bổ sung đến từ Wikimedia Commons và PLOS ONE. Tệp CSV có URL, nhãn do nguồn mô tả và mã SHA-256 của từng tệp đã phát. Video bập bẹ định dạng OGV được chuyển mã để Chrome đọc được. Ba phim PLOS được đóng lại trong MP4 với nguyên hai luồng hình và tiếng. Cả 41 tệp giữ hình và âm thanh đi cùng nhau. Chưa xác minh bảy video bổ sung có xuất hiện dưới một dạng khác trong dữ liệu huấn luyện hay không.
- Gói `KoBi-Video-Windows-x64.zip` có SHA-256 `24943c8c1ece885dcfb47c29763e6374f0f75c5043af48ebf8abfffeb94f5cf1`. Cả 944 tệp sau giải nén trùng nội dung trong ZIP. Chrome 157 phát đến cuối cả 41 tệp. Cả bốn bộ xử lý âm thanh, tiếng khóc lặp lại, mặt và tư thế đều trả kết quả trên từng video. Trình duyệt ghi nhận rơi 4 trong 13.248 khung phát. Phạm vi chạy là máy Windows với mô hình cục bộ.
- Bộ kiểm thử quan sát thời điểm dòng thông báo xuất hiện, đọc nhật ký bằng nút xuất của KoBi và lưu khung đầu vào, tọa độ của bộ dò. CSV dùng giây tính từ đầu video. Cột `cry_alert_s` trống nghĩa là người xem không nhận thông báo khóc. Các cột `face_2s_*` và `face_7s_*` chỉ chấm ở nhóm 16 video khóc AVE. Tọa độ tham chiếu chuẩn hóa theo khung vuông 320 pixel đầu vào của bộ dò.

Mở gói KoBi trên Windows. Từ thư mục dự án, dùng Python có Requests và Playwright cùng Chrome đã cài. Thay cổng bên dưới bằng cổng thực tế nếu cần.

```powershell
python tools/prepare_ave_videos.py .local/ave-replay
python tools/replay_ave.py .local/ave-replay http://127.0.0.1:8796 .local/KoBi-Video-Face/KoBi-Video
```

Kết quả chi tiết nằm trong [bảng 41 video](real-video-results.csv).
