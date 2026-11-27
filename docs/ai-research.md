# Chọn mô hình cho KoBi trên Windows · 18/11/2026

Phiên bản Windows hiện hành và kết quả kiểm tra mở rộng nằm trong [báo cáo tiếng khóc và hình ảnh](infant-observations.md). Phần bên dưới ghi lại cấu hình ban đầu, dùng làm mốc so sánh.

## Cấu hình ban đầu

| Tín hiệu | Mô hình hoặc phép đo | Hành vi trong sản phẩm |
|---|---|---|
| Âm thanh | YAMNet phân loại “Baby cry, infant cry” bằng LiteRT CPU | Lấy PCM mono 16 kHz từ tệp đang phát. Hai cửa sổ 0,975 giây liên tiếp có điểm ≥0,35 tạo một mốc trong nhật ký. Bốn cửa sổ ≤0,20 kết thúc đợt. Điểm hiển thị là điểm mô hình. |
| Hình | MoveNet SinglePose Lightning int8, ảnh RGB 192 × 192 có giữ tỷ lệ | Nút **Điểm khớp** vẽ tối đa 17 điểm. Cần ít nhất năm điểm qua ngưỡng 0,35, gồm ba trong bốn vai và hông. Hình chỉ có một bộ điểm cho một người. |
| Chuyển động, thiếu sáng | So sánh mức sáng theo vùng trên các khung mới | Dùng chung phép đo giữa video và camera. Người xem có thể chọn vùng quan sát. |
| Kết thúc, gián đoạn | Đồng hồ phát, sự kiện của trình giải mã và tuổi khung | Phân biệt tạm dừng, hết tệp, tệp lỗi và mất khung. |

Âm thanh và hình được xử lý khi phát ở tốc độ 1×. Các yêu cầu xử lý tệp chỉ được phục vụ trên PC, mỗi mô hình xử lý một đầu vào tại một thời điểm. [YAMNet](https://www.tensorflow.org/hub/tutorials/yamnet) · [MoveNet](https://www.tensorflow.org/hub/tutorials/movenet)

## Kiểm tra tiếng khóc

Dùng toàn bộ 40 bản ghi `crying_baby` của ESC-50 và 40 đối chứng. Mỗi fold lấy tệp đầu tiên theo thứ tự trong metadata cho từng lớp mưa, chó, mèo, còi, máy hút bụi, tiếng cười, máy giặt và đồng hồ báo thức. Mỗi tệp dài 5 giây, được chấm theo nhãn có tiếng khóc ở cấp tệp. Cả hai mô hình nhận cùng năm cửa sổ đầy đủ, không chồng lấn. Tổng cộng 400 cửa sổ. 0,125 giây cuối mỗi tệp nằm ngoài phép đo. Các fold gốc giữ các đoạn từ cùng bản thu trong một fold. [ESC-50 và cách chia fold](https://github.com/karolpiczak/ESC-50)

Trên fold 1–3, ngưỡng cũ 0,65 trong ba cửa sổ phát hiện 5/24 tệp dương. Thử 0,65, 0,50 và 0,35 trong hai cửa sổ được lần lượt 12, 15 và 18/24. Cả bốn cấu hình đều có 0/24 tệp đối chứng bị gắn cờ. Chốt điều kiện hai cửa sổ ở 0,35 cho lượt kiểm tra fold 4–5. Bài kiểm tra gắn nhãn cho cả tệp, nên số liệu dưới đây chỉ nói về phát hiện ở cấp tệp.

| CPU i7-11800H | Fold 1–3 phát hiện | Fold 4–5 phát hiện | Fold 4–5 báo nhầm | Thời gian xử lý cửa sổ p50 / p95 |
|---|---:|---:|---:|---:|
| YAMNet LiteRT, một luồng | 18/24 | 7/16 | 0/16 | 2,1 / 2,3 ms |
| Zipformer Small int8, hai luồng | 14/24 | 7/16 | 0/16 | 27,3 / 29,1 ms |

Cùng điều kiện quyết định, YAMNet có chi phí thấp hơn trên máy này. Zipformer được thử bằng sherpa-onnx 2.0.1 với lớp AudioSet 23. Mỗi mô hình có thang điểm riêng. Kết quả trên cửa sổ ngắn chưa đánh giá tiềm năng của Zipformer với ngữ cảnh dài hơn. Cấu hình đưa vào KoBi bỏ sót 9/16 đoạn khóc trong phần kiểm tra. Tính năng hiện ghi nhật ký để người xem đối chiếu. [Mô hình Zipformer và hướng dẫn của tác giả](https://k2-fsa.github.io/sherpa/onnx/audio-tagging/pretrained_models.html)

Để đánh giá cảnh báo gia đình cần bản thu liên tục có nhãn bắt đầu/kết thúc, tách theo hộ, thống kê bỏ sót theo đợt, báo nhầm theo giờ và thời gian từ tiếng khóc đầu tiên đến khi báo. Nghiên cứu Yao cho thấy kết quả thay đổi đáng kể khi chuyển từ âm thanh phòng thí nghiệm sang gia đình. ICSD cung cấp nhãn thời gian để mở rộng phép đo. [Yao và cộng sự](https://pmc.ncbi.nlm.nih.gov/articles/PMC9609294/) · [ICSD](https://arxiv.org/html/2408.10561v3)

## Điểm khớp, tư thế và giấc ngủ

Chạy MoveNet Lightning và Thunder int8 bằng LiteRT CPU hai luồng, cùng video người nhảy và video hoa, lấy 5 khung mỗi giây. Cả hai đều có ít nhất năm điểm tin cậy và ba điểm thân trên 21/21 khung của người nhảy, 0/25 khung của video hoa. Trên video người nhảy, Lightning p50/p95 là 5,7/6,1 ms và Thunder là 14,8/15,4 ms. Số đo tính từ lúc đưa tensor vào tới lúc lấy kết quả, chưa gồm giải mã, vẽ và trao đổi với trình duyệt. Kết quả kiểm tra khả năng chạy bộ dò. Hai video này không có nhãn vị trí khớp của trẻ. [Video đầu vào của TensorFlow](https://github.com/tensorflow/tfjs-models/tree/master/pose-detection/assets) · [Video hoa của MDN](https://interactive-examples.mdn.mozilla.net/media/cc0-videos/flower.mp4)

Tư thế nằm cần một bộ phân loại và dữ liệu có nhãn nằm ngửa, nghiêng, sấp, che khuất và nhiều người. FiDIP nghiên cứu thích nghi điểm khớp sang trẻ nhỏ, còn InfAct tách phát hiện trẻ, ước lượng tư thế và phân loại hành động. Dữ liệu sơ sinh đa cảm biến cho thấy hiệu năng phụ thuộc góc, điều kiện che khuất và tập đánh giá. Vì vậy sản phẩm hiện hiển thị điểm khớp. Chưa phát cảnh báo tư thế. [FiDIP / SyRIP](https://github.com/ostadabbas/Infant-Pose-Estimation) · [InfAct](https://github.com/ostadabbas/Infant-Posture-based-Action-Recognition) · [Nghiên cứu RGB, IR và độ sâu trên trẻ sơ sinh](https://pmc.ncbi.nlm.nih.gov/articles/PMC12373853/)

Đối với ngủ/thức, SmallSleeps đánh giá theo nhãn hành vi trên video qua đêm. Mốc chuyển động của KoBi vẫn giữ nghĩa là chuyển động nhìn thấy trong vùng chọn. Một nhánh học biểu diễn như V-JEPA 2 cần đầu phân loại, nhãn đích và đánh giá riêng trên video nôi trước khi dùng để quyết định. Tên “jev/laya” chưa xác định được repo cụ thể. [SmallSleeps](https://openaccess.thecvf.com/content/WACV2025W/CV4Small/html/Moezzi_Classification_of_Infant_Sleep-Wake_States_from_Natural_Overnight_In-Crib_Sleep_WACVW_2025_paper.html) · [V-JEPA 2 của Meta](https://ai.meta.com/blog/v-jepa-2-world-model-benchmarks/)

## Lặp lại phép đo

`tools/benchmark-media.py` đọc WAV và video cục bộ, chạy YAMNet và hai biến thể MoveNet. Đối với các bản ghi có nhãn theo thời gian, dùng `tools/evaluate-cry.mjs` để ghép sự kiện. Các tệp nghiên cứu được giữ ngoài gói phát hành. Mô hình và các bộ dữ liệu có giấy phép riêng.
