# KoBi · Chọn mô hình theo chất lượng quan sát

Lượt đối chiếu kế tiếp đã thử Liquid d1-2B và dọn checkpoint Laya, OCRia, Qwen nghiên cứu. Để chạy lại bài cũ, tải đúng phiên bản trọng số ở các nguồn bên dưới. [Kết quả d1 và quyết định luồng nhận diện](recognition-pipeline.md)

**Mốc tra cứu 25/11/2026.** Mục tiêu là xác định xảy ra chuyện gì với em bé trong hình, ở thời điểm nào và trường hợp nào cần người xem lại. So sánh dưới đây ưu tiên độ đúng trên trẻ và cảnh chưa gặp. Chi phí GPU được ghi riêng. [Mô hình trong gói phát hành](kobi-model-inventory.md) · [Kết quả KoBi trước lượt này](visual-tracking-validation.md)

## Hai ứng viên được đề xuất

KoBi có bốn câu hỏi khác nhau. Vật che cần được định vị ngay nơi mũi/miệng. Nằm sấp cần hướng thân so với mặt nệm. Ngủ/thức cần diễn biến theo thời gian. Nguồn tiếng khóc cần quan hệ giữa âm thanh và trẻ xuất hiện trong hình. Một bộ quyết định có thể nhận các quan sát này rồi trả một nhãn, thời điểm bắt đầu/kết thúc và mức chưa rõ. Mô hình ngôn ngữ chỉ cần thiết khi chính cách tiếp cận đã chọn dùng nó để đọc ảnh hoặc câu hỏi. LightGBM trong thí nghiệm âm thanh–hình ảnh bên dưới hoạt động hoàn toàn bằng các đặc trưng số.

**OCRia-1.** LlamaIndex tinh chỉnh Qwen3.5-4B để chuyển ảnh trang tài liệu thành Markdown, bảng HTML và dữ liệu biểu đồ. ParseBench và olmOCR-bench đo khả năng đọc cấu trúc trang. Các phép đo đó không có nhãn mũi/miệng, lật người hay thức/ngủ. Trọng số được công khai theo giấy phép riêng, có điều kiện về sử dụng thương mại. Phép đối chiếu bên dưới dùng bản Q8 chuyển đổi từ trọng số công bố. [Thẻ mô hình](https://huggingface.co/llamaindex/OCRia-1/tree/dae83aa51ecd0a8574d415d929a4d9e79348fd2a) · [Giấy phép](https://huggingface.co/llamaindex/OCRia-1/blob/dae83aa51ecd0a8574d415d929a4d9e79348fd2a/LICENSE)

**Laya 0.5.3.** Phiên bản ngày 23/11 hỗ trợ quyết định có kiểu trên ảnh, video, âm thanh và văn bản. Cấu hình mặc định dùng bộ đọc Qwen3.5-0.8B đóng băng và đầu quyết định Vega-U. Điểm khác biệt so với sinh câu trả lời là Laya chọn trong những nhãn đã khai báo và trả `route`, `prediction_set` và `abstain`. Mức rủi ro danh nghĩa của bộ hiệu chuẩn cần được đo lại trên cảnh nôi. Đường nhận video ưu tiên bản chép lời khi phát hiện lời nói. Nếu không dùng lời nói, nó ghép mặc định bốn khung thành một ảnh. Đường này có thể bỏ qua một lần lật ngắn hoặc dựa vào tiếng người chăm sóc để trả câu hỏi về hình. Kiểm tra dưới đây đưa ảnh trực tiếp cho nhánh thị giác và tách kết quả tự động khỏi kết quả cần người xem. [Mã định tuyến đã đọc](https://github.com/NandhaKishorM/laya/blob/54c72865e4781233396a56c2db013e29ced3b43c/laya/vega.py) · [Đầu quyết định và các bộ đọc](https://huggingface.co/nandakishorm/vega-U)

## Bằng chứng theo nhiệm vụ

| Nhiệm vụ | Bằng chứng liên quan | Phép so sánh có giá trị với KoBi |
|---|---|---|
| Đúng em bé và đúng vùng mặt | InfantFace tinh chỉnh YOLO11m trên miền sơ sinh với 228 video từ 113 trẻ. Nhóm báo AP50 của bộ dò mặt tăng từ 0,87 lên 0,96 sau thích nghi miền. YOLO26 có cả checkpoint phát hiện đối tượng và checkpoint khớp. Thứ hạng COCO chưa đo nhầm người chăm sóc, góc nôi hay hồng ngoại. [InfantFace](https://arxiv.org/abs/2606.20449) · [YOLO26](https://docs.ultralytics.com/models/yolo26/) | So YOLO26m/x và YOLO11m sau khi thích nghi trên cùng nhãn mặt trẻ. Chấm riêng bỏ sót, nhầm người và lỗi sau khi mất bám. |
| Vật che mũi/miệng | CribNet kết hợp phân đoạn vật và vị trí vùng mặt. CribHD-C có cảnh nguy cơ dàn dựng. Bộ định vị giỏi có thể nội suy ra vị trí mũi dưới chăn. [CribNet](https://github.com/ostadabbas/CribNet) | Chấm trực tiếp phần mũi/miệng nhìn thấy và vùng vật che. Giữ các nhãn quay mặt, ngoài khung, tối và chưa rõ. Tính bỏ sót đợt che thực, báo nhầm và độ trễ đến lúc phát hiện/gỡ che. |
| Tư thế và lật người | Földesy và cộng sự dùng 1.510 ảnh của 50 trẻ sinh non tại hai NICU, tinh chỉnh ViTPose và dùng khớp cho bộ phân loại. Macro-F1 năm tư thế là 0,80 (KTC 95% 0,74–0,86). Tập Baby Grow đối chiếu RTMPose và ViTPose tại nhà. Jahn công bố năm checkpoint ViTPose-L huấn luyện lại trên trẻ. ChildPose bổ sung bộ nhớ video, InfantNet tập trung tuổi 6–18 tháng. [Nghiên cứu tư thế năm 2026](https://pubmed.ncbi.nlm.nih.gov/42362701/) · [Baby Grow](https://doi.org/10.3758/s13428-026-02943-z) · [Trọng số Jahn](https://zenodo.org/records/14833182) · [ChildPose](https://github.com/PediaMedAI/ChildPose) · [InfantNet](https://arxiv.org/abs/2610.40467) | Ưu tiên ViTPose-L chuyên trẻ và RTMPose-X, cùng bộ phân loại tư thế, cùng hộp cắt. Sau đó chấm cả đường tự tìm bé; đo riêng lẫn sấp/nghiêng ở lúc chuyển tư thế và độ trễ theo thời gian video. |
| Ngủ/thức | SmallSleeps có đặc trưng I3D từ video đêm tại nhà và giữ riêng video gốc. Đặc trưng của một encoder không đủ để kiểm tra encoder video khác. [SmallSleeps](https://github.com/ostadabbas/Infant-Sleep-vs-Awake-Detection) · [V-JEPA 2.1](https://arxiv.org/abs/2603.14482) · [VideoMAEv2](https://github.com/OpenGVLab/VideoMAEv2) | Giữ I3D flow và RGB+flow làm đối chứng. So V-JEPA 2.1 và VideoMAEv2 trên *cùng video gốc* có quyền dùng, giữ riêng trẻ/phòng/đêm quay. Báo tỷ lệ thức bị gọi ngủ và thời gian chưa rõ. Tách hệ thống chỉ nhìn đến khung hiện tại với hệ thống xem được khung tương lai. |
| Tiếng khóc và nguồn phát | ICSD huấn luyện phát hiện sự kiện âm thanh trẻ. Nghiên cứu TAFFC 2026 tách tiếng khóc của trẻ trong hình khỏi âm thanh xung quanh qua tín hiệu âm học, chuyển động và hình dạng miệng, công bố đặc trưng và 10 fold theo trẻ. [ICSD](https://arxiv.org/abs/2408.10561) · [TAFFC và dữ liệu](https://github.com/contactless-healthcare/Video-Audio-Fused-Infant-Cry-Detection/tree/45c708b29b66fc7bd91d5dd188b47ee3ecf146d4) | Học đầu phát hiện sự kiện trên BEATs, so với YAMNet đã học lại. Đánh giá riêng nguồn phát bằng âm thanh, hình và hai luồng ghép. Ghi cả tiếng trẻ khác, TV, người lớn, tiếng nền và tình trạng mất hình. |

ChildPose nhận hộp của trẻ từ bên ngoài, trả 17 điểm và có thể dùng tối đa sáu khung trước đó. Bộ nhớ nhìn về quá khứ phù hợp để thử theo dõi khi bé lật. Có thể so cùng checkpoint khi bật và tắt bộ nhớ để tách phần lợi ích theo thời gian. Trọng số do nhóm tác giả phát hành theo CC BY-NC 4.0 cho nghiên cứu phi thương mại. Với che mặt, cần thêm nhãn vật nào thực sự chồng lên mũi hoặc miệng. Khoảng cách từ đồ vật đến mặt và tọa độ mũi do mô hình nội suy đều thiếu bằng chứng trực tiếp về độ che. [Thẻ ChildPose](https://huggingface.co/PediaMedAI/ChildPose) · [Phương pháp CribNet](https://github.com/ostadabbas/CribNet)

## Cấu hình ưu tiên để so trên video nôi

1. **Theo đúng bé suốt đoạn quay.** Dùng bộ dò được thích nghi cho trẻ và giữ một đường theo dõi. Chấm tách ba tình huống khi người chăm sóc bế bé, khi đưa bé ra khỏi khung và khi bé quay lại.
2. **Mặt và tư thế có hai đầu ra riêng.** Đầu thứ nhất nhận vùng đầu và phân đoạn vật chồng lên mũi/miệng. Đầu thứ hai nhận vùng thân, khớp có độ tin cậy và một đoạn chuyển động vừa xảy ra. Cùng một bé có thể vừa nằm sấp vừa quay mặt sang bên để lộ mũi và miệng.
3. **Kết luận có thời điểm và chất lượng quan sát.** So bộ phân loại số trên cửa sổ nhìn về quá khứ với quy tắc thời gian hiện có. Giữ hẳn một nhóm trẻ, phòng và đêm làm tập cuối. Chọn ngưỡng trên tập phát triển. Trên tập cuối, đếm theo đợt và theo giờ, báo độ trễ từ lúc sự kiện bắt đầu, thời gian hệ thống trả chưa rõ và lỗi khi hình tối, bị khuất hay mất hẳn.

## Quy trình tái lập

Hai bộ mã hóa âm thanh đáng đối chiếu thêm là EAT-Large và SSLAM. Phép thử phù hợp là cố định đầu phân loại sự kiện, fold theo trẻ và khoảng âm thanh được nhìn trước khi phát hiện. Điểm AudioSet có thể giúp chọn ứng viên để huấn luyện. [EAT của nhóm tác giả](https://github.com/cwx-worst-one/EAT) · [Trọng số SSLAM](https://huggingface.co/ta012/SSLAM_pretrain)

Các bài chạy dưới đây dùng dữ liệu mẫu và đặc trưng công khai, xử lý trên máy. [Chấm ảnh và mốc video](../tools/evaluate_crib_decisions.py) · [Chấm LightGBM trên fold của tác giả](../tools/evaluate_cry_fusion.py)

- `evaluate_crib_decisions.py` dùng 7 mốc định trước trên cùng video CDC, 2 cảnh đối chứng và 12 ảnh búp bê CribHD-C (5 vật che, 5 thấy rõ, 2 quay mặt). Cả hai mô hình nhận cùng hình RGB cạnh dài tối đa 512 px, một trục nhận xét mỗi lần. Với OCRia Q8, lấy token đầu ở nhiệt độ 0. Khi nó nằm ngoài danh sách, chạy lại với ngữ pháp chỉ nhận các chữ cái hợp lệ và ghi nhận việc áp đặt này. Đảo toàn bộ thứ tự đáp án trên cùng ảnh để đo độ nhạy với cách hỏi. Với Laya, giữ cả lựa chọn thô và tuyến xử lý. Một video lật là một sự kiện, không phải bảy trẻ độc lập.
- `evaluate_cry_fusion.py` kiểm tra commit và fold, dùng lại mã bù giá trị thiếu, chuẩn hóa và huấn luyện của tác giả. Ba cấu hình dùng cùng cửa sổ và cùng người kiểm tra. Ma trận nhầm lẫn cho biết đang bỏ sót hay báo nhầm. Mỗi cửa sổ dài 2,5 giây, bước 1,5 giây. F1 từng cửa sổ chưa đo báo động theo giờ trong nhà.
- Tầng quyết định có thể dùng ngưỡng có độ trễ khi bật/tắt, LightGBM, hoặc bộ phân loại chuỗi được học theo nhiệm vụ. Đánh giá với đầu vào thực từ bộ quan sát và một nhánh dùng nhãn quan sát chuẩn để xác định lỗi từ định vị, trích xuất hay quyết định. Khi có hai người trong hình hoặc bằng chứng mâu thuẫn, chấm cả tỷ lệ trả chưa rõ.

## OCRia, Laya và Qwen đã thấy gì trên cùng các trường hợp?

| Dữ liệu và nhãn | Qwen3-VL-2B Q8, lượt trước | Laya 0.5.3, thứ tự gốc | OCRia-1 Q8, thứ tự gốc | OCRia-1 Q8, đảo đáp án |
|---|---:|---:|---:|---:|
| Video lật, đúng tư thế | 1/7 | 0/7, cả 7 cần xem lại | 5/7 | 3/7 |
| Người lớn và hoa, đúng “không có bé” | 1/2 | 2/2 tự động | 2/2 | 2/2 |
| Ảnh búp bê, nhận đúng vật che | 0/5 | 0/5, cả 5 cần xem lại | 5/5 | 4/5 |
| Ảnh thấy rõ mũi và miệng, nhận đúng | 4/5 | 0/5, cả 5 cần xem lại | 0/5 | 2/5 |
| Ảnh quay mặt đi, nhận đúng | 0/2 | 0/2, cả 2 cần xem lại | 0/2 | 2/2 |

OCRia gọi “vật che” trên **cả 12 ảnh** ở thứ tự gốc. Khi đảo thứ tự, 7/21 câu trả lời thay đổi, gồm hai mốc lật và năm ảnh mặt. Trong 14 trường hợp OCRia giữ câu trả lời giống nhau, vẫn có 5 lần sai. Cả 42 lượt đều tự trả chữ cái hợp lệ ngay token đầu. Định dạng hợp lệ và sự nhất quán giữa hai câu hỏi đều chưa đủ để xác nhận nội dung. Qwen trong bảng dùng prompt JSON nhận xét hai trục cùng lúc từ phép thử trước. Việc so dùng chung ảnh và nhãn, còn cách hỏi và cách mã hóa ảnh khác nhau. [Chi tiết theo mẫu](model-results-2026-11-25/vision.csv)

Laya chọn “chưa rõ” trên toàn bộ 21 trường hợp ở thứ tự gốc. Hai cảnh đối chứng được nhận tự động. Cả 19 trường hợp có nhãn mặt hoặc tư thế đều chuyển người xem lại ở **cả hai thứ tự**. Đảo đáp án làm 12/21 lựa chọn thô thay đổi, gồm hai ảnh thật sự có vật che mà lựa chọn thô đổi thành “thấy rõ”. Phải giữ cả `route` khi sử dụng kết quả. Trên CPU i7-11800H, trung vị một nhận xét ở thứ tự gốc là 7,66 giây với Laya và 20,61 giây với OCRia Q8 (21 trường hợp mỗi mô hình, tính từ lúc đã có ảnh RGB thu nhỏ, sau khi nạp mô hình, chưa tính lượt đảo). Đây là thời gian chạy cấu hình nghiên cứu trên máy này. Chưa đo GPU máy chủ hay độ trễ cảnh báo của camera bằng hai mô hình này.

## Khi có tiếng khóc, hình ảnh giúp được bao nhiêu?

Tôi huấn luyện LightGBM ba lần cho mỗi fold, lần lượt với đặc trưng âm thanh, chuyển động thân và miệng, rồi cả hai. Mỗi cấu hình có 10 fold tách theo trẻ. Macro-F1 là trung bình của 10 giá trị từng fold. Bỏ sót và báo nhầm là số cửa sổ cộng trên các fold. Nhãn dương là trẻ đang được quan sát phát ra tiếng khóc. Các cửa sổ chồng lấn, nên một đợt khóc có thể đóng góp nhiều lỗi. [Dữ liệu, cách chia và đặc trưng gốc](https://github.com/contactless-healthcare/Video-Audio-Fused-Infant-Cry-Detection/tree/45c708b29b66fc7bd91d5dd188b47ee3ecf146d4)

| Tập | Tín hiệu | Macro-F1 | Bỏ sót trên số cửa sổ dương | Báo nhầm trên số cửa sổ âm |
|---|---|---:|---:|---:|
| NEWBORN200 | Âm | 0,833 | 141/582 | 152/2.654 |
| | Hình | 0,727 | 238/582 | 293/2.654 |
| | Hình + âm | **0,862** | **119/582** | **124/2.654** |
| NICU50 | Âm | 0,739 | 1.074/2.165 | 894/19.339 |
| | Hình | 0,801 | 742/2.165 | 837/19.339 |
| | Hình + âm | **0,865** | **591/2.165** | **420/19.339** |

So với chỉ dùng âm thanh, ghép hình tăng macro-F1 ở 8/10 fold trên NEWBORN200 và 9/10 fold trên NICU50. Kết quả ủng hộ bổ sung tín hiệu hình để xác định *bé trong hình* có khóc. Bước tích hợp cần tái tạo đặc trưng từ video và mic thật, đo lại khi miệng khuất và khi có nhiều người. Phép thử ở đây bắt đầu từ đặc trưng đã trích của tác giả. YAMNet và BEATs trong bản KoBi đang phát hành vẫn trả lời câu hỏi rộng hơn là *có nghe tiếng khóc hay không*.

## Ngủ và thức trên trẻ tách khỏi tập huấn luyện

SmallSleeps thu 152 giờ ban đêm của 17 trẻ 4–11 tháng tại nhà, xây dựng đoạn dài 90 giây với nhãn hành vi. Đây là phép đo trên cả đoạn. Một hướng bổ sung là phương pháp CDRC của Huang và cộng sự, thử trên video mặt của 103 trẻ tại bốn NICU, chia điều kiện và độ tuổi khi kiểm tra. Nó cung cấp một đối chứng chuyên nhiệm vụ khi thấy rõ mặt. Đối với camera tại nhà, cần chấm riêng đêm hồng ngoại, lúc mặt khuất và lúc bé nằm yên nhưng thức. [Bài báo SmallSleeps](https://openaccess.thecvf.com/content/WACV2025W/CV4Small/papers/Moezzi_Classification_of_Infant_Sleep-Wake_States_from_Natural_Overnight_In-Crib_Sleep_WACVW_2025_paper.pdf) · [Nghiên cứu CDRC](https://pubmed.ncbi.nlm.nih.gov/38446652/)

Giữ cùng đầu hồi quy logistic, 240 đoạn huấn luyện, 168 đoạn kiểm tra thuộc 7 trẻ và ngưỡng xác suất thức ≤0,10 hoặc ≥0,90. Trong 56 đoạn có độ thuần nhãn 90% (28 ngủ, 28 thức), kết quả như sau. [Cách chọn đoạn và kiểm checksum](../tools/evaluate_sleep_holdout.py)

| Đặc trưng I3D | Đoạn đưa ra nhãn / 56 | Gọi nhầm thức thành ngủ / 28 thức | Gọi nhầm ngủ thành thức / 28 ngủ |
|---|---:|---:|---:|
| Trung bình RGB | 25 | 7 | 0 |
| RGB có chia theo thời gian | 26 | 6 | 0 |
| Chỉ chuyển động | 3 | 0 | 0 |
| RGB + chuyển động | 30 | 6 | 0 |

Trên toàn bộ 168 đoạn, RGB + chuyển động đưa ra nhãn ở 60 đoạn, gọi nhầm 12/84 đoạn thức thành ngủ và 5/84 đoạn ngủ thành thức. Trong 56 đoạn thuần nhãn nhất, thêm chuyển động cho phép trả lời nhiều hơn, nhưng vẫn có 6 lần gọi nhầm thức thành ngủ. Điểm của hai nhánh RGB cũ được tái lập trên cùng 168 đoạn với sai số dưới 2 × 10⁻¹⁵. Để thử encoder video mới và đánh giá thời điểm thức dậy, cần video gốc theo thời gian có nhãn và quyền sử dụng tương ứng.

## Chạy lại trên máy nghiên cứu

Tệp CSV cho phép xem riêng từng fold hoặc thay ngưỡng trên từng đoạn ngủ/thức. Dùng `venv` nghiên cứu với Python 3.10, PyTorch 2.9.1, Transformers 5.20.2, Laya 0.5.3, vegaml 0.19.0, LightGBM 4.7.0, scikit-learn 1.7.2, numpy 2.2.6, PyAV 17.1.0 và Pillow 12.3.0. Đường dẫn dưới đây tính từ thư mục dự án. [Tiếng khóc theo fold](model-results-2026-11-25/cry-fusion.csv) · [Điểm thức của 168 đoạn](model-results-2026-11-25/sleep.csv)

```powershell
$python = '.local/decision-research/venv/Scripts/python.exe'
& $python tools/evaluate_cry_fusion.py .local/references/mminfant --out .local/decision-research/cry-fusion.csv
& $python tools/evaluate_sleep_holdout.py .local/infant-research/features .local/observation-research/sleep-scores.json --include-flow --out .local/decision-research/sleep-rgb-flow.json
$env:HF_HUB_OFFLINE = '1'
$engine = "$env:USERPROFILE/.cache/huggingface/hub/models--nandakishorm--vega-U/snapshots/6aee375845724d2cca21d5fd5c043a028dbc1b48"
& $python tools/evaluate_crib_decisions.py laya --weights $engine --backbone Qwen/Qwen3.5-0.8B --out .local/decision-research/laya.json
$ocr = "$env:LOCALAPPDATA/KoBi/Research/OCRia-1"
& $python tools/evaluate_crib_decisions.py ocria-gguf --server .local/observation-research/qwen/llama-server.exe --weights "$ocr/OCRia-1.Q8_0.gguf" --projector "$ocr/OCRia-1.mmproj-bf16.gguf" --out .local/decision-research/ocria-q8.json
```

Laya dùng bộ đọc `Qwen/Qwen3.5-0.8B` tại `2fc06364715b967f1860aea9cf38778875588b17`. Đã xác minh SHA-256 của checkpoint OCRia gốc. Lần nạp BF16 bằng Transformers trên máy này hết bộ nhớ trước khi trả nhãn đầu tiên. Phép đo OCRia sử dụng llama.cpp b12676 trên CPU, trọng số Q8_0 và bộ mã hóa ảnh BF16, hai tệp đều khớp SHA-256 công bố. Bản Q8 và bộ mã hóa ảnh được giữ trên máy. Đã thu hồi 10,35 GB dung lượng của bản tải BF16. Trình chấm đối chiếu SHA-256 của 15 tệp ảnh/video công khai trước khi chạy. [Nguồn chuyển đổi và phiên bản](https://huggingface.co/prithivMLmods/OCRia-1-GGUF/tree/c9d9f9cab14afeca044bba5a7911ee603a613d46) · [Định danh tệp kiểm tra](model-results-2026-11-25/inputs.sha256)
