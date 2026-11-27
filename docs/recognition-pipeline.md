# KoBi · Luồng nhận diện đã chọn

**Quyết định ngày 25/11/2026.** Dùng các bộ nhận diện chuyên nhiệm vụ, kết hợp kết quả theo cùng đối tượng và thời điểm. Giữ hai đầu ra âm thanh riêng biệt: nghe thấy tiếng khóc trong phòng và có bằng chứng bé trong hình đang khóc. Mặt, tư thế và ngủ/thức có nhãn và tiêu chí đánh giá riêng. [Kiểm kê bản chạy hiện tại](kobi-model-inventory.md)

| Bước | Luồng hệ thống | Trạng thái |
|---|---|---|
| Nhận hình và tiếng | Camera LAN hoặc tệp thật → khung có dấu thời gian, âm thanh mono 16 kHz. Mất khung mới thì cập nhật trạng thái nguồn. | Đang chạy trên PC. iOS có thể làm nguồn hoặc thiết bị xem. |
| Quan sát trực tiếp | YAMNet ghi mốc tiếng khóc sớm, **SSLAM INT8** (MIT) xác nhận tiếng khóc lặp lại trong phòng ồn. YuNet `640→320/640` và MoveNet ghi nhận mặt, khớp và mất dấu. | Đang chạy trong v8. SSLAM INT8 chạy bằng worker C++17 `kobi-beats.exe --sslam-worker` (`34,4 ms`). |
| Xác định nguồn tiếng khóc | Ghép đặc trưng âm thanh, chuyển động thân và miệng theo cửa sổ thời gian. LightGBM là mô hình đối chứng để triển khai. Khi mất hình hoặc mất đối tượng, nhánh âm thanh tiếp tục hoạt động, nguồn phát ở trạng thái chưa rõ. | Đã chấm bằng đặc trưng công khai. Phần trích các đặc trưng tương ứng từ camera KoBi cần được đối chiếu đầu cuối. |
| Che mũi/miệng | Bám một bé → định vị vùng đầu → phân đoạn vật che và xác định phần mũi/miệng còn nhìn thấy. Phân biệt quay mặt, ánh sáng yếu và đối tượng ra khỏi hình. | Chọn hướng phân đoạn cho lần huấn luyện tiếp. Bản phát hành hiện ghi mất dấu và thấy lại. [CribNet](https://github.com/ostadabbas/CribNet) |
| Tư thế | Trên cùng đường bám, ước lượng khớp và hướng thân, rồi phân loại ngửa/nghiêng/sấp với các khung từ quá khứ. Ưu tiên ViTPose tinh chỉnh cho trẻ làm đối chứng. | Chưa đủ kết quả tại nhà để bật nhãn tự động. [Nghiên cứu tư thế ở hai NICU](https://pubmed.ncbi.nlm.nih.gov/42362701/) |
| Ngủ/thức | Tích lũy diễn biến theo thời gian, kiểm tra độ liên tục và chất lượng hình. Dùng RGB + chuyển động làm đối chứng. | Lượt trước gọi nhầm 6/28 đoạn thức thành ngủ trên nhóm thuần nhãn nhất. Giữ nhãn này ở công cụ nghiên cứu. [Kết quả ngủ/thức](model-research-2026-11-25.md) |

Khi tích hợp nhánh mới, cần chấm **từ tệp hoặc camera tới nhật ký**, giữ riêng trẻ, phòng và phiên quay. Ghi số đợt bỏ sót, báo nhầm mỗi giờ, độ trễ từ sự kiện đến thông báo và thời gian chưa rõ. Khi người lớn vào hình, bé mất dấu hoặc camera ngắt, không gộp bằng chứng trước và sau gián đoạn cho tới khi xác lập lại đối tượng. Đây là tiêu chí nghiệm thu cho các nhánh đang phát triển.

## Liquid d1-2B và Laya

Đã gọi trực tiếp `/v1/systemone` qua llama.cpp b12676 trên máy, với trọng số **F16 và bộ chiếu ảnh F16 chính thức**, trên CPU và RTX 3050 Ti (12 lớp chạy qua Vulkan). Đầu vào là ảnh RGB thu nhỏ cạnh dài tối đa 512 px. So sánh 21 trường hợp đã chấm Laya, thêm 27 ảnh đối chứng SMaL và 7 đoạn bốn khung cuối của cùng video lật. Mỗi câu chọn nhãn được chạy hai lần với thứ tự lựa chọn đối nhau. Tất cả là dự đoán của đầu quyết định, số token sinh ra bằng 0. [Liquid AI](https://huggingface.co/LiquidAI/d1-2B) · [Trọng số đã ghim](https://huggingface.co/LiquidAI/d1-2B-GGUF/tree/4a181094d1b6addfaa3a0956f78e7ab2aa406a0c) · [Kết quả từng trường hợp](model-results-2026-11-25/d1.csv)

| Dữ liệu | d1, thứ tự ban đầu | d1, đảo thứ tự |
|---|---:|---:|
| 7 mốc có nhãn trong một lần lật | Đúng 5/7, bỏ sót mốc sấp | Đúng 4/7 |
| 2 cảnh người lớn và hoa | Đúng 2/2 | Đúng 1/2 |
| 5 ảnh có vật che | Nhận ra 1/5 | Nhận ra 0/5 |
| 5 ảnh thấy rõ mũi và miệng | Đúng 5/5 | Đúng 4/5 |
| 2 ảnh quay mặt đi | Đúng 0/2 | Đúng 2/2 |
| 27 ảnh SMaL cùng các tư thế ngửa/nghiêng dưới ba điều kiện phủ | Báo sấp nhầm 24/27 | Báo sấp nhầm 0/27, đúng tư thế 15/27 |
| 7 mốc lật với bốn khung liên tiếp | Đúng 4/7 | Đúng 3/7 |

Trên 19 trường hợp đầu tiên có nhãn tư thế hoặc mặt, Laya chuyển cả 19 sang người xem lại. d1 trả nhãn cho từng câu, nhưng riêng ở thứ tự gốc có hai ảnh vật che bị gọi là “thấy rõ”. Không thể xếp hạng hai mô hình bằng cách tính một lần từ chối của Laya tương đương một khẳng định sai của d1. [Điểm Laya và OCRia từng mẫu](model-results-2026-11-25/vision.csv)

Phép thử bốn khung giải mã video thật bằng PyAV trên PC, gửi bốn ảnh theo thứ tự đến native API và hỏi tư thế ở ảnh cuối. Chúng được lấy cách nhau 0,25 giây và kết thúc ở cùng khung dùng cho phép thử ảnh đơn. Đầu nhận MP4 trực tiếp của bản llama.cpp này trả HTTP 500 dù có FFmpeg trên PATH. Điểm báo cáo dùng đầu nhận nhiều ảnh. Bảy mốc đều thuộc một video, còn ảnh SMaL có tư thế lặp trong các điều kiện phủ khác nhau.

## Đổi từ chọn nhiều nhãn sang hỏi có/không

Tôi thử cách dùng d1 gần với một bộ quyết định nhị phân hơn. Trong **cùng một lượt đọc ảnh**, hỏi có bé/búp bê trong hình và vật có chồng lên mũi/miệng (hoặc thân có nằm sấp) hay không. Chỉ tính dương khi cả hai điểm cùng đạt ngưỡng. Hai ngưỡng 0,50 và 0,80 dùng để mô tả đánh đổi. Chúng chưa được hiệu chuẩn trên camera gia đình.

- Ở 0,50, d1 phát hiện **1/5** ảnh vật che, báo nhầm **0/7** ảnh còn lại. Ở 0,80, nó bỏ sót **5/5**.
- Trên 27 đối chứng SMaL, câu nhị phân ở 0,50 cho **0/27 báo sấp nhầm**. Cả 27 ảnh đều vượt ngưỡng hiện diện, nên cải thiện này đến từ câu hỏi tư thế. Trên video lật, cùng cấu hình nhận ra mốc sấp duy nhất và gọi nhầm **4/6** mốc còn lại là sấp.
- Khi tăng lên 0,80, khung đơn vẫn nhận mốc sấp và còn 2/6 báo nhầm. Dùng bốn khung ở cùng ngưỡng cho 0/6 báo nhầm nhưng bỏ sót mốc sấp. Không chọn ngưỡng từ video này để phát thông báo cho gia đình.
- Hai lượt chạy độc lập trên 55 trường hợp cho cùng 110 lựa chọn với hai thứ tự đáp án. Trong lượt có câu nhị phân, trung vị thời gian yêu cầu trên 48 đầu vào ảnh là 382 ms cho câu nhiều nhãn và 361 ms cho hai câu nhị phân gộp. Thời gian này tính khi đã có ảnh và đã nạp mô hình, gồm giao tiếp qua loopback. Nó chưa đo độ trễ camera tới điện thoại.

Tôi kiểm tra thêm **45 ảnh** đã có nhãn tư thế trước khi thử d1. Ở ngưỡng nhị phân 0,80, d1 phát hiện 4/4 ảnh sấp của CDC và báo sấp nhầm 1/3 ảnh đang ngồi/đứng. Với một loạt ảnh búp bê CribHD-C, cùng cấu hình nhận 0/4 khung sấp và báo nhầm 0/34 khung ngửa. Hạ ngưỡng xuống 0,50 cho kết quả lần lượt là 4/4 với 2/3 báo nhầm, và 2/4 với 1/34 báo nhầm. Bốn ảnh sấp của búp bê là các khung liền kề. Hướng thân và góc máy làm thay đổi kết quả đủ nhiều để giữ d1 ngoài đường cảnh báo. [Điểm từng ảnh](model-results-2026-11-25/d1-transfer.csv) · [Ảnh, nhãn và SHA-256](model-results-2026-11-25/d1-transfer-inputs.csv)

### Phép thử phối hợp LFM3-VL-2B và d1-2B ngày 26/11/2026

Liquid AI công bố cả hai ngày 27/10/2026. LFM3-VL-2B đọc video, mặc định lấy 2 khung/giây. d1-2B được xây trên LFM3-VL-2B và trả lời nhiều câu hỏi có lựa chọn trong một lượt. Liquid AI đã thử phối hợp hai mô hình sau tinh chỉnh cho cánh tay robot trong mô phỏng. Với KoBi, giá trị cần đo là số sự kiện phát hiện thêm nhờ diễn biến qua thời gian và số lỗi VL truyền sang d1. [Công bố của Liquid AI](https://www.liquid.ai/blog/lfm3) · [LFM3-VL-2B](https://huggingface.co/LiquidAI/LFM3-VL-2B) · [d1-2B](https://huggingface.co/LiquidAI/d1-2B)

| Cấu hình | Đầu vào và đầu ra để so sánh |
|---|---|
| A. d1 riêng | Ảnh toàn cảnh tại mốc đang chấm và các khung quá khứ đã chọn. Trả nhãn sấp, ngửa, nghiêng hoặc chưa rõ. Chấm riêng vật che mũi/miệng. |
| B. VL riêng | Cùng khung, cùng thứ tự thời gian. Trả cùng bộ nhãn. Ghi riêng trường hợp đầu ra sai định dạng. |
| C. VL rồi d1 | VL ghi những gì nhìn thấy qua chuỗi khung, gồm hướng thân thay đổi, vật đi vào vùng mặt và phần mũi/miệng còn thấy được. d1 nhận cả ảnh lẫn các quan sát đó và trả nhãn như A. |
| D. Bám vùng đầu rồi d1 | Dùng vùng đầu do bộ bám tự tìm, kèm ảnh toàn cảnh, không thêm mô tả của VL. So với A để đo lợi ích của việc phóng vùng đầu. Ghi riêng ca bộ bám mất dấu. |

Phát video theo thời gian thực, chỉ dùng các khung đã đến. Giữ chung mốc, ảnh nguồn và quy tắc chuyển nhãn thành sự kiện cho cả bốn cấu hình. Chấm riêng nhóm **có vật che**, **quay mặt khỏi camera**, **ánh sáng yếu**, **đang lật** và **đã nằm sấp**. Với ngủ/thức, dùng đoạn có nhãn theo thời gian và có cả lúc thức nhưng nằm im. Chỉ báo kết quả cho nhóm có nhãn tham chiếu tương ứng.

Các ca KoBi từng sai dùng để phân tích lỗi. Trước lượt đánh giá cuối, cố định câu hỏi và ngưỡng trên tập phát triển rồi chấm trên phiên quay độc lập. Tránh dùng các khung kề nhau như các sự kiện riêng. Đối chiếu từng ca C sửa được hoặc làm sai thêm so với A và B. Ghi số sự kiện bỏ sót, báo nhầm mỗi giờ, tỷ lệ thời gian chưa rõ, độ trễ từ đầu sự kiện đến kết quả và thời gian xử lý. Chỉ ưu tiên C khi lợi ích còn thấy trên phiên mới ở cùng mức báo nhầm, với độ trễ phù hợp luồng trực tiếp.

Nếu cần Kaggle và được cấp hai T4, đặt mỗi mô hình trên một GPU. Dùng mẫu thử được phép xử lý trên đó. Kiểm tra FP16 và bộ nhớ thực dùng trước khi chạy cả tập. Mỗi T4 có 16 GB riêng. [Thông số NVIDIA T4](https://www.nvidia.com/en-us/data-center/tesla-t4/)

#### Kết quả đo A / B / C / D ngày 27/11/2026 (cục bộ, F16, chưa tinh chỉnh)

Đã chạy trọn bộ **100 trường hợp có nhãn** (55 core khớp `inputs.sha256` + 45 transfer khớp `d1-transfer-inputs.csv`) bằng `llama-server.exe` b12676 trên RTX 3050 Ti 4 GB (`Vulkan1`, `-ngl 12`), dùng trọng số F16 chính thức của `d1-2B-GGUF` (`4a181094d1b6`) và `LFM3-VL-2B-GGUF` (`1add221a5ea6`), chạy tuần tự hai pha. [Mã chấm](../tools/evaluate_lfm3_d1.py) · [Tổng hợp](../tools/summarize_lfm3_d1.py) · [Kết quả core](model-results-2026-11-27/lfm3-d1-core.csv) · [Kết quả transfer](model-results-2026-11-27/lfm3-d1-transfer.csv)

| Tập / Nhóm (Đúng thứ tự gốc / đảo thứ tự) | A. `d1` riêng | B. `LFM3-VL` riêng | C. `VL → d1` | D. `YuNet crop + d1` |
|---|---:|---:|---:|---:|
| 7 mốc `CDC-roll` (ảnh đơn) | 5/7 (4/7) | 3/7 (6/7) | 3/7 (3/7) | 5/7 (4/7) |
| 7 mốc `CDC-video` (4 khung nhân quả) | 4/7 (3/7) | 2/7 (3/7) | 2/7 (3/7) | 5/7 (3/7) |
| 2 cảnh đối chứng người lớn / hoa | 2/2 (1/2) | 2/2 (2/2) | 2/2 (2/2) | 1/2 (2/2) |
| 5 ảnh `CribHD-C` có vật che | 1/5 (0/5) | 4/5 (4/5) | 2/5 (1/5) | 1/5 (0/5) |
| 5 ảnh `CribHD-C` thấy rõ mũi/miệng | 5/5 (4/5) | 0/5 (2/5) | 3/5 (4/5) | 5/5 (4/5) |
| 2 ảnh `CribHD-C` quay mặt đi | 0/2 (2/2) | 1/2 (1/2) | 1/2 (1/2) | 0/2 (2/2) |
| 27 đối chứng `SMaL` (báo sấp nhầm, thấp hơn tốt hơn) | 24/27 (0/27) | **0/27 (0/27)** | 2/27 (1/27) | 23/27 (0/27) |
| **45 ảnh transfer tư thế** (`CDC` + `CribHD-C`) | **37/45** (5/45) | 36/45 (**40/45**) | 31/45 (31/45) | 23/45 (4/45) |

- **Đối chiếu từng ca C so với A (thứ tự gốc):** Trên 55 ca core, C **sửa được 12 ca** (chủ yếu giảm báo sấp nhầm SMaL và giảm đổi nhãn khi đảo đáp án từ `45/55 → 12/55`) nhưng **làm sai thêm 10 ca** mà A vốn đúng (lỗi VL gọi `side` ở giây 5–7 thành `prone` truyền thẳng sang d1 trên cả `CDC-roll` lẫn `CDC-video`, và gọi nhầm `visible` thành `cover`). Trên 45 ca transfer, C **chỉ sửa 1 ca và làm hỏng 7 ca**; ở câu nhị phân ngưỡng 0,50, C tụt từ `2/4 → 0/4` khung sấp CribHD-C.
- **Cấu hình B (`LFM3-VL-2B` riêng):** `0/55` lỗi định dạng thô, ít nhạy đảo thứ tự nhất (`8/55`), `0/27` báo sấp nhầm SMaL, nhưng thiên lệch nặng về gọi `cover` (`4/5` che mặt nhưng `0/5` thấy rõ ở thứ tự gốc) và vẫn bỏ sót `4/4` khung sấp búp bê CribHD-C.
- **Cấu hình D (`YuNet crop + d1`):** YuNet mất dấu **50/55** ca core (0/5 ca che mặt). Trên 20/45 ca transfer tìm thấy mặt, phóng vùng đầu **chỉ sửa 1 ca nhưng làm hỏng 15 ca** (`37/45 → 23/45`, báo sấp nhầm CribHD ở 0,50 tăng `1/34 → 14/34`) do kéo chú ý khỏi hướng thân.
- **Độ trễ trên RTX 3050 Ti 4 GB (trung vị, sau nạp mô hình):** A = `343 ms` (`p95 643 ms`), B = `1.119 ms` (`p95 2.740 ms`), C = **`5.568 ms`** (`5.210 ms` sinh mô tả VL + `360 ms` d1, `p95 8.982 ms`, nghẽn do chỉ đẩy được 12 lớp F16 vào 4 GB VRAM).
- **Kết luận triển khai:** Giữ cả A, B, C, D **ngoài luồng cảnh báo zero-shot** của KoBi. Cả 4 cấu hình zero-shot 2B đều chạm trần miền dữ liệu trẻ sơ sinh. Để vượt ngưỡng sản phẩm mà vẫn chạy hiệu quả trên phần cứng hợp lý (không dùng mô hình quá nặng như SAM 3.1), ưu tiên mô hình chuyên nhiệm vụ gọn cho từng nhánh (đã đo và triển khai ở gói v7 bên dưới).

### Nâng cấp đã kiểm chứng và tích hợp ngày 27/11/2026 (KoBi v7)

1. **Quy nguồn tiếng khóc âm thanh + hình ảnh (đã triển khai trong gói v7):**
   - Triển khai máy trạng thái `CrySourceAttribution` trong [monitor.mjs](../web/monitor.mjs), lưu trường tùy chọn `source` trong [events.mjs](../web/events.mjs) (tương thích ngược khóa `canh-noi-events-v1`) và nối trực tiếp với [pose.mjs](../web/pose.mjs) + [app.mjs](../web/app.mjs).
   - Quy tắc an toàn: **không bao giờ triệt tiêu cảnh báo âm thanh** khi thiếu hình hoặc thiếu mặt; chỉ gắn nhãn phụ `inFrame` (*trùng khớp đối tượng trong khung*), `multiFace` (*nhiều khuôn mặt — chưa rõ nguồn*) hoặc `unknown` (*chưa rõ nguồn trong hình*).
   - Kiểm chứng E2E trên trọn bộ **41/41 video thật** (khớp SHA-256 `docs/real-video-results.csv`) + **18 đối chứng khác phòng** (ghép tiếng khóc thật với `flower-silent.mp4`): giữ `100%` cảnh báo âm thanh (`17/17` đối chứng khác phòng vẫn báo khóc, **`0/17` báo nhầm `inFrame`**), `11/17` video khóc thật gán `inFrame`, `1/17` gán `multiFace` (`2H7YAgyNp6g`), `5/17` gán `unknown` (gồm cả `4V3TFiHFqDc` có người lớn bế bé), `0/20` báo nhầm trên `ave:other` + `plos:other`. [Mã kiểm chứng](../tools/evaluate_cry_source_e2e.py) · [Kết quả](model-results-2026-11-27/cry-source-e2e.json)

2. **Khuôn mặt đa tỉ lệ `YuNet 640→320/640` (đã triển khai trong gói v7, 0 byte trọng số mới):**
   - Dùng đúng `yunet.onnx` (MIT, SHA-256 `8f2383e4...`) đã phát hành. Worker nhận khung `640×640`, hạ mẫu `2×2` chạy `320×320` 4 hướng trước, và chỉ chạy dự phòng `640×640` khi `320×320` trả 0 mặt.
   - Kết quả so với `YuNet 320` v6 trên cùng dữ liệu: InfAnFace test **`137/200 → 170/200`** (`+33` ảnh; nghiêng `36→51/73`, quay ngang `11→15/25`, che một phần `19→24/28`), **CribHD-C toàn khung `3/15 → 6/15`** (vẫn `0/5` hộp trên ca che, `0/2` trên ca quay lưng), **24 khung video thật AVE `15/24 → 17/24`** (không tăng nhận nhầm), và **COCO128 đối chứng giữ `0/33` dev / `0/32` test FP**. [Mã so sánh](../tools/evaluate_face_upgrades.py) · [Kiểm chứng AVE](../tools/verify_yunet_multiscale_ave.py) · [Kết quả](model-results-2026-11-27/face-upgrades.json)

3. **Âm thanh phòng ồn 0 dB — `SSLAM_AS2M_Finetuned` INT8 + worker C++17 (đã triển khai trong gói v8):**
   - Nén trọng số đối xứng theo kênh INT8 bằng NNCF (`sslam-babycry-2s-int8.xml/.bin`, **`86,11 MB`** — nhỏ hơn BEATs `91,19 MB`; SHA-256 `.xml` `bfa3dc92…`, `.bin` `ebac2824…`, giấy phép MIT).
   - Đo đối chứng trên đúng cùng tập cửa sổ nhân quả 2 giây (quy tắc 2/3, ngưỡng `0,10` / tắt `0,05`, riêng lớp `baby_cry_only` idx 23): **`48/60` clean, `42/60` +10 dB (`+8`), `35/60` 0 dB (`+11` so với BEATs `24/60`), `30/60` -5 dB (`+12` so với BEATs `18/60`)**, **`0/2` phòng DEMAND 10 phút** (`DKITCHEN` đỉnh `0,0065`, `DLIVING` `0,0041`), **`0/184` ESC-50**, **`0/18` video AVE đối chứng**, `15/16` AVE khóc + `1/1` Commons + `1/1` PLOS.
   - Độ trễ CPU 4 luồng khi máy rảnh (n=20): trung vị **`34,4 ms`** (`p95 35,4 ms`) — nhanh gấp **2,8×** BEATs C++ (`96,2 ms`). Nâng cấp [main.cpp](../native/beats/main.cpp) hỗ trợ song song `--sslam-worker` và `--beats-worker`; sai khác số học C++17 vs Python OpenVINO trên 10 cửa sổ video khóc thật (`2hZ8I2fqG9k`) là **`0,0000000`** (vs PyTorch FP32 `0,000109`). [Lượng tử hóa & đánh giá](../tools/quantize_and_eval_sslam_int8.py) · [Số liệu INT8](model-results-2026-11-27/sslam-int8-results.json)

4. **Tư thế 3 lớp (`supine / side / prone` + `unknown`) bất biến góc quay (nghiên cứu, chưa đưa vào cảnh báo):**
   - Dùng `YOLO11n-pose` (`6 MB`, `91,5 ms`) và `YOLO11s-pose` (`19,4 MB`, `176,4 ms`) chiếu 17 khớp vào hệ tọa độ thân chuẩn hóa bất biến góc quay + độ thuận/nghịch vai (`L_sh - R_sh`).
   - Trên góc nôi từ trên cao `CribHD-C`, riêng độ thuận/nghịch vai zero-shot của `YOLO11s-pose` tách **`32/32` ngửa vs `4/4` sấp (100%)**. Khi chấm tách hoàn toàn nguồn (LODO, ngưỡng `0,70`), `YOLO11s-pose` đạt `2/4` sấp (`2` chưa rõ, `0` ngửa) và `0/32` báo sấp nhầm trên `CribHD-C`, `3/263` (`1,1%`) báo sấp nhầm trên `SMaL` (gồm cả phủ chăn), và **`4/4` nằm nghiêng (`0/4` báo sấp nhầm)** trên video lật người `CDC-roll`. Đồng thời làm rõ lý do 4 ảnh `CDC` tĩnh khó chuyển chéo: chúng chụp ngang sàn trực diện mặt trẻ đang chống tay (tummy-time), khác hình học góc nôi từ trên cao.
   - Chưa đưa vào cảnh báo vì `YOLO11` mang giấy phép AGPL-3.0 và tập sấp góc nôi vẫn chỉ có 1 búp bê (`CribHD-C` 4 khung) + 1 mốc video (`CDC-roll`). [Mã đo](../tools/evaluate_posture_3class.py) · [Kết quả](model-results-2026-11-27/posture-3class.json)

## Khi thiếu số đo miệng

Đã chạy lại ba cấu hình LightGBM trên 10 fold tách theo trẻ của mỗi tập. Cả 60 ma trận nhầm lẫn và macro-F1 từng fold khớp kết quả trước. Trong 24.740 cửa sổ dài 2,5 giây có 6.233 cửa sổ thiếu đặc trưng miệng. Đặc trưng chuyển động vẫn có ở cả hai tập. Thiếu đặc trưng miệng không cho biết nguyên nhân là vật che, góc máy hay bộ dò hụt. [Nguồn](https://github.com/contactless-healthcare/Video-Audio-Fused-Infant-Cry-Detection/tree/45c708b29b66fc7bd91d5dd188b47ee3ecf146d4) · [Ma trận theo fold và tình trạng miệng](model-results-2026-11-25/cry-availability.csv)

| Cửa sổ thiếu số đo miệng | Âm thanh | Âm thanh + hình |
|---|---:|---:|
| NEWBORN200, 38 dương / 541 âm | Bỏ sót 6, báo nhầm 32 | Bỏ sót 12, báo nhầm 14 |
| NICU50, 343 dương / 5.311 âm | Bỏ sót 193, báo nhầm 171 | Bỏ sót 136, báo nhầm 67 |

Vì mức đánh đổi khác nhau giữa hai tập, tiếp tục ghi mốc âm thanh khi mất tín hiệu miệng. Dùng kết quả ghép cho câu hỏi *âm thanh có xuất phát từ bé đang bám hay không*. Đặc trưng chuyển động thân có thể vẫn còn giá trị. Cần video gia đình có nhãn theo thời gian để chọn ngưỡng và đo độ trễ, kể cả lúc có người lớn hoặc tiếng trẻ khác ngoài hình.

## Chạy lại và quản lý trọng số

Đã gỡ trọng số OCRia Q8, bộ đọc Qwen và đầu Vega-U của Laya, Qwen3-VL Q8 của lượt thử trước và NVIDIA RE-USE. Đã gỡ 950 tệp trong bản bung thử v5 sau khi đối chiếu từng tệp với ZIP v5. Hai tệp F16 tải riêng cho d1 (3.845.624.160 byte) được gỡ sau khi kiểm đủ kết quả. Môi trường dùng chung, các bộ nhãn, gói Windows v6, bốn mô hình đang chạy và các mô hình của công cụ rà soát mặc định vẫn có trên máy. Các bảng CSV chỉ chứa nhãn và số đo.

Sau khi hoàn thiện v7 (`KoBi-Video-Windows-x64.zip`, SHA-256 `2ce5607015dfd1eac62cb4ccf209a004be43aea297172a28201462027d98ef67`), gói Windows v7 đã vượt qua toàn bộ kiểm chứng trên Chrome thật: kết nối lại WebRTC đủ 10/10 lần với cả bốn mô hình (`cry`, `beats`, `pose`, `face` đa tỉ lệ `640→320/640`), nhận hình khi thiếu mic, tự khởi động lại `kobi-beats.exe` sau khi tiến trình dừng, tự nối lại sau khi khởi động lại máy chủ và phục hồi luồng camera. 26/26 kiểm thử Node và 3/3 kiểm thử logic rà soát đều đạt; 7,5 GB trọng số nghiên cứu tạm (`d1-2B`, `LFM3-VL-2B` F16 và `sslam-babycry-2s.onnx`) đã được dọn sạch. Phạm vi xác minh lần này là PC (nghiệm thu iPad thật thực hiện sau theo yêu cầu chủ dự án). [Kịch bản kiểm tra gói Windows](../tools/check_live_recovery.py) · [Kết quả phục hồi v7](model-results-2026-11-27/live-recovery-v7.json)

Bản phát hành **KoBi-Video v8** (`KoBi-Video-Windows-x64.zip`, SHA-256 `c34044c10e3b349332f4e2ec0dbf68bcc9389413fadde2e497ca143a94169cd9`) thay BEATs bằng **SSLAM INT8** (`86,11 MB`, `34,4 ms`, `--sslam-worker` C++17, giấy phép MIT), nâng cấp trọn bộ giao diện Web (chế độ ban đêm êm mắt, ngăn `Cài đặt` & `Hướng dẫn nhanh`, chip phản hồi nhanh trong Nhật ký, xác nhận 2 bước khi xóa, thanh công cụ 1 hàng gọn trên desktop và tab di động 1 dòng trên 390px) và đồng bộ màu/chữ iOS SwiftUI (`MonitorView.swift`), đồng thời bổ sung cơ chế thử lại ngắn có độ trễ (`350 ms / 700 ms`) khi thiết bị camera ngắt tạm thời. Xác minh trên PC Windows: **27/27** kiểm thử Node, **3/3** `test_crib_review.py`, phát đầu cuối qua cả 4 mô hình trên Chrome thật (`2hZ8I2fqG9k` `0,8279` → `crySustained` + `inFrame`; `0PRVVZXqqv4` `0,0012` → `0` cảnh báo) và phục hồi WebRTC trực tiếp. Nghiệm thu iPad thật và phòng ngủ ban đêm thực hiện ở bước tiếp theo. [Kết quả phục hồi v8](model-results-2026-11-27/live-recovery-v8.json)

Muốn tái lập, dùng môi trường Python nghiên cứu của KoBi và bản llama.cpp b12676. Tải đúng hai tệp vào một thư mục cục bộ. Bản gốc và bộ chiếu có SHA-256 lần lượt `1a2dd38813021e76036e8f3a3f45c9f7a793d7997d6d7e89bf00f9d77e2e52dc` và `c54d0c0cc66c7e5b6b516204cab556e41d1da9e9cd970245a57d7b509af68ab3`. Lệnh chạy cả ảnh lẫn chuỗi khung bằng bộ giải mã PyAV đã có trong môi trường này. [Mã chấm d1](../tools/evaluate_d1.py) · [Mã kiểm tra âm thanh và hình](../tools/evaluate_cry_fusion.py)

```powershell
$bin = '.local/decision-research/venv/Scripts'
& "$bin/hf.exe" download LiquidAI/d1-2B-GGUF d1-2B-F16.gguf mmproj-d1-2B-F16.gguf --revision 4a181094d1b6addfaa3a0956f78e7ab2aa406a0c --local-dir .local/decision-research/d1-2B
& "$bin/python.exe" tools/evaluate_d1.py --out .local/decision-research/d1-repeat.csv
& "$bin/python.exe" tools/evaluate_d1.py --transfer --out .local/decision-research/d1-transfer-repeat.csv
& "$bin/python.exe" tools/evaluate_cry_fusion.py .local/references/mminfant --out .local/decision-research/cry-repeat.csv --availability .local/decision-research/availability-repeat.csv
```
