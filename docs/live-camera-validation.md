# KoBi Camera trên Windows

Gói Windows v5 nhận hình và mic qua WebRTC, xử lý trên CPU của PC và hiển thị kết quả ngay trong trang xem. Mở `KoBi-Camera.cmd` để dùng camera hoặc `KoBi-Video.cmd` để mở một tệp. Trang xem trên PC dùng loopback. Thiết bị phát trong mạng nhà dùng HTTPS và khóa nguồn. Đóng cửa sổ máy chủ để kết thúc phiên.

## Đường đi của dữ liệu

Nguồn gửi hình và tiếng tới trang xem. Trang xem giải mã, lấy mẫu PCM mono 16 kHz và lấy khung RGB. YAMNet ghi mốc âm thanh sớm. BEATs xét tiếng khóc lặp lại và có thể hiện thông báo trong trang. YuNet khoanh mặt. MoveNet tìm các điểm thân, mũi và mắt nhìn thấy. Cả bốn bộ dò dùng chung mã quyết định giữa chế độ video và camera. Mỗi kết quả camera gắn với mã phiên. Máy chủ kiểm tra mã này lần nữa sau khi mô hình xử lý xong.

PC tự bật phân tích âm thanh khi nhận mic. Người xem có thể tắt và lựa chọn này được giữ khi nguồn kết nối lại trong cùng trang. Khi thiếu sáng, trang có thể đồng thời báo đang nhận khung và **Hình không đủ rõ**. Hình mới là điều kiện để hiển thị **Trực tiếp**.

## Phép thử có thể lặp

- `tools/benchmark_live.py` phát hình và âm thanh gốc ở 1× từ một tiến trình Chrome. Một tiến trình Chrome khác nhận WebRTC và chạy giao diện xem. Kiểm tra SHA-256 trước khi phát. Mỗi tệp có phiên xem mới. Công cụ ghi thời điểm thông báo thực sự xuất hiện trên giao diện, tách khỏi thời điểm mô hình trả điểm. Điểm bắt đầu là lúc nguồn phát. Khoảng theo dõi kéo dài thêm 2,3 giây sau khi hết tệp để thấy thông báo muộn.
- Dải thời gian AVE do tác giả bộ dữ liệu gán. Một thông báo chỉ được tính đúng lúc nếu xuất hiện trong dải đó. 34 mã AVE dùng ở đây cũng nằm trong AudioSet, dữ liệu huấn luyện của YAMNet. Trong 16 video khóc có hai đoạn khác mã dùng lại cảnh truyền hình. [Bộ nhãn AVE](https://github.com/YapengTian/AVE-ECCV18) · [Nguồn, giấy phép và mã kiểm tra từng video](real-video-results.csv)
- `tools/prepare_room_replay.py` dùng kênh thứ nhất của hai bản thu DEMAND, năm phút bếp và năm phút phòng khách, ghép với cảnh hoa lặp. Thử nghiệm đo vận hành liên tục và thông báo tiếng khóc do tiếng nền. Hình và tiếng của phép đo này đến từ hai nguồn riêng. [Bản thu DEMAND](https://zenodo.org/records/1227121)
- `tools/check_live_recovery.py` giữ nguyên máy xem khi nguồn rời rồi quay lại, dừng tiến trình BEATs, kiểm tra khóa và mã phiên cũ, khởi động lại máy chủ và ngắt luồng camera. `tools/check_windows_camera_launcher.py` dùng chính PowerShell đi kèm gói, tự chọn Wi-Fi, đọc lại danh tính đã lưu và xác minh chứng chỉ HTTPS bằng CA vừa tạo trong thư mục tạm.

## Kết quả ngày 24/11/2026

PC dùng Core i7-11800H và khoảng 15,7 GiB RAM. Gói dùng Node 24.22.3, OpenVINO 2026.0.0 và LiteRT 2.3.0. WebRTC chạy giữa hai tiến trình Chrome trên cùng máy. Nguồn đăng nhập bằng khóa phát tại IP riêng qua HTTPS. Trang xem mở bằng loopback. Tệp gốc được phát sau khi phiên đã có khung hình và đã bật phân tích mic. Phép đo độ trễ bắt đầu ở đầu sự kiện trong video và kết thúc khi dòng thông báo hiện trên màn hình.

41 video gốc có tổng thời lượng 458,80 giây. Bốn bộ dò đều trả kết quả trên từng video. Cả 18 video AVE đối chứng đều không hiện thông báo khóc. Có một lượt phát video đối chứng dài 10 giây mất 16,64 giây khi máy còn chạy bài thử khác. Lượt đó được ghi là không đạt 1×. Phát lại đúng tệp trong 10,01 giây cho cùng kết quả. Mỗi lượt được dùng để chấm đều có khung mới, không ghi nhận mất hình và không có phản hồi HTTP lỗi từ các bộ dò. [Bảng kết quả 41 video, số lượt và thời điểm thông báo](live-camera-results.csv)

Trên 16 video có mốc khóc AVE, 13 video có thông báo trong khoảng nhãn. Độ trễ trung vị của 13 lần đúng lúc là **2,40 giây**, từ 1,39 đến 3,26 giây. Hai video có khoảng nhãn dài hai giây. Video `0D5CBzE1trY` có nhãn 0–2 giây, báo ở giây 4,84. Video `25t5NYcGAb0` có nhãn 8–10 giây, báo ở giây 10,67. Video `4EK_G7Kn8yU` có nhãn suốt 10 giây và bị bỏ sót.

Trong một lượt có tải đồng thời, video PLOS khóc dài 7,27 giây từng hiện ba thông báo. Khi một cửa sổ tính điểm bị bỏ qua, bộ đếm cũ coi lần nhận tiếng khóc kế tiếp là một đợt mới. Bản giao giữ đợt đã xác nhận qua gián đoạn ngắn, xóa các điểm đang chờ xác nhận và tái lập điều kiện phát hiện sau khoảng trống dài. Phát lại cùng video qua WebRTC cho đúng một thông báo ở giây 3,70. Bộ kiểm thử cũng tái hiện trường hợp mất một cửa sổ sau khi vừa báo.

Hai phim PLOS cười và trung tính không hiện thông báo. Video bập bẹ của CDC có mốc YAMNet trong nhật ký và không hiện thông báo. Video bập bẹ ở nôi không có mốc khóc. Video sơ sinh khóc hiện một thông báo ở giây 2,44. Video được nguồn mô tả là ngủ động hiện một thông báo ở giây 30,67. Video ngủ động thiếu nhãn âm thanh theo giây để xác định thông báo đó đúng hay sai.

Kiểm tra hình bằng ba cảnh riêng gồm khuôn mặt người lớn xoay ngang, hai bản sao của cùng khuôn mặt và cảnh hoa. Trên nguồn 640 × 360, số hộp mặt đúng ở 31/31, 31/31 và 19/19 lượt dò tương ứng. Với nguồn yêu cầu 1280 × 720 ở 20 fps, kết quả là 29/29, 27/27 và 15/15. Trong lượt 720p có tải đồng thời, WebRTC tự hạ kích thước nhận xuống 640 × 360 hoặc 480 × 270 ở ba cảnh này. Các lượt dò cùng một video có tương quan. Độ chính xác trên trẻ cần đối chiếu với dữ liệu gán nhãn riêng.

Trên luồng v5 chạy liên tục 600,84 giây với tiếng bếp và phòng khách, cả mười khoảng một phút đều có phản hồi thành công từ cả bốn bộ dò. Có 1.228 kết quả YAMNet, 1.176 BEATs và 2.321 kết quả cho mỗi bộ dò hình. Trang xem không hiện thông báo khóc. Lượt này dùng hai đầu HTTPS trên loopback, trước sửa lỗi báo lặp và bộ mở cho PC.

Với nguồn ngắt rồi nối lại 10 lần, cả bốn bộ dò lại có kết quả sau từng lần. Tắt mic ở nguồn vẫn giữ được hai bộ dò hình. Tắt phân tích âm thanh ở máy xem được giữ qua lần nối lại. Khi dừng worker BEATs giữa phiên, có kết quả mới từ một tiến trình mới. Khi khởi động lại máy chủ, hai đầu tự ghép lại và máy xem nhận khung mới. Khi camera web đã được cấp quyền dừng track, nguồn lấy lại camera một lần và đầu xem giải mã được khung mới. Nếu track thay thế cũng dừng, giao diện trở về **Bắt đầu phát**. Đây là ca gián đoạn có chủ đích trên PC.

## Lõi BEATs C++17

Target `native/beats` liên kết OpenVINO, kaldi-native-fbank và kissfft. Worker giữ mô hình, yêu cầu suy luận, tensor đầu vào và vùng đệm đặc trưng trong bộ nhớ. Node gửi cửa sổ PCM 64.000 byte qua pipe. Khi đang có một yêu cầu, bộ xử lý bỏ lượt đến muộn để giữ kết quả theo sát hình đang phát. Các bản đóng gói cài cùng worker trên cả hai đường phân tích.

Trên Intel Core i7-11800H, với 16 bộ xử lý logic, tôi đo 60,02 giây trong lượt phát video WebRTC. BEATs chiếm khoảng 60% tổng thời gian CPU của năm tiến trình dưới đây. Bảng dùng thời gian CPU chia cho thời gian thực, nên 1,00 tương ứng một lõi logic bận liên tục. RAM là bộ nhớ riêng tại cuối khoảng đo. Chrome giải mã, lấy mẫu và vẽ ở các tiến trình khác. Dùng `tools/profile_camera_workers.py` để lặp phép đo.

| Tiến trình | Lõi logic trung bình | RAM riêng (MiB) |
|---|---:|---:|
| BEATs C++ và OpenVINO | 0,639 | 176,5 |
| YuNet | 0,277 | 51,3 |
| MoveNet | 0,100 | 33,9 |
| Máy chủ Node | 0,036 | 26,7 |
| YAMNet | 0,012 | 32,8 |

Trong 41 lượt được chấm, tính p95 thời gian mỗi yêu cầu từ trình duyệt đến khi có phản hồi trong từng video, rồi lấy trung vị giữa 41 video. Kết quả là 139,5 ms với BEATs, 81,5 ms với YuNet, 33,3 ms với MoveNet và 16,7 ms với YAMNet. BEATs lấy mẫu mỗi 480 ms. Hai bộ dò ảnh lấy mẫu cách nhau ít nhất 210 ms. Có một video vượt nhịp ở BEATs, hai video ở YuNet và một ở MoveNet. MoveNet có p95 1.375 ms ngay video đầu tiên khi worker còn phải khởi động.

Sau lượt 41 video, thay đổi cuối cùng là khởi động MoveNet khi máy chủ bắt đầu lắng nghe. Dùng cùng khung thực từ video đầu, chờ hai giây sau khi máy chủ sẵn sàng rồi gửi yêu cầu. Với ba lần mở mới mỗi cấu hình, đổi thứ tự trước/sau, thời gian trung vị trả 17 điểm khớp lần đầu giảm **487,7 xuống 13,7 ms**. Tất cả tọa độ so sánh trùng nhau. Lệnh `tools/benchmark_first_pose.py` lặp được phép đo này. Phát lại phim PLOS khóc trên gói cuối, nguồn yêu cầu 720p/20 fps, đạt 1× với một thông báo ở 3,79 giây. WebRTC chọn 480 × 270 ở đầu nhận trong lượt này.

Bản ZIP cuối có 950 tệp, 226.425.060 byte, SHA-256 `a26b2f8215294be680927b5f385e7a52e9ad20cc70b9609fdfbe9f515ab9a533`. Đã đối chiếu mọi tệp trong ZIP với thư mục chạy, chạy đạt 23/23 kiểm thử Node và kiểm tra lại bộ mở Windows bằng HTTPS với xác minh chứng chỉ.

Trên Windows, dùng CMake với bộ biên dịch MSVC và đặt `OpenVINO_DIR` trỏ tới thư mục chứa `OpenVINOConfig.cmake`. Chạy `cmake -S native/beats -B <build> -DOpenVINO_DIR=<cmake-openvino>`, `cmake --build <build> --config Release` và `cmake --install <build> --config Release --prefix <native-beats>`. Tham số `--native-beats` của `tools/windows/package-video.py` nhận thư mục đã cài, gồm chương trình và giấy phép. `tools/benchmark_native_beats.py` so từng đầu ra của bản cũ và mới trên cùng dữ liệu và đổi thứ tự chạy luân phiên.

Phát cùng 798 cửa sổ âm thanh của 41 video qua hai worker. Chênh lệch điểm lớn nhất dưới 0,000000001. Cả 798 cửa sổ cho cùng phía ở hai ngưỡng 0,12 và 0,24. Phiên bản thử cố định kích thước đồ thị từng làm đổi quyết định ở 10 cửa sổ, nên bản giao giữ đồ thị động.

| Cùng 798 cửa sổ, bỏ bốn lượt khởi động khi đo thời gian | Worker Python cũ | Worker C++ |
|---|---:|---:|
| Trung vị từ gửi PCM đến khi nhận điểm | 102,9 ms | 96,2 ms |
| p95 | 117,3 ms | 108,1 ms |
| Trung vị RAM riêng đo sau mỗi video | 204,3 MiB | 177,0 MiB |

Một lượt đo trước trên cùng PC cho trung vị 39,0 và 37,3 ms tương ứng. Thời gian tuyệt đối thay đổi giữa các lượt. Hai phép so đều giữ thứ tự chạy luân phiên trong từng cặp. Các con số này đo một yêu cầu BEATs. Độ trễ thông báo còn gồm thời gian thu đủ âm thanh, truyền và xác nhận sự kiện.

## Nghiệm thu trên thiết bị

Mã iOS hiện có cùng hợp đồng báo hiệu với máy chủ Windows. Lần ghép đầu cần địa chỉ HTTPS của PC, khóa nguồn và quyền mạng nội bộ, camera, mic nếu dùng. Giữ nguồn và trang xem ở trước. Chất lượng Wi-Fi, góc camera thật, hồng ngoại ban đêm, vận hành xuyên đêm và thông báo tới điện thoại khóa màn hình cần phép đo riêng. Mất điểm mặt, có vật che, nằm sấp và ngủ là các nhãn khác nhau. [Kết quả từng chức năng quan sát](infant-observations.md) · [Đối chiếu bộ dò mặt với nhãn](face-localization.md)

## Dựng lại phép đo trên PC

Các lệnh sau dùng PowerShell từ thư mục dự án. Bộ kiểm tra chạy máy chủ riêng trên cổng tạm và đọc các tệp khớp manifest.

```powershell
$python = '.local/analysis-venv/Scripts/python.exe'
$pkg = '.local/KoBi-PC/KoBi-Video'
$settings = powershell.exe -NoProfile -ExecutionPolicy Bypass -File "$pkg/tools/windows/Start-CanhNoiLan.ps1" -PrepareOnly -Json | ConvertFrom-Json
$ip = ([uri]$settings.url).Host
node --test
py tools/check_windows_camera_launcher.py $pkg
& $python tools/check_live_recovery.py $pkg --out .local/recovery.json
& $python tools/benchmark_live.py $pkg .local/ave-replay .local/plos-replay .local/commons-replay --lan-ip $ip --out .local/webcam-results.json
py tools/summarize_live.py .local/webcam-results.json --out .local/webcam-results.csv
```

Nếu máy bị ngắt khi phát, chạy lại với `--retry-from .local/webcam-results.json` và một đường dẫn đầu ra khác. Công cụ tổng hợp đối chiếu mã băm, chọn lượt đầy đủ đầu tiên cho mỗi video và lưu cả số lượt. Thêm `--camera-720p` để dùng kích thước và tốc độ khung hình mà mã nguồn iOS yêu cầu.
