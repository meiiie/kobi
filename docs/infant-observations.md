# KoBi trên Windows · Kết quả ngày 18/11/2026

## Tiếng khóc trong trình phát

KoBi ghi mốc sớm bằng YAMNet. BEATs tìm tiếng khóc, tiếng nức nở hoặc tiếng thút thít trong đoạn dài hơn. Khi đủ bằng chứng lặp lại, trình phát hiện thông báo trong trang và cập nhật cùng mốc nếu đợt sớm vẫn tiếp diễn hoặc vừa xảy ra trong bốn giây. BEATs cũng có thể phát hiện một đợt YAMNet bỏ sót. Người xem có thể nghe lại video gốc và đánh dấu báo nhầm. Hai điểm số có thang riêng. [YAMNet của Google](https://github.com/tensorflow/models/tree/master/research/audioset/yamnet) · [BEATs của Microsoft](https://github.com/microsoft/unilm/tree/master/beats) · [Bản OpenVINO và đầu ra dùng trong KoBi](https://huggingface.co/manateelazycat/lzc-camera-crying-detect-assets/tree/e94e9a882443d8aa971ec7879dba673d7227ed0b)

| Bản thu có nhãn | KoBi cũ | YAMNet mới | DS-CNN chuyên tiếng khóc | BEATs | KoBi mới, ít nhất một mốc |
|---|---:|---:|---:|---:|---:|
| ESC-50, khóc, fold 4–5 | 7/16 | 16/16 | 9/16 | 16/16 | **16/16** |
| ESC-50, báo nhầm, fold 4–5 mở rộng | 0/194 | 4/194 | 4/194 | 0/194 | **4/194** |
| Donate-a-cry, nhóm A | 22/60 | 53/60 | 24/60 | 48/60 | **54/60** |
| Donate-a-cry, nhóm B lấy sau khi chốt hai bộ dò | — | 50/60 | — | 52/60 | **55/60** |
| ESC-50, báo nhầm, nhóm nguồn bổ sung sau khi chốt | — | 2/184 | — | 0/184 | **2/184** |

Mỗi kết quả đếm theo **tệp**. 16 đoạn ESC dương chỉ đến từ **5 bản ghi nguồn**. Hai nhóm Donate-a-cry dùng 120 mã đóng góp khác nhau, chọn theo thứ tự băm cố định từ bản dữ liệu đã làm sạch. Mã đóng góp không xác minh được danh tính của từng trẻ. Các nhóm đối chứng lấy tối đa hai nguồn khác nhau cho mỗi lớp và mỗi fold. Trong đúng 16 đối chứng của phép đo cũ, KoBi mới báo nhầm một. Bốn đối chứng nhầm trong nhóm 194 có nhãn mèo, ếch, hắt hơi và cửa gỗ kêu. [ESC-50](https://github.com/karolpiczak/ESC-50/tree/33c8ce9eb2cf0b1c2f8bcf322eb349b6be34dbb6) · [Donate-a-cry](https://github.com/gveres/donateacry-corpus/tree/6baf5aca0460964ad072653585837f968a87c2af)

Cấu hình sớm được chọn trên 24 đoạn khóc và 293 đối chứng ở fold 1–3, với ngân sách báo nhầm tối đa 1% trên tập chọn. YAMNet dùng cửa sổ 0,975 giây, bước 0,4875 giây, ngưỡng vào 0,10. Tám lần liên tiếp ≤0,04 kết thúc đợt. Mô hình DS-CNN int8 dùng đúng log-mel, lượng tử hóa và tổng hai lớp tiếng khóc của tác giả. Ngưỡng riêng chọn trên tập phát triển là 0,30 với ba cửa sổ liên tiếp. BEATs dùng cửa sổ 2 giây, bước 0,48 giây và ít nhất hai trong ba điểm gần nhất ≥0,24 theo cấu hình công bố của tác giả. BEATs có thể ghi mốc sớm nhất sau 2,48 giây âm thanh liên tục. Mốc này khác độ trễ từ lúc tiếng khóc thực sự bắt đầu. [Trọng số và cấu hình DS-CNN](https://huggingface.co/chayuto/yamnet-cry-distill-int8/tree/7a1999feb3ccd956f33adb4dddbac78a6ab53e25) · [Cấu hình BEATs 2 giây](https://huggingface.co/manateelazycat/lzc-camera-crying-detect-assets)

## Khi trong phòng có tiếng nền

Mic thu cả tiếng bé lẫn những âm thanh xảy ra cùng lúc, chẳng hạn tiếng người nói hoặc nấu ăn. Trong bảng dưới, mỗi số ở cột cuối là số tệp có ít nhất một mốc. Ở mức 0 dB, bản ghi nguồn và tiếng nền thêm vào có cùng công suất trung bình. KoBi ghi được 35 trong 60 tệp, bỏ sót 25. Một mốc trong nhật ký có thể xuất hiện từ YAMNet trước khi đủ điều kiện hiện thông báo trong trang.

Hai bản thu DEMAND gồm năm phút chuẩn bị đồ ăn và năm phút ở phòng khách. Cả hai bộ dò đều ghi **0 mốc** trên hai bản thu liên tục. Mười phút này chưa đủ để ước lượng báo nhầm mỗi đêm. Trong bài kiểm tra nhiễu, mỗi bản thu của nhóm A được ghép với một đoạn nền có thật ở vị trí cố định. SNR là tỷ số công suất của toàn bản thu nguồn với nền bổ sung. Đây là phép đo có kiểm soát. [Dữ liệu và mô tả môi trường DEMAND](https://zenodo.org/records/1227121)

| Điều kiện, cùng 60 tệp | YAMNet | BEATs | Ít nhất một bộ dò |
|---|---:|---:|---:|
| Âm thanh gốc | 53 | 48 | **54** |
| Tiếng nguồn mạnh hơn nền thêm 10 dB | 35 | 34 | **40** |
| Hai mức ngang nhau | 26 | 24 | **35** |
| Tiếng nguồn thấp hơn nền thêm 5 dB | 21 | 18 | **27** |

Đây là khoảng hụt lớn nhất trong thực nghiệm. Với đầu ghi hiện tại, khoảng cách mic tới nôi và tiếng TV trong phòng là hai điều cần đo trên bản ghi thực địa. Chỉ nhãn thời điểm đầu và cuối đợt mới cho phép tính độ trễ, số đợt bỏ sót và báo nhầm theo giờ. Công trình của Yao dùng bản thu đời thường, ICSD cung cấp nhãn sự kiện có thời gian và các checkpoint CRNN/BEATs qua cơ chế duyệt quyền. Nghiên cứu NICU 2026 đánh giá HuBERT trong môi trường lồng ấp có suy hao âm thanh. Kết quả ở đó và chỉ số tác giả trên AudioSet thuộc các tập đo riêng. [Yao và cộng sự](https://arxiv.org/abs/2005.07036) · [ICSD](https://github.com/QingyuLiu0521/ICSD) · [Nghiên cứu NICU 2026](https://www.scitepress.org/Papers/2026/144580/144580.pdf) · [Sách về phân tích cảnh và sự kiện âm thanh](https://link.springer.com/book/10.1007/978-3-319-63450-0)

### Thử bộ lọc NVIDIA RE-USE trước hai bộ dò

Đo theo cặp trên đúng 60 bản phối 0 dB ở hàng trên. Hai nhánh nhận cùng PCM mono 16 kHz. Một nhánh đọc bản trộn gốc, nhánh kia đọc âm thanh sau RE-USE. Cả hai dùng cùng trọng số, ngưỡng và quy tắc ghi mốc của KoBi. Đối chứng gồm 20 đoạn 5 giây lấy cách nhau 30 giây trong hai bản ghi phòng và 20 đoạn ESC-50 thuộc năm lớp mèo, chó, cười, ho, hắt hơi.

| Kết quả, tính theo tệp | Nghe bản gốc | Nghe sau RE-USE | Ít nhất một trong hai nhánh |
|---|---:|---:|---:|
| Có tiếng khóc, ghi được mốc | 35/60 | 15/60 | 38/60 |
| Có tiếng khóc, đạt điều kiện hiện thông báo | 24/60 | 10/60 | 27/60 |
| Chỉ có tiếng phòng, ghi mốc nhầm | 0/20 | 0/20 | 0/20 |
| Âm thanh đối chứng ESC-50, ghi mốc nhầm | 2/20 | 0/20 | 2/20 |

RE-USE tìm thêm 3 tệp, đồng thời làm mất mốc trên 23 tệp mà nhánh gốc nhận được. Hai mốc nhầm ở nhánh gốc là tiếng mèo và hắt hơi. Cả hai nhánh có 0/40 tệp đối chứng đạt điều kiện hiện thông báo. Khi chỉ có tiếng phòng, mức âm RMS gộp trên 100 giây đã giảm 3,19 dB. Phép đo này chỉ phản ánh mức âm ở những đoạn không có tiếng khóc.

Trên RTX 3050 Ti Laptop 4 GB, tổng thời gian lọc 615,06 giây âm thanh là 478,85 giây, gồm lần chạy đầu, chuyển dữ liệu lên GPU và về CPU. Có 29/100 tệp mất nhiều thời gian xử lý hơn thời lượng tệp. Nhánh phát hành tiếp tục đọc âm thanh gốc. Cột kết hợp đếm các tệp có ít nhất một kết quả dương tính sau khi chạy hết tệp. Chưa thử kết hợp sự kiện theo thời gian trên mic hoặc đánh giá báo nhầm qua đêm.

NVIDIA công bố kết quả trên bài toán phục hồi tiếng nói. Bản được thử dùng Mamba hai chiều và đọc cả đoạn 5–7,06 giây. Tốc độ xử lý tệp và độ trễ cảnh báo khi thu mic là hai phép đo riêng. [Bản RE-USE đã ghim](https://huggingface.co/nvidia/NVIDIA-NemotronLabs-RE-USE/tree/31f82f2efad1095034492f236e8dac9239ba713b) · [Nghiên cứu của tác giả](https://arxiv.org/abs/2603.02641)

Để chạy lại, dùng `python tools/evaluate_reuse.py .local/reuse prepare .local/infant-research` từ môi trường KoBi. Đặt mã nguồn và trọng số của bản NVIDIA đã ghim tại `.local/reuse/nvidia`. Chạy `python tools/evaluate_reuse.py .local/reuse enhance .local/reuse/nvidia` trong Linux có CUDA. Phép thử dùng WSL2, PyTorch 2.5.1+cu124, Mamba 2.2.4, causal-conv1d 1.5.0.post8, FP32 và cấu hình STFT của tác giả tại 16 kHz. Từ môi trường KoBi, chạy các lệnh sau.

```powershell
python tools/evaluate_reuse.py .local/reuse score raw .local/yamnet.tflite .local/infant-research/beats-crying-2s.xml
python tools/evaluate_reuse.py .local/reuse score enhanced .local/yamnet.tflite .local/infant-research/beats-crying-2s.xml
python tools/evaluate_reuse.py .local/reuse compare
```

## Mặt, tư thế và giấc ngủ

**Mặt.** KoBi hiện trạng thái khi video không cho đủ điểm mũi và mắt. Nếu trước đó đã thấy mũi và ít nhất một mắt trong một giây, sau đó mất cả ba điểm liên tục hai giây trong khi vẫn theo được thân, KoBi ghi mốc *Mất dấu mũi và mắt*. Theo dõi được đặt lại khi mất thân, đổi vị trí đột ngột, thiếu sáng, dừng phát hoặc gián đoạn. Mốc cũng có thể do quay đầu. MoveNet chỉ trả một bộ khớp và không xác nhận đối tượng là em bé. Trong 300 ảnh ma-nơ-canh SMaL không đắp chăn, bộ dò đủ điểm thân ở 231 ảnh và đủ thêm mũi/mắt ở 176 ảnh. Với hai điều kiện có chăn, các con số lần lượt là 2/300 và 1/300 cho cả hai tiêu chí. Bộ dữ liệu đánh dấu cách phủ thân, không có nhãn mặt bị che theo thời gian. Chưa có số đo độ nhạy che mặt của KoBi. [SMaL và các điều kiện chụp](https://doi.org/10.5683/SP3/C8HGRU) · [Nghiên cứu đa cảm biến dưới chăn](https://arxiv.org/abs/2210.00662)

**Tư thế.** Chạy SSD-MobileNet BabyWatcher thật bằng ONNX Runtime trên 900 ảnh màu SMaL. Mỗi tư thế trong số 300 tư thế có ảnh chụp ở ba điều kiện chăn. Với ngưỡng 0,50, trong ảnh không đắp chăn, bộ dò gán đúng 75/100 tư thế ngửa và gán nhầm **153/200 tư thế nghiêng thành ngửa**. Với hai điều kiện đắp chăn, số gán nhầm nghiêng thành ngửa là 54/200 và 106/200. SMaL chỉ có ngửa, nghiêng trái và nghiêng phải, nên chưa đo được độ nhạy nằm sấp. Tác giả BabyWatcher mô tả dữ liệu huấn luyện thu trên chính con của họ. Bộ chuyên tư thế SyRIP công bố một ma trận có 37/41 mẫu sấp đúng, từ một thí nghiệm riêng của tác giả. Những kết quả này chưa đủ để đưa nhãn *nằm sấp* vào cảnh báo tự động trên camera nhà. [BabyWatcher](https://github.com/Sho-N/BabyWatcher) · [Ma trận SyRIP do tác giả công bố](https://github.com/ostadabbas/Infant-Posture-Estimation/blob/1bd704333a4a0b2f10dd1eec10658a69778d7d8e/ckpts/3D_pose_based_model/D2syriponD2syripgt.png) · [InfAct](https://github.com/ostadabbas/Infant-Posture-based-Action-Recognition)

**Ngủ/thức.** Đã chạy phân loại logistic trên đặc trưng RGB I3D do nhóm SmallSleeps phát hành. Lấy tối đa bốn đoạn mỗi trẻ, mỗi nhãn và mỗi mức thuần trạng thái sau khi loại đặc trưng trùng theo mã nội dung. Mỗi lượt giữ nguyên một trẻ để kiểm tra và huấn luyện trên 16 trẻ còn lại. Tổng cộng 408 đoạn, 17 trẻ. Trên nhóm 90–100% của cửa sổ 90 giây, mô hình nhận đúng ngủ **59/68**, thức **44/68**. Trong nhóm 80–90% là 42/68 và 47/68. Trong nhóm 70–80% là 42/68 và 49/68. Đây là phép đo độc lập trên đặc trưng đã trích xuất, khác mô hình hai luồng trong bài báo. 24/68 đoạn thức vẫn bị gán ngủ ngay trong nhóm dễ phân biệt nhất. Vì vậy KoBi cho người xem ghi mốc ngủ/thức và xuất thời điểm để đối chiếu. [Bài báo SmallSleeps](https://openaccess.thecvf.com/content/WACV2025W/CV4Small/papers/Moezzi_Classification_of_Infant_Sleep-Wake_States_from_Natural_Overnight_In-Crib_Sleep_WACVW_2025_paper.pdf) · [Đặc trưng và điều kiện sử dụng](https://github.com/ostadabbas/Infant-Sleep-vs-Awake-Detection)

**Vật trong nôi và mặt bị che.** CribNet tách mặt nạ chăn/đồ chơi rồi đối chiếu vị trí điểm mặt. CribHD-C dùng cảnh nguy cơ được dàn dựng. Muốn đánh giá trên KoBi cần ghi rõ khoảng thời gian chăn phủ thân, che mũi/miệng, trẻ quay đầu, người lớn đi qua hoặc camera mất hình. ChildPose (11/2026) và InfantNet (10/2026) cung cấp hướng mới về ước lượng khớp ở trẻ. Việc xác định đường thở đòi hỏi bằng chứng riêng. Trong bản PC, người xem có thể ghi các mốc *Mặt bị che*, *Nằm sấp* và *Đang ngủ/thức* với nguồn ghi nhận riêng. [CribNet và mã kiểm tra che khuất](https://github.com/ostadabbas/CribNet) · [ChildPose](https://github.com/jiaka1chen/ChildPose) · [InfantNet, bản tiền công bố](https://arxiv.org/abs/2610.40467)

## Tái lập trên PC

Đã kiểm tra bản giải nén từ ZIP bằng Chrome trên Windows. Đoạn ESC `4-185575-C-20` từng bị bỏ sót được ghép với video hoa để phát qua đúng đường đọc tệp của sản phẩm. KoBi phân tích sáu cửa sổ BEATs, tạo một mốc và hiện một thông báo. Cùng hình ảnh, video không có luồng tiếng tạo 0 mốc khóc. Đã kiểm tra tạm dừng, tiếp tục, kết thúc, xuất mốc người xem và trạng thái mất dấu mặt. Có 19 kiểm thử Node đạt. Bản cập nhật này chạy cục bộ trên Windows.

Các chương trình dưới đây chỉ đọc dữ liệu nghiên cứu công khai hoặc các tệp được chọn. Dữ liệu và trọng số nghiên cứu được lưu trong `.local`, ngoài gói phát hành. Các lệnh chạy từ gốc dự án. Dùng Python có NumPy, LiteRT, imageio-ffmpeg, OpenVINO 2026.0.0 và kaldi-native-fbank 1.23.1 cho âm thanh. Phép đo hình dùng scikit-learn, Pillow và ONNX Runtime. `student.tflite` là `model.tflite` của bản DS-CNN ghim ở trên.

```powershell
python tools/cry_corpus.py .local/infant-research/corpus --esc-cache .local/media-check
python tools/evaluate_cry.py .local/infant-research/scores.json .local/infant-research/rules.json --calibrate --corpus .local/infant-research/corpus --teacher .local/yamnet.tflite --student .local/infant-research/student.tflite
python tools/evaluate_cry.py .local/infant-research/scores.json .local/infant-research/rules.json
python tools/evaluate_beats.py .local/infant-research --yamnet .local/yamnet.tflite
python tools/cry_corpus.py .local/infant-research/replication --replication
python tools/evaluate_beats.py .local/infant-research --corpus .local/infant-research/replication --yamnet .local/yamnet.tflite
python tools/evaluate_room_audio.py .local/infant-research .local/yamnet.tflite --beats .local/infant-research/beats-crying-2s.xml
py tools/evaluate_posture.py .local/infant-research --pose-worker .local/KoBi-Video-PC/KoBi-Video/runtime/analysis/kobi-model.exe --movenet .local/media-check/lightning.tflite
py tools/audit_infant_vision.py .local/infant-research/features
```
