# KoBi · Hồ sơ mô hình cho chuyên gia

**Neko Core · Windows x64 · giao thức video v7.** Đơn vị đánh giá là gói phát video và nhận WebRTC trên PC. App iOS hiện làm nguồn hoặc thiết bị xem. Bốn mô hình dưới đây thực thi trên CPU Windows. Tệp và camera dùng chung quy tắc quyết định. [Báo cáo vận hành và cấu hình máy](live-camera-validation.md)

| Mô hình đang dùng | Đầu vào và cách chạy | Đầu ra đến người dùng | Kết quả có thể kiểm tra |
|---|---|---|---|
| Google YAMNet, MobileNet v1 huấn luyện trên AudioSet | PCM mono 16 kHz, 15.600 mẫu, bước 7.800. LiteRT. Chọn lớp *Baby cry, infant cry* trong 521 lớp | Ghi mốc sớm từ 0,10. Tám cửa sổ liên tiếp ≤0,04 kết thúc đợt | 50/60 tệp khóc Donate-a-cry nhóm B có mốc. 2/184 tệp đối chứng ESC-50 bổ sung có mốc nhầm. [Nguồn YAMNet](https://github.com/tensorflow/models/tree/master/research/audioset/yamnet) |
| Microsoft BEATs iter3+ AS2M fine-tuned, bản OpenVINO 2 giây của LZC | PCM mono 16 kHz → 198 × 128 Kaldi filterbanks. Bước 480 ms. Worker C++17, OpenVINO 2026.0, bốn luồng. Bản chuyển đổi lấy điểm lớn nhất trong *Whimper*, *Baby cry, infant cry*, *Crying, sobbing* | Ít nhất 2/3 cửa sổ ≥0,24 để hiện thông báo trong trang, kèm nhãn quy nguồn hình ảnh (`inFrame` / `multiFace` / `unknown`, không bao giờ chặn cảnh báo âm thanh). Có thể bắt đợt mà YAMNet bỏ sót | Hai nhánh chạy qua WebRTC trên AVE báo trong khoảng nhãn 13/16 video, hai lần muộn, một lần bỏ sót. Trong 18 video đối chứng có 0 thông báo. Trên 18 đối chứng khác phòng v7: 17/17 vẫn báo khóc, 0/17 gán nhầm `inFrame`. [BEATs](https://github.com/microsoft/unilm/tree/master/beats) · [Bản chuyển đổi cụ thể](https://huggingface.co/manateelazycat/lzc-camera-crying-detect-assets/tree/e94e9a882443d8aa971ec7879dba673d7227ed0b) |
| OpenCV Zoo YuNet 2023mar (đa tỉ lệ thích ứng `640→320/640`) | Khung `640 × 640` RGB từ trình duyệt (hoặc vùng chọn). Hạ mẫu `2×2` chạy `320 × 320` 4 hướng trước; chỉ chạy dự phòng `640 × 640` khi trả 0 mặt. OpenVINO FP32, hai luồng, ngưỡng 0,90, gộp hộp IoU 0,30 | Hộp mặt, trạng thái nhiều mặt hoặc mất dấu, và tín hiệu quy nguồn tiếng khóc. Chưa định danh được bé trong cảnh có người chăm sóc | InfAnFace test **170/200** ở IoU ≥0,50 (tăng từ 137/200; che một phần 24/28), CribHD-C toàn khung **6/15** (gấp đôi), 24 khung AVE **17/24**, COCO128 đối chứng **0/33 dev và 0/32 test**. [Mô hình](https://github.com/opencv/opencv_zoo/tree/48b10fa505aeb51fbd127fc60a5c660040e823b7/models/face_detection_yunet) · [Chi tiết đánh giá](face-localization.md) |
| Google MoveNet SinglePose Lightning int8 v1 | RGB letterbox 192 × 192, LiteRT, hai luồng. 17 điểm 2D. Giữ khớp từ 0,35, cần ít nhất năm khớp và ba trong bốn vai/hông | Vẽ điểm và theo dõi thân. Sau ≥1 giây thấy mũi và mắt, mất cả ba điểm mặt ≥2 giây trên cùng đường theo dõi có thể sinh mốc. Thời gian gián đoạn >0,8 giây hoặc thay đổi tâm thân >15% xóa tích lũy | Hình nghiêng, chăn phủ thân và người lớn cùng khung làm giảm khả năng bám đúng đối tượng. Mốc mất điểm không có nhãn nguyên nhân che mặt. [Trọng số](https://www.kaggle.com/models/google/movenet/tfLite/singlepose-lightning-tflite-int8/1) · [Mã theo dõi](../web/pose.mjs) |

Xem [đối chiếu mô hình ngày 25/11/2026](model-research-2026-11-25.md) cho các phép thử Laya, OCRia, phân loại ngủ/thức và quy nguồn tiếng khóc.

[Luồng nhận diện đã chọn](recognition-pipeline.md) ghi kết quả d1-2B theo ảnh, chuỗi khung và tình trạng thiếu tín hiệu miệng, cùng các bước đã triển khai và đang nghiên cứu.

### Kiến trúc và định danh

WebRTC truyền hình và âm thanh trong LAN. Trình duyệt giải mã và lấy mẫu, máy chủ Node 24.22.3 chuyển mẫu tới các worker giữ mô hình trong RAM. LiteRT 2.3.0 và OpenVINO chạy cục bộ. BEATs tái dùng bộ đệm, tensor và yêu cầu suy luận. Trong 798 cửa sổ, lõi C++ và worker Python cũ cho cùng quyết định ở hai ngưỡng. Thời gian phản hồi trung vị 96,2 và 102,9 ms theo thứ tự. Thời gian tích lũy âm thanh trước thông báo được tính riêng. [Bản đóng gói ghim SHA-256 từng tệp](../tools/windows/package-video.py) · [C++](../native/beats/main.cpp) · [Kết quả từng video](live-camera-results.csv)

### Những gì chuyên gia cần đánh giá

- **Âm thanh.** Ở 0 dB khi trộn cùng công suất với nền sinh hoạt, 35/60 tệp có mốc, 24/60 đủ để thông báo. Bộ lọc NVIDIA RE-USE làm hai con số giảm còn 15/60 và 10/60. KoBi dùng PCM gốc. Cần đếm đợt bỏ sót và báo nhầm mỗi giờ trên phòng, mic và trẻ ngoài tập phát triển. [So sánh ghép cặp](infant-observations.md)
- **Mặt.** Cần phân biệt thấy vùng mũi/miệng, vật che, quay đầu, người khác trong hình và thiếu sáng. Trên 24 khung video có vị trí mặt trẻ xác định được, YuNet khớp 15, mất 7 và chọn mặt người lớn 2. [Kiểm tra bằng video](real-video-evaluation.md)
- **Tư thế.** Cần ca nằm sấp có nhãn độc lập, cùng đối chứng nằm ngửa, nghiêng, đang được bế và nôi trống. BabyWatcher gọi 153/200 ảnh nằm nghiêng thành nằm ngửa khi ma-nơ-canh không đắp chăn. SMaL có 300 tư thế, mỗi tư thế chụp ở ba điều kiện phủ. Tập này không cho phép tính độ nhạy nằm sấp. [Phép thử](../tools/evaluate_posture.py)
- **Ngủ/thức.** Phép thử trước dùng đặc trưng RGB I3D công bố trong SmallSleeps, huấn luyện hồi quy logistic và lần lượt giữ riêng từng trẻ khi chấm. Trên nhóm nhãn rõ nhất có 24/68 đoạn thức bị gọi là ngủ. Cần đánh giá độc lập theo trẻ, tỷ lệ mô hình trả “chưa rõ”, thời gian trễ chuyển trạng thái và khả năng chạy cùng bộ trích xuất trên video gốc. [Dữ liệu của tác giả](https://github.com/ostadabbas/Infant-Sleep-vs-Awake-Detection) · [Bài báo](https://openaccess.thecvf.com/content/WACV2025W/CV4Small/papers/Moezzi_Classification_of_Infant_Sleep-Wake_States_from_Natural_Overnight_In-Crib_Sleep_WACVW_2025_paper.pdf)

### Thay đổi trong v6 và kết quả ngoài gói phát hành

KoBi ghi thêm một mốc **Đã thấy lại mũi và mắt** khi mũi và ít nhất một mắt xuất hiện liên tục một giây sau một đợt mất dấu trên cùng đường bám thân. Người xem có thể đối chiếu hai mốc trên video. Gián đoạn quá 0,8 giây, nhiều mặt hoặc tâm thân nhảy quá 15% sẽ hủy liên kết. Nếu hai người xuất hiện lần lượt ở cùng vị trí, thuật toán có thể nối nhầm. [Logic thời gian](../web/pose.mjs)

| Ứng viên đã chạy trên PC | Kết quả quan trọng cho quyết định triển khai |
|---|---|
| SigLIP 2 base, bộ phân loại che khuất huấn luyện trên InfAnFace | Khi được cung cấp vùng mặt chuẩn, ngưỡng 0,8 phát hiện 4/28 ảnh có che và báo nhầm 1/172 ảnh còn lại. Trên cảnh nôi định vị tự động, bỏ sót 5/5 ảnh che một phần. |
| MoveNet + bộ phân loại SyRIP 2D, BabyWatcher SSD-MobileNet, SigLIP 2 | MoveNet + SyRIP bỏ sót 4/4 ảnh CDC nằm sấp, báo nhầm 14/900 ảnh ma-nơ-canh ngửa hoặc nghiêng khi chỉ xét khớp. Chưa đưa các nhãn này vào thông báo. |
| Qwen3-VL-2B-Instruct Q8, llama.cpp/Vulkan | Đúng 3/4 ảnh CDC nằm sấp nhưng gọi cả bảy mốc trên một video bé lật người là sấp, trong đó sáu mốc thực sự là ngửa hoặc nghiêng. Chỉ dùng để đối chiếu khi nghiên cứu. |
| I3D RGB + hồi quy logistic, so sánh RGB + optical flow trên SmallSleeps | Trên 136 đoạn nhãn rõ của 17 trẻ được giữ riêng khi chấm, RGB trả 51 đúng, 8 sai, 77 chưa rõ. RGB + flow trả 68 đúng, 13 sai, 55 chưa rõ. Số liệu dùng đặc trưng do tác giả phát hành. |

Ở phép thử bổ sung trên 168 đoạn mới của bảy trẻ tách khỏi tập huấn luyện, nhóm nhãn rõ có 56 đoạn. RGB trả 18 đúng, 7 sai và 31 chưa rõ. Thêm biến đổi theo thời gian cho 20 đúng, 6 sai và 30 chưa rõ. Toàn bộ sáu lỗi của cấu hình sau là bé thức bị gọi thành ngủ.

PINTO YOLOv9/HFHPE, DS-CNN và NVIDIA RE-USE cũng đã được đối chiếu. Chưa đủ bằng chứng để xếp KoBi ở mức SOTA cho ba bài toán thị giác. Để so sánh công bằng, cần cùng nhãn theo thời gian, cùng cảnh đêm chưa dùng để chọn ngưỡng, số lần bỏ sót và báo nhầm mỗi giờ, tỷ lệ trả “chưa rõ” và độ trễ đến giao diện. [Thiết kế phép thử và số liệu chi tiết](visual-tracking-validation.md)
