# Nghiên cứu → quyết định, không phải moodboard để sao chép

Đọc từ nguồn chính ngày 30/11/2026. Các tác giả không tham gia hay chứng nhận KoBi.

| Tham chiếu | Điều học được | Áp dụng vào KoBi | Không lấy |
|---|---|---|---|
| [Dieter Rams / Vitsœ — Ten principles](https://www.vitsoe.com/us/about/good-design) | Hữu ích, dễ hiểu, kín đáo và trung thực; màu và chi tiết phải có lý do. | Màn chờ sáng, một CTA; nhãn trạng thái dựa vào khung hình thật, không báo “an toàn”. | Không giả thiết bị Braun, không thêm núm vặn trang trí. |
| [Michael Bierut / Pentagram — MIT Media Lab](https://www.pentagram.com/work/mit-media-lab) | Một lưới cố định có thể tạo ra một hệ thống nhất quán trên nhiều bề mặt. | Cùng trục căn lề, quy mô chữ và nhịp khoảng cách cho camera, nhật ký, hướng dẫn, mẫu component. | Không sao chép logo ML hay dùng lưới 7×7 như một công thức trang trí. |
| [GravityHub](https://github.com/meiiie/gravity-hub), `lab/tokens/tokens.css`, `web/src/index.css` | Token ngữ nghĩa, rail cố định, canvas mở; màu sáng/đêm và phản hồi nhẹ dùng chung. | Token runtime riêng, rail nhường diện tích cho nội dung; timing 140/220 ms và giảm chuyển động. | Không mang UI chat, mật độ chữ lập trình hay toàn bộ React vào KoBi. |

## Hướng thẩm mỹ: Quiet Instrument

Giấy ngà, mực than pha xanh, một sắc lá trầm. Logo gợi một khung quan sát mở, nét minh họa trùng cùng ngôn ngữ. Màu nền đêm là than trung tính, không xanh neon. Không đổi màu chỉ để tạo cảm giác “AI”.

## Những lỗi cụ thể của bản cũ

- Màn đen chờ rất lớn, dù chưa có nội dung; thu hút mắt vào phần chưa thể dùng.
- Kết nối, nhật ký, thông tin kỹ thuật đều thành thẻ nổi có trọng lượng gần nhau.
- Thanh tiêu đề gom nhiều nút, thương hiệu nhỏ; thiếu vùng công cụ ổn định.
- Chữ Allo dày và bo, cộng nút xanh bão hòa tạo sắc thái demo công nghệ.

Không đánh giá chất lượng bằng tên nhà thiết kế. Đánh giá trên app chạy thật, ở kích thước nhỏ và có bàn phím, với trạng thái rỗng lẫn phiên phát.

## Phương pháp

Đã đọc Karpathy Guidelines từ [nguồn](https://github.com/forrestchang/andrej-karpathy-skills/blob/main/skills/karpathy-guidelines/SKILL.md): giới hạn thay đổi vào presentation và asset, không refactor pipeline. pstack upstream hiện 0.15.49; `principle-prove-it-works` trong repo có SHA-256 trùng upstream tại lúc đối chiếu. Dùng nguyên tắc xác minh trực tiếp, không gọi subagent.
