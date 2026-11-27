# KoBi · Kiểm chứng che mặt, nằm sấp và ngủ/thức trên Windows

**Kết luận triển khai.** Gói camera v6 ghi nhận được lúc mất dấu và lúc thấy lại mũi, mắt. Ba nhãn diễn giải nguyên nhân và trạng thái vẫn có sai số lớn. Chương trình rà soát riêng trên PC cho phép phát tệp thật, xem dự đoán và thời điểm lấy mẫu. Chỉ các mốc quan sát trực tiếp đã được đưa vào gói camera. [Danh mục đầy đủ bốn mô hình đang chạy](kobi-model-inventory.md)

## Mặt bị che

KoBi cần phân biệt vật che mũi hoặc miệng với bé quay đầu, hình tối hoặc mất khung. YuNet chỉ cho biết vị trí mặt. Thử nghiệm tiếp theo dùng SigLIP 2 base 224 int8 và bộ phân loại logistic có trọng số cân bằng, huấn luyện trên 210 ảnh InfAnFace. Khi đánh giá 200 ảnh test chính thức, vùng cắt lấy từ 68 điểm **do người gán**. Nhãn “occluded” của nguồn mô tả che khuất mặt nói chung. [InfAnFace](https://github.com/ostadabbas/Infant-Facial-Landmark-Detection-and-Tracking) · [Mã huấn luyện và phép đo](../tools/fit_face_occlusion.py)

| Ngưỡng nhận che | Phát hiện trong 28 ảnh bị che | Báo che nhầm trong 172 ảnh còn lại | Trả chưa rõ trên 200 |
|---|---:|---:|---:|
| 0,50 | 22 | 42 | 0 |
| 0,80, ngưỡng đối diện 0,20 | 4 | 1 | 141 |

Trên 24 ảnh lấy cách năm khung của CribHD-C, 15 thấy mũi và miệng, 5 có vật che một phần, 2 quay mặt và 2 khó phân loại. Chuỗi tự tìm đầu bằng YuNet hoặc YOLOv9 rồi đọc vùng mặt bỏ sót cả 5 ca che. Qwen nhìn toàn cảnh cũng bỏ sót cả 5, trong đó 2 ca còn được gán “thấy mũi và miệng”. Vì thế gói v6 hiển thị tín hiệu quan sát được và ghi mốc phục hồi sau một giây bám lại mũi và mắt. [CribNet và nguồn ảnh dàn dựng](https://github.com/ostadabbas/CribNet) · [Mốc tham chiếu](../tools/evaluate_crib_faces.py)

## Nằm sấp và chuyển tư thế

Ba nguồn có góc nhìn khác nhau. Ảnh CDC được cắt bỏ chú thích trước khi chấm. Bốn ảnh sấp trong CribHD-C là bốn góc/khung của **một cảnh dàn dựng**, và 900 ảnh SMaL là **300 tư thế ma-nơ-canh**, mỗi tư thế chụp trong ba điều kiện phủ. Nhãn mốc trên video lật người do người thực hiện đánh giá gán trước khi chạy Qwen. Các mốc cùng video không độc lập. [Ảnh mốc phát triển CDC](https://www.cdc.gov/act-early/milestones-in-action/6-months.html) · [Video CDC được chấm](https://commons.wikimedia.org/wiki/File:6_Month_Milestone-_Rolls_over_in_both_directions.webm) · [SMaL](https://doi.org/10.5683/SP3/C8HGRU)

| Phép thử | Kết quả KoBi |
|---|---|
| MoveNet + đầu phân loại 2D SyRIP, ngưỡng 0,90, cần ≥8/12 khớp và ≥3 khớp thân | 0/4 ca sấp CDC, 0/4 khung sấp CribHD-C. Khi xét khớp trên 900 ảnh đối chứng SMaL, 14 lần báo sấp nhầm, gồm 7 nằm ngửa và 7 nằm nghiêng. |
| SigLIP 2 + logistic, giữ toàn bộ CDC hoặc toàn bộ CribHD-C làm nguồn kiểm tra | Ở ngưỡng 0,50, bỏ sót cả bốn ca sấp khi đổi nguồn kiểm tra theo mỗi chiều. |
| Qwen3-VL-2B-Instruct Q8, ảnh độc lập | 3/4 ca sấp CDC, 0/4 khung sấp CribHD-C. Báo sấp nhầm 25/27 ảnh đối chứng SMaL, gồm 9 tư thế ở ba điều kiện phủ. |
| Qwen trên video CDC lật từ ngửa qua nghiêng tới sấp | Ở giây 1, 2 bé nằm ngửa. Ở giây 4, 5, 6, 7 bé nằm nghiêng. Ở giây 9 bé nằm sấp. Mô hình trả “sấp” ở cả bảy mốc. Trên hai khung đối chứng, nhận đúng cảnh hoa là chưa rõ, gán người lớn trong Akiyo là ngồi/đứng. |
| Trình rà soát mặc định qua bộ chọn tệp và giao diện Windows | Đọc 279 khung trong video CDC dài 9,28 giây. Lấy 15 mẫu, cả 15 trả chưa rõ về mặt và tư thế, bỏ sót lần lật. Trình phát riêng trong gói camera đã kiểm tra phát, tạm dừng, tiếp tục và xuất nhật ký bằng Chrome trên video người lớn Akiyo. |

Đã phát tiếp hai video qua Chrome từ đúng ZIP v6. Trên video CDC có 40 lần đọc mặt và 40 lần đọc khớp, trên video *Infant active sleep* có 143 lần cho mỗi bộ. Hai video đều phát tới cuối ở 1× và mỗi video có hai khung bị bỏ ở khâu hiển thị. Nhật ký video CDC có hai mốc chuyển động. Video thứ hai có mốc chuyển động, mốc âm thanh sớm và một thông báo khóc lặp lại. Video này thiếu nhãn tiếng khóc theo giây để kết luận thông báo đó đúng hay sai. [Mã phát và đọc nhật ký từ gói thật](../tools/replay_ave.py)

Qwen chạy hoàn toàn trên máy bằng llama.cpp b12676, Vulkan và RTX 3050 Ti Laptop. Một ảnh dùng tối đa 256 token thị giác, nhiệt độ 0 và tập nhãn cố định. Trung vị trên 86 ảnh là 2,87 giây, phân vị 95 là 5,44 giây. Mô hình này được giữ làm đối chứng theo yêu cầu qua `--engine qwen`. Bộ phân loại SyRIP dùng bốn lớp và thiếu lớp nằm nghiêng, một nguồn nhầm lẫn quan trọng ở góc camera trên cao. [Qwen3-VL](https://huggingface.co/Qwen/Qwen3-VL-2B-Instruct) · [Bản GGUF đã chạy](https://huggingface.co/ggml-org/Qwen3-VL-2B-Instruct-GGUF/tree/ea6a11058182570be6436b9a2e4ee7f7b49f908d) · [SyRIP](https://github.com/ostadabbas/Infant-Posture-Estimation) · [Mã chấm video](../tools/evaluate_crib_vlm.py)

## Ngủ hay thức

Dùng 408 đoạn 90 giây của 17 trẻ từ SmallSleeps, chia đều ba nhóm theo tỷ lệ thời gian thuộc trạng thái được gán nhãn. Chọn tối đa bốn đoạn mỗi trẻ, mỗi trạng thái và mỗi nhóm. Mỗi lượt huấn luyện giữ toàn bộ dữ liệu một trẻ để chấm độc lập. Cùng các đoạn đó được dùng cho RGB và RGB kết hợp chuyển động quang học. Đầu phân loại KoBi là hồi quy logistic có trọng số cân bằng trên trung bình các đặc trưng I3D. Tác giả công bố đặc trưng, giữ riêng video qua đêm gốc. [Nghiên cứu WACVW 2025](https://openaccess.thecvf.com/content/WACV2025W/CV4Small/papers/Moezzi_Classification_of_Infant_Sleep-Wake_States_from_Natural_Overnight_In-Crib_Sleep_WACVW_2025_paper.pdf) · [Dữ liệu và điều kiện nghiên cứu](https://github.com/ostadabbas/Infant-Sleep-vs-Awake-Detection) · [Mã chia tập và chấm điểm](../tools/audit_infant_vision.py)

| Trên 136 đoạn có cùng trạng thái ≥90% thời lượng | Đúng | Thức gọi nhầm ngủ | Ngủ gọi nhầm thức | Chưa rõ |
|---|---:|---:|---:|---:|
| RGB, buộc chọn nhãn ở 0,50 | 103 | 24 | 9 | 0 |
| RGB, chỉ nhận điểm ≤0,10 hoặc ≥0,90 | 51 | 7 | 1 | 77 |
| RGB + chuyển động quang học, cùng ngưỡng 0,10 và 0,90 | 68 | 8 | 5 | 55 |

Trong hai nhóm khó hơn, RGB cùng ngưỡng trả 39 đúng, 2 sai, 95 chưa rõ trên 136 đoạn thuần 80–90%, và 36 đúng, 4 sai, 96 chưa rõ trên 136 đoạn thuần 70–80%. Các ngưỡng là điểm số của mô hình. Tỷ lệ trả lời và hai chiều nhầm đều cần xuất hiện khi báo cáo độ chính xác.

**Phép thử trên 168 đoạn mới.** Trước khi đọc điểm số của nhóm này, cố định hai cách tổng hợp I3D và cặp ngưỡng 0,10/0,90. Huấn luyện mỗi đầu RGB trên 240 đoạn của 10 trẻ. Chấm trên 168 đoạn khác của cả 7 trẻ trong thư mục test của tác giả, không dùng bất kỳ trẻ nào trong số 7 để khớp hai đầu. Loại cả nội dung đã dùng ở phép đo 408 đoạn bằng mã băm. Đây là phép thử giữ riêng trẻ trong cùng bộ SmallSleeps. [Mã chọn đoạn và chấm](../tools/evaluate_sleep_holdout.py)

| Trong 56 đoạn mới có nhãn rõ, 28 ngủ và 28 thức | Đúng | Thức gọi nhầm ngủ | Ngủ gọi nhầm thức | Chưa rõ |
|---|---:|---:|---:|---:|
| RGB, trung bình đặc trưng theo thời gian | 18 | 7 | 0 | 31 |
| RGB, thêm độ lệch chuẩn và biến đổi giữa hai khối liên tiếp | 20 | 6 | 0 | 30 |

Cách tính có thêm biến đổi thời gian có thể bật trong công cụ rà soát bằng `--sleep-pooling temporal`. Trong phép đo giữ từng trẻ trên nhóm 136 đoạn nhãn rõ, cách này trả 57 đúng, 10 sai, 69 chưa rõ, gồm 9 lần gọi nhầm thức thành ngủ. Lợi ích thay đổi theo cách chia tập, nên chưa có cơ sở thay thế cách tính mặc định hoặc dùng một trong hai để thông báo cho gia đình.

Nhánh đọc video gốc dùng bộ trích xuất RGB I3D Kinetics-400 chạy bằng OpenVINO. Mỗi khối 64 khung tạo 1.024 đặc trưng. Đầu logistic dùng khi đọc tệp được khớp lại trên toàn bộ 408 đoạn sau phép đánh giá. Chỉ cho phép gán ngủ/thức sau ít nhất 90 giây liên tục đủ dữ liệu. Khi mất dấu, mất khung hoặc bộ mã hóa trễ làm rớt khối, cửa sổ tích lũy được đặt lại. Clip *Infant active sleep* dài 33,83 giây đã phát đủ 1.016 khung ở nhịp gốc và tạo 0 cửa sổ ngủ. Chưa đo độ đúng toàn chuỗi trên một đêm video gốc có nhãn. [I3D](https://github.com/v-iashin/video_features) · [Bộ trích xuất ghim phiên bản](../tools/prepare_sleep_encoder.py) · [Nguồn video ngắn](https://commons.wikimedia.org/wiki/File:Infantactivesleep.webm)

Trên cùng bốn khối 64 khung thật, riêng bước suy luận I3D FP32 mất 2,41–2,53 giây/khối trên CPU i7-11800H và 1,39–1,47 giây trên RTX 3050 Ti Laptop. Sai khác tuyệt đối lớn nhất của đặc trưng là 0,00000215. Chương trình ưu tiên GPU rời và có đường chạy CPU. Phép đo này loại thời gian giải mã, đổi kích thước và khởi tạo mô hình.

## Cách đối chiếu trên máy

Mở `KoBi-RaSoatVideo.cmd` tại gốc dự án để chọn một tệp. Hai mục “Mặt” và “Tư thế” dùng chuỗi định vị và phân loại cục bộ. Kết quả theo từng khung được ghi kèm thời điểm để xem lại. Kết quả đến muộn hơn hai giây không được gắn lên hình hiện tại. Gói phát hành Windows chứa bốn mô hình trong bản kiểm kê. Các trọng số và công cụ nghiên cứu nằm trong môi trường riêng của máy này.

```powershell
.local/analysis-venv/Scripts/python.exe tools/track_crib_video.py video.mp4 --realtime --out .local/ket-qua-video.json
.local/analysis-venv/Scripts/python.exe tools/evaluate_crib_vlm.py .local/observation-research --roll --out .local/ket-qua-lat-nguoi.json
.local/analysis-venv/Scripts/python.exe tools/test_crib_review.py
node --test
```

Ưu tiên cho lần đánh giá độc lập là video nguyên cảnh có chuyển trạng thái, góc nôi ban đêm và nhãn vật che mũi/miệng. Tách tập theo trẻ, phòng và buổi quay trước khi điều chỉnh ngưỡng. Đếm số sự kiện có thật bị bỏ sót, số báo nhầm mỗi giờ, thời gian trả chưa rõ và độ trễ tới lần hiển thị đầu tiên. Đặc trưng SmallSleeps và đầu phân loại từ SyRIP được dùng trong nhánh nghiên cứu riêng theo điều kiện của nhóm tác giả.
