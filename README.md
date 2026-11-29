# KoBi

**Neko Core** · KoBi xem camera, báo mất hình và lưu nhật ký ngay trên mạng nhà. Có app iPhone/iPad và bản web.

Nếu dùng bộ Setup Windows, mở `KoBiSetup.exe` sau khi giải nén. [Cài lên iPhone từ Windows](docs/windows-install.md) hướng dẫn cả biểu tượng web trên màn hình chính và đường build, ký, cài IPA native.

## Phân tích video trên Windows

Gói Windows x64 có hai cách mở. Dùng `KoBi-Video.cmd` để phát tệp. Dùng `KoBi-Camera.cmd` để xem camera trong mạng nhà. Với chế độ camera, KoBi mở trang xem ngay trên PC. Bấm **Kết nối** để chờ nguồn. Thiết bị phát dùng địa chỉ HTTPS và khóa nguồn mà cửa sổ KoBi hiển thị. Giữ trang xem ở trước và bật mic ở nguồn nếu cần nhận tiếng khóc. Cả hai chế độ chạy bốn bộ phân tích trên PC. [Kiểm chứng luồng camera trên Windows](docs/live-camera-validation.md)

Giải nén `KoBi-Video-Windows-x64.zip`, mở `KoBi-Video.cmd` rồi bấm **Chọn video** (hoặc kéo thả tệp trực tiếp vào khung hình) trong Chrome hoặc Edge. Tệp phát ở tốc độ 1×. KoBi tự phân tích tiếng khóc và theo dõi các điểm mặt, thân nhìn thấy trong hình. Khi **SSLAM INT8** (`kobi-beats.exe --sslam-worker`, MIT) nhận được tín hiệu khóc lặp lại, KoBi cập nhật nhật ký và báo ngay trong trang (kèm âm báo nhẹ tùy chọn trong **Cài đặt**). **Tạm dừng** dừng cả phát lẫn phân tích. Giao diện hỗ trợ **Chế độ ban đêm** (`N`), ngăn **Cài đặt** tách riêng và **Hướng dẫn nhanh**.

KoBi khoanh xanh khi tìm được một khuôn mặt. Với góc quay rộng, bấm **Chọn vùng** và kéo quanh vị trí cần theo dõi. KoBi đọc lại vùng đó từ video gốc và có nút **Bỏ vùng** để quay lại toàn khung. Khi thấy nhiều mặt trong vùng, KoBi báo **Có nhiều khuôn mặt**. [Kết quả trên ảnh trẻ và cảnh nôi](docs/face-localization.md)

Gói **v8** nâng cấp bộ xác nhận tiếng khóc sang **SSLAM INT8** (`86,1 MB`, `34,4 ms` CPU 4 luồng, chỉ lớp *Baby cry, infant cry*, tăng nhận diện phòng ồn `0 dB` từ `24/60 → 35/60` và `-5 dB` từ `18/60 → 30/60`, giữ `0` báo nhầm trên DEMAND, ESC-50 và 18 video AVE đối chứng), cùng bộ giao diện sáng/đêm tinh gọn, đồng bộ bảng màu KoBi với iOS SwiftUI. Kế thừa từ v7: **quy nguồn tiếng khóc âm thanh + hình ảnh** (gắn nhãn phụ trùng khớp đối tượng trong khung / nhiều khuôn mặt / chưa rõ nguồn mà không bao giờ tắt cảnh báo âm thanh) và **YuNet đa tỉ lệ thích ứng `640→320/640`** (tăng InfAnFace từ `137/200 → 170/200` và CribHD-C toàn khung từ `3/15 → 6/15` với `0` báo nhầm COCO128), bên cạnh việc ghi lúc mất dấu và lúc thấy lại mũi, mắt từ v6. Để rà soát dự đoán che mặt, tư thế và ngủ/thức trên máy phát triển Windows, mở `KoBi-RaSoatVideo.cmd` và chọn video. Kết quả nghiên cứu gắn với thời điểm trong video. [Danh mục mô hình cho chuyên gia](docs/kobi-model-inventory.md) · [Kết quả trên ảnh và video có nhãn](docs/visual-tracking-validation.md)

Trong **Đánh dấu trong video**, bạn có thể ghi thời điểm mặt bị che, tư thế hoặc ngủ/thức khi quan sát, kể cả lúc tạm dừng. **Tải nhật ký video** xuất các mốc của tệp vừa xem thành JSON, kèm thời gian và nguồn ghi nhận. Nhật ký chung giữ tối đa 100 mốc trong 7 ngày. Gói có sẵn Node, LiteRT, OpenVINO và các trọng số. Hình và tiếng được xử lý trong RAM trên PC. [Phép đo và giới hạn từng tính năng](docs/infant-observations.md)

Chạy từ mã nguồn bằng `node server.mjs`, rồi mở [KoBi trên máy này](http://127.0.0.1:8787/). Trọng số không lưu trong Git — để chạy đủ cả 4 mô hình từ mã nguồn trên máy mới:

1. **Cài môi trường (Node 22/24+ và Python 3.10+):**
   ```powershell
   py -3.10 -m venv .venv
   & './.venv/Scripts/python.exe' -m pip install -r tools/requirements-cry.txt openvino kaldi-native-fbank
   ```
2. **Tải 4 mô hình vào `.local/`** (không đẩy lên Git):
   - **YAMNet** (`yamnet.tflite`, Apache 2.0): [TensorFlow Storage](https://storage.googleapis.com/download.tensorflow.org/models/tflite/task_library/audio_classification/android/lite-model_yamnet_classification_tflite_1.tflite)
   - **MoveNet SinglePose Lightning int8 v1** (`movenet.tflite`, Apache 2.0): [Kaggle Models](https://www.kaggle.com/models/google/movenet/tfLite/singlepose-lightning-tflite-int8/1)
   - **YuNet 2023mar** (`yunet.onnx`, MIT): [OpenCV Zoo](https://github.com/opencv/opencv_zoo/tree/48b10fa505aeb51fbd127fc60a5c660040e823b7/models/face_detection_yunet)
   - **Xác nhận tiếng khóc phòng ồn (chọn 1 trong 2):**
     - *Khuyến nghị v8 — **SSLAM INT8** (`MIT`, `86,1 MB`):* tải `ta012/SSLAM_AS2M_Finetuned` từ [Hugging Face](https://huggingface.co/ta012/SSLAM_AS2M_Finetuned), xuất & lượng tử hóa OpenVINO IR INT8 bằng `tools/export_sslam_openvino.py` và `tools/quantize_and_eval_sslam_int8.py` để tạo `sslam-babycry-2s-int8.xml/.bin` (khi `BABY_BEATS_MODEL` chứa chữ `sslam`, `server.mjs` tự dùng `--sslam-worker` và ngưỡng `0,10 / 0,05`).
     - *Hoặc tải sẵn **BEATs** (OpenVINO IR):* lấy `beats-crying-2s.xml/.bin` từ [Hugging Face LZC](https://huggingface.co/manateelazycat/lzc-camera-crying-detect-assets/tree/e94e9a882443d8aa971ec7879dba673d7227ed0b).
3. **Đặt biến môi trường và chạy:**
   ```powershell
   $env:BABY_CRY_PY = (Resolve-Path .venv/Scripts/python.exe).Path
   $env:BABY_CRY_MODEL = (Resolve-Path .local/yamnet.tflite).Path
   $env:BABY_POSE_MODEL = (Resolve-Path .local/movenet.tflite).Path
   $env:BABY_FACE_MODEL = (Resolve-Path .local/yunet.onnx).Path
   $env:BABY_BEATS_MODEL = (Resolve-Path .local/sslam-babycry-2s-int8.xml).Path
   node server.mjs
   ```
   *(Tùy chọn tăng tốc Windows: biên dịch lõi C++17 trong `native/beats/` để có `kobi-beats.exe` chạy `--sslam-worker` trung vị `34,4 ms`).*

## Ngữ cảnh cho Codex và Claude Code

[Luồng nhận diện đã chọn](docs/recognition-pipeline.md) phân biệt phần đang chạy trong gói camera với kết quả kiểm tra d1-2B, nhận biết tư thế, che mặt và quy nguồn tiếng khóc.

Mở `claude` hoặc Codex từ thư mục gốc. `CLAUDE.md` nhập trực tiếp [quy tắc dùng chung](AGENTS.md). Để xem mô hình nào thực sự đang chạy, đọc [hồ sơ phát hành](docs/kobi-model-inventory.md). [Báo cáo ngày 25/11](docs/model-research-2026-11-25.md) ghi các ứng viên và kết quả đối chiếu.

Ba skill của pstack 0.15.48 được cài theo dự án ở `.agents/skills` và `.claude/skills`. Dùng `/benchmark-checklist` trước khi đo, `/principle-explain-the-number` khi diễn giải số và `/principle-prove-it-works` khi nghiệm thu. Khi cập nhật, lấy ba thư mục cùng tệp LICENSE từ cùng một commit và đối chiếu nội dung ở cả hai vị trí. Cấu hình Claude Code của KoBi chặn công cụ giao việc cho subagent. [Bản pstack đã dùng](https://github.com/cursor/plugins/tree/ca782ed8b3c2c521cead8e1720d55c3a5dbf2347/pstack) · [Cách tổ chức ngữ cảnh của Anthropic](https://claude.com/resources/articles/how-claude-code-works-in-large-codebases-best-practices-and-where-to-start)

Đã kiểm tra trên Claude Code 2.1.212 với cấu hình người dùng trống. Phiên chạy từ gốc KoBi nhận đủ ba lệnh. Yêu cầu thử gửi tới máy chủ vòng lặp trên chính PC chứa cả bản đồ mã trong `CLAUDE.md` và quy tắc dự án được nhập từ `AGENTS.md`.

## Build iOS/iPadOS

Mở `ios/CanhNoi.xcodeproj` trên macOS bằng Xcode, chọn scheme **CanhNoi**. App native phát hoặc xem camera qua LAN. Phân tích tệp video và điểm khớp trong đợt này chạy trên PC.

Để build trước khi mở Simulator, chạy từ gốc repo.

```bash
swift test --package-path ios/MonitorCore
xcodebuild -project ios/CanhNoi.xcodeproj -scheme CanhNoi \
  -destination 'generic/platform=iOS Simulator' CODE_SIGNING_ALLOWED=NO build
```

Swift Package Manager tải WebRTC M157 theo phiên bản và checksum đã pin. Cần môi trường Xcode để xác nhận build và chạy app. Xem [báo cáo kiểm thử](docs/test-report.md).

## Chuẩn bị chế độ LAN cho đợt thử thiết bị sau

Chọn IPv4 riêng của PC trong Wi-Fi nhà. Chuẩn bị chứng chỉ HTTPS có địa chỉ IP đó trong SAN và được thiết bị thử tin cậy. Giữ khóa riêng của chứng chỉ trên máy chủ. Dùng hai khóa truy cập riêng cho phát và xem. Đặt các biến trong PowerShell trước khi chạy máy chủ, thay đường dẫn và IP mẫu bằng giá trị của máy thử.

```powershell
$env:BABY_LAN_HOST = '192.168.1.20'
$env:BABY_TLS_CERT = 'D:/CanhNoiLocal/lan-cert.pem'
$env:BABY_TLS_KEY = 'D:/CanhNoiLocal/lan-key.pem'
$env:BABY_SOURCE_KEY = node -e "process.stdout.write(require('node:crypto').randomBytes(32).toString('base64url'))"
$env:BABY_WATCH_KEY = node -e "process.stdout.write(require('node:crypto').randomBytes(32).toString('base64url'))"
node server.mjs
```

Chỉ cho phép cổng máy chủ trong mạng nội bộ tin cậy. Không chuyển tiếp cổng từ router. Giữ khóa riêng trong phiên chuẩn bị và nhập khóa của đúng vai trò vào trang hoặc app. Khởi động lại với khóa mới để thu hồi quyền. Máy chủ hỗ trợ một nguồn và một máy xem cùng lúc.

Khi tới bước nghiệm thu thiết bị, mở `https://<IP>:8787/capture` trên Safari hoặc chọn **Nguồn camera** trong app. Trên máy khác, mở `https://<IP>:8787/` hoặc chọn **Thiết bị xem**. Dùng cùng địa chỉ HTTPS với hai khóa tương ứng. Chỉ bật **Phát kèm âm thanh** khi muốn thử mic. Giữ nguồn ở foreground. Ứng dụng native kết thúc phiên khi vào background. [Apple về quyền mạng nội bộ](https://developer.apple.com/documentation/technotes/tn3179-understanding-local-network-privacy)

## Bật thử nghiệm tiếng khóc trên PC

Tính năng này tùy chọn và chỉ thêm sự kiện để đánh giá trong trang xem web. Để dùng mô hình trên Windows, tạo môi trường Python tách biệt và tải mô hình từ TensorFlow. [TensorFlow YAMNet](https://www.tensorflow.org/hub/tutorials/yamnet)

```powershell
py -3.10 -m venv .venv
& './.venv/Scripts/python.exe' -m pip install -r tools/requirements-cry.txt
New-Item -ItemType Directory -Force .local | Out-Null
Invoke-WebRequest 'https://storage.googleapis.com/download.tensorflow.org/models/tflite/task_library/audio_classification/android/lite-model_yamnet_classification_tflite_1.tflite' -OutFile .local/yamnet.tflite
$env:BABY_CRY_PY = (Resolve-Path .venv/Scripts/python.exe).Path
$env:BABY_CRY_MODEL = (Resolve-Path .local/yamnet.tflite).Path
```

Đặt thêm `BABY_POSE_MODEL` trỏ tới tệp `4.tflite` trong [MoveNet SinglePose Lightning int8 v1](https://www.kaggle.com/models/google/movenet/tfLite/singlepose-lightning-tflite-int8/1) khi muốn phân tích điểm khớp trên PC.

Chạy máy chủ với cấu hình LAN và mở trang xem. Khi nguồn gửi mic, trang xem tự bật phân tích tiếng khóc. Có thể tắt bằng nút **Phân tích tiếng khóc**. Trình duyệt gửi từng cửa sổ PCM đến tiến trình cục bộ trên PC. Máy chủ và mô hình xử lý trong bộ nhớ.

Để thử với một WAV mẫu mono PCM16 16 kHz mà không bật camera, chạy lệnh sau. Công cụ xác minh checksum mô hình trước khi đọc tệp.

```powershell
& './.venv/Scripts/python.exe' tools/cry_yamnet.py .local/yamnet.tflite --wav .local/sample.wav
```

## Kiểm tra và sao lưu

- Trong checkout mã nguồn, chạy `node --test` tại gốc repo.
- Để lặp kiểm tra trình duyệt từ mã nguồn, cài `playwright==1.55.0` và `cryptography` trong môi trường Python riêng. Chạy `python tools/browser-check.py --https --screenshots .local/screenshots`. Thêm `--model <đường dẫn tflite>` sau khi cài phụ thuộc phân tích âm thanh.
- Nhật ký web nằm trong dữ liệu trang của trình duyệt. App native giữ metadata nhật ký trong vùng riêng của app. Sao lưu thiết bị hoặc hồ sơ trình duyệt bằng công cụ hệ điều hành nếu cần giữ nhật ký. Clip RAM kết thúc khi đóng tab. Khóa, chứng chỉ riêng, mô hình tải về và cảnh thử nằm ngoài Git.
- [Phạm vi sản phẩm](docs/product-spec.md) · [Kiến trúc](docs/architecture-decision.md) · [Khảo sát thiết bị](docs/device-audit.md) · [Nghiên cứu AI](docs/ai-research.md) · [Bước nghiệm thu tiếp theo](docs/next-steps.md)
