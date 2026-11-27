# Quy tắc làm việc cho dự án

## Bắt buộc

- Tuyệt đối không dùng subagent. Không tạo, gọi, giao việc hoặc chuyển tiếp cho subagent dưới bất kỳ hình thức nào. Tự thực hiện toàn bộ việc khảo sát, thiết kế, triển khai, rà soát và kiểm thử.
- Chỉ dùng dữ liệu mẫu hoặc cảnh thử không có trẻ khi phát triển. Nghiệm thu trên iPad thật và cấp quyền camera/mic thực hiện sau khi hoàn thiện phần mềm, theo yêu cầu của chủ dự án.
- Mặc định xử lý cục bộ. Giữ hình, tiếng, khóa truy cập và dữ liệu phiên ngoài Git và log. Chỉ dùng quyền và thiết bị đã được chủ dự án cấp.
- Chỉ hiển thị `Trực tiếp` khi trình phát nhận khung hình mới. Phân biệt mất hình, hình không đủ rõ và không có sự kiện.
- Dùng tên sản phẩm **KoBi**, chữ ký **Neko Core** ở vị trí thương hiệu. Duy trì mã định danh và khóa dữ liệu đã phát hành để cập nhật tại chỗ.
- Mỗi màn hình có một hành động chính. Dùng một dòng cho việc cần làm tiếp theo, đưa trợ giúp chi tiết vào Hướng dẫn và giữ bố cục dễ đọc khi phóng to.
- Giữ phạm vi sản phẩm ở mức hỗ trợ quan sát. Các chức năng sinh hiệu và phòng SIDS nằm ngoài phạm vi.

## Thay đổi và xác minh

- Dùng `karpathy-guidelines` khi viết, sửa hoặc rà mã. Thay đổi nhỏ nhất cần thiết và xác minh qua luồng người dùng.
- Chạy `node --test` cho logic, giao thức và máy chủ. Chạy `swift test` trong `ios/MonitorCore` khi có Swift. Xem README cho các bước kiểm tra trình duyệt và Xcode.
- Ghi kết quả theo phạm vi kiểm tra. Phân biệt dữ liệu mẫu, trình duyệt thật, build native và thử trên thiết bị vật lý.

## Mô hình và pstack

- Ưu tiên chất lượng trên trẻ, phòng và phiên quay chưa gặp. Giữ cùng dữ liệu và nhãn khi so các mô hình. Đo riêng độ trễ xử lý, độ dài video đầu vào, số lần bỏ sót, báo nhầm và trả chưa rõ. Chọn cấu hình GPU sau khi đo chất lượng.
- Danh sách mô hình đang chạy ở `docs/kobi-model-inventory.md`. Kết quả che mặt, nằm sấp và ngủ/thức ở `docs/visual-tracking-validation.md`. Nghiên cứu và thí nghiệm ngày 25/11 ở `docs/model-research-2026-11-25.md`.
- Quyết định về luồng nhận diện, phép so d1 và chính sách khi thiếu tín hiệu ở `docs/recognition-pipeline.md`. Dùng đường chạy mặc định để xác minh sau khi dọn trọng số nghiên cứu.
- Dùng pstack theo công việc. Trước khi chấm mô hình, đọc `.agents/skills/principle-explain-the-number/SKILL.md`. Khi đo hiệu năng, dùng `.agents/skills/benchmark-checklist/SKILL.md`. Trước khi bàn giao, đối chiếu kết quả thực tế theo `.agents/skills/principle-prove-it-works/SKILL.md`. Tự thực hiện từng bước.
