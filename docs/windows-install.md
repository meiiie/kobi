# Cài KoBi từ Windows

Giải nén và mở `KoBiSetup.exe`. Đăng nhập Apple ID trong KoBi Setup, cắm iPhone rồi bấm **Cài KoBi**. [Hướng dẫn nhanh](windows-quickstart.html)

Để phân tích video ngay trên PC, mở **KoBi-Video.cmd** trong gói **KoBi-Video-Windows-x64.zip** rồi chọn tệp. Mở **Tùy chọn khác** để chọn IPA khác hoặc tạo hồ sơ Wi-Fi. Mở `Setup-KoBi.cmd` để khởi động máy chủ LAN.

## Chọn cách cài

| Cách dùng | Thiết bị nhận được gì | Duy trì |
|---|---|---|
| Web app trong Wi-Fi nhà | Biểu tượng KoBi trên màn hình chính. Mở được trang xem và trang phát. Dùng ngay với bộ Setup Windows. | PC chạy máy chủ. Giữ địa chỉ IP LAN ổn định và cài hồ sơ tin cậy một lần cho mỗi thiết bị. |
| Native qua USB | App SwiftUI được ký theo tài khoản và thiết bị. KoBi Setup có sẵn IPA và bộ ký trên Windows. | Với Apple Account miễn phí, profile có hạn 7 ngày. Dùng cùng tài khoản khi gia hạn hoặc cập nhật. |

Khi phát hoặc xem qua LAN, phiên bản hiện tại vẫn cần PC để xác thực và ghép phiên WebRTC. iPhone 14 Pro chạy iOS 27.0 là thiết bị phù hợp để thử cả hai đường. Kết quả trên thiết bị được ghi sau khi thử thực tế.

## Cài bản web lên màn hình chính

1. Giải nén `KoBi-Setup-Windows-x64.zip` vào một thư mục của bạn. Mở `Setup-KoBi.cmd`. Chọn **1** để mở trình phân tích video trên PC, hoặc chọn **3** để tạo hồ sơ và lấy khóa cho chế độ Wi-Fi.
2. Chuyển riêng tệp `KoBi-LAN.mobileconfig` từ đường dẫn hiện trên PC bằng kênh cá nhân bạn tin cậy, chẳng hạn đính kèm vào thư gửi cho chính bạn và mở bằng Mail trên iPhone. Vào **Cài đặt → Đã tải về hồ sơ** để cài. Tên profile trên điện thoại phải khớp tên hiện trên PC. [Apple về cách cài profile](https://support.apple.com/en-us/102400)
3. Trên iPhone, mở **Cài đặt → Cài đặt chung → Giới thiệu → Cài đặt tin cậy chứng nhận**. Bật tin cậy cho chứng chỉ có tên trong hồ sơ vừa tạo. Hồ sơ chứa chứng chỉ công khai. Khóa riêng và khóa truy cập nằm trong vùng dữ liệu riêng của tài khoản Windows. [Apple về cài và tin cậy chứng chỉ](https://support.apple.com/en-us/102390)
4. Trong Setup trên PC, chọn **2**. Kết nối iPhone và PC cùng Wi-Fi. Mở địa chỉ HTTPS hiện trên PC trong Safari. Chọn **Chia sẻ → Thêm vào MH chính** rồi bật **Mở dưới dạng ứng dụng web**. Lần sau mở biểu tượng KoBi. [Apple về web app trên iOS 27](https://support.apple.com/guide/iphone/open-as-web-app-iphea86e5236/27/ios/27)
5. Dùng khóa **Watch** để xem hoặc khóa **Source** để phát. Chỉ cấp quyền camera khi chọn phát. Giữ thiết bị phát ở foreground. Để xem bằng Chrome hoặc Edge trên PC, dùng chứng chỉ công khai `KoBi-LAN.cer` do chính Setup tạo và nhập vào kho **Trusted Root Certification Authorities** của tài khoản Windows hiện tại. Đóng và mở lại trình duyệt nếu cần. Máy Windows chỉ cần thao tác này một lần cho CA đó.

Setup dùng lại CA và hai khóa khi chạy lại. Nếu PC có nhiều địa chỉ riêng, chỉ định địa chỉ card Wi-Fi. Nếu Windows Firewall chặn truy cập, cho phép tiến trình Node trên mạng **Private** của bạn. Giữ nguyên địa chỉ và cổng để biểu tượng cũ tiếp tục hoạt động. Khi địa chỉ PC đổi, chạy lại Setup với địa chỉ mới để cấp chứng chỉ máy chủ từ cùng CA, sau đó tạo biểu tượng cho địa chỉ mới. Gỡ hồ sơ KoBi trong Cài đặt nếu dừng dùng CA đó.

```powershell
.\tools\windows\CanhNoi-LAN.cmd -Ip 192.168.1.11 -PrepareOnly -ShowKeys
.\tools\windows\CanhNoi-LAN.cmd -Ip 192.168.1.11
```

## Build IPA và cài qua USB

1. Trong checkout mã nguồn, chạy **Actions → KoBi · iOS IPA → Run workflow** trên GitHub có quyền. Workflow macOS chạy Swift tests, build thiết bị arm64 và xuất `KoBi-iOS-unsigned`. Trên máy Mac có Xcode có thể chạy `bash tools/package-ios.sh` để tạo cùng cấu trúc. [GitHub-hosted runners](https://docs.github.com/en/actions/reference/runners/github-hosted-runners)
2. Bản Setup có thư mục `ios-package` sẽ tự kiểm tra IPA đi kèm. Với một bản build mới, tải và giải nén artifact, giữ `KoBi.ipa` cạnh `KoBi.ipa.sha256` rồi chọn **Tùy chọn khác → Chọn IPA khác**. Setup kiểm tra hash, bundle, phiên bản và kiểu binary.
3. Đăng nhập Apple ID trong KoBi Setup. Sau khi xác minh, cắm một iPhone đã mở khóa rồi chọn **Cài KoBi**. Nếu iOS yêu cầu, bật **Developer Mode** trên điện thoại. [Apple Developer Mode](https://developer.apple.com/documentation/xcode/enabling-developer-mode-on-a-device)
4. Mở KoBi trên iPhone. So sánh phiên bản và số build ở cuối màn hình với `build-info.txt`. Chọn vai trò và ghép LAN khi dùng camera. Với Apple Account miễn phí, theo dõi mốc 7 ngày và gia hạn bằng cùng tài khoản, bundle và công cụ ký. [Apple về Personal Team](https://developer.apple.com/help/account/basics/about-your-developer-account)

Nếu ưu tiên tự động gia hạn, có thể chọn AltStore Classic và AltServer Windows ngay từ lần cài đầu. AltStore thử gia hạn trong nền khi AltServer và điện thoại liên lạc được. Kiểm tra ngày hết hạn trong AltStore, nhất là khi PC thường tắt. [Cài AltStore Classic trên Windows](https://faq.altstore.io/altstore-classic/how-to-install-altstore-windows) · [Cách AltStore gia hạn](https://faq.altstore.io/altstore-classic/your-altstore)

## Cách áp dụng kiến trúc cài đặt của Poki

Poki phát hành IPA đã build trước. Bộ cài có màn hình tài khoản và xử lý ghép USB, ký và cài bằng đội phát triển của người dùng. [Poki Setup tại commit đã đọc](https://github.com/JosssphZhou/poki/blob/bc22d6f11ec158cbc2de0aa0745c1a557eca3594/desktop/README.md)

KoBi Setup đóng gói bộ ký iPASide 1.2.17 với Python và zsign trong `runtime/signer`. Màn hình tài khoản là của KoBi. Bộ ký dùng dịch vụ Anisette để lấy dữ liệu nhận diện thiết bị rồi xác thực với Apple. KoBi chuyển mật khẩu và mã xác minh trực tiếp qua bộ nhớ phiên, còn Windows DPAPI bảo vệ dữ liệu phiên và tệp JSON chứa khóa ký trong hồ sơ Windows của KoBi. Giấy phép đi kèm bộ ký. [Bản phát hành iPASide](https://github.com/pwnapplehat/iPASide/releases/tag/v1.2.17) · [Mã nguồn zsign](https://github.com/zhlynn/zsign)

Nếu Apple báo đã đạt giới hạn chứng chỉ, dùng iLoader trên máy còn giữ khóa ký gốc để ký KoBi bằng chứng chỉ hiện có. Mở **Tùy chọn khác** để chép đường dẫn IPA và chọn **Import IPA** trong iLoader. [Cách iLoader ký IPA](https://iloader.app/)

Poki Setup thêm mã đội phát triển vào mã định danh ban đầu của IPA. Luồng cài Poki còn cấu hình nhóm ứng dụng và chuyển dữ liệu ghép nối cho Poki, nên với KoBi hãy dùng luồng nhập IPA của iLoader khi có sẵn khóa ký. [Mã định danh khi ký trong Poki](https://github.com/JosssphZhou/poki/blob/bc22d6f11ec158cbc2de0aa0745c1a557eca3594/desktop/core/src/sign/mod.rs) · [Luồng cài Poki](https://github.com/JosssphZhou/poki/blob/bc22d6f11ec158cbc2de0aa0745c1a557eca3594/desktop/core/src/setup.rs)
