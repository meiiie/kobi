# Nhận diện khuôn mặt trong video trên Windows

KoBi dùng YuNet để khoanh khuôn mặt, kể cả khi video chỉ có phần đầu. Mỗi lần phân tích, KoBi xét cùng một khung ở bốn góc quay 0°, 90°, 180°, 270° rồi gộp các hộp chồng nhau. **Chọn vùng** cắt từ khung hình gốc trước khi thu nhỏ cho YuNet và MoveNet. Khi có nhiều mặt, KoBi hiển thị trạng thái để người xem chọn vùng của bé. Khi bộ dò mất mặt, có thể do mặt quá nhỏ, quay đi, thiếu sáng hoặc có vật che. Người xem có thể đánh dấu nguyên nhân khi xem lại. [Trọng số và giấy phép YuNet](https://github.com/opencv/opencv_zoo/tree/48b10fa505aeb51fbd127fc60a5c660040e823b7/models/face_detection_yunet)

## So trên cùng 200 ảnh trẻ

Dùng trọn phần test chính thức InfAnFace. Một lần tìm đúng cần hộp dự đoán chồng khít với hộp bao 68 điểm mặt do người gán nhãn, với IoU từ 0,50. Một ảnh có một mục tiêu được gán nhãn. Các nhóm con có thể trùng nhau. [InfAnFace, ICPR 2022](https://github.com/ostadabbas/Infant-Facial-Landmark-Detection-and-Tracking)

| Ảnh | YuNet ảnh gốc | YuNet bốn hướng | Lớp mặt của YOLOv9 trong dự án PINTO |
|---|---:|---:|---:|
| Toàn bộ, 200 | 104 | **137** | 107 |
| Mặt nghiêng trong khung hình, 73 | 3 | **36** | 12 |
| Mặt quay sang bên, 25 | 7 | **11** | 10 |
| Có phần khuôn mặt bị che, 28 | 13 | **19** | 12 |

Chọn ngưỡng trên 210 ảnh train và 33 ảnh COCO128 có nhãn vật thể, không có nhãn người. Trong bốn ngưỡng thử, 0,90 đạt 113/210 ảnh khớp mục tiêu duy nhất và 0/33 ảnh đối chứng có hộp. Ngưỡng 0,80 tìm đúng nhiều hơn (163/210), nhưng có một ảnh đối chứng hiện hộp. KoBi dùng ngưỡng 0,90. Trên 32 đối chứng dành riêng để kiểm tra, có 0 ảnh hiện hộp. Đây là số đo theo ảnh, chưa xác định được số lần báo nhầm trong một đêm. [COCO128](https://docs.ultralytics.com/datasets/detect/coco128/)

PINTO cần tìm đầu trước, sau đó mô hình HFHPE ước lượng góc quay trên phần đầu đã cắt. Tôi chạy cả YOLOv9 và HFHPE. Trong 134 ảnh mà YOLO khoanh đúng đầu để so được với nhãn, sai lệch tuyệt đối trung vị của góc nghiêng trong mặt phẳng ảnh là 3,17° và phân vị 90 là 10,56°. Góc tham chiếu lấy từ đường nối tâm hai mắt. Phép đo này chưa kiểm tra xoay trái/phải, cúi/ngửa hay tư thế toàn thân. Trên CPU của máy này YuNet bốn hướng mất trung vị 19,5 ms mỗi khung, phân vị 95 là 26,5 ms. YOLO mất tương ứng 96,8 và 117,3 ms trước bước ước lượng góc. Đây là thời gian suy luận cục bộ trên ảnh, chưa tính truyền khung từ trình duyệt. [Mô hình, mã và trọng số PINTO](https://github.com/PINTO0309/High-Angle_Robust_Fast_Head_Pose_Estimation/tree/58d0740a4419874d99767662700c1857e193f41e)

## Góc nhìn từ nôi

Lấy mỗi ảnh thứ năm trong 120 ảnh CribHD-C, từ 00 đến 115. Tôi đánh dấu qua quan sát trước khi đo. Trong 15 ảnh búp bê thấy cả mũi và miệng, hộp mặt chứa đúng điểm giữa mặt ở **3/15** khi dùng toàn ảnh. Khi biết vị trí và chọn vùng vuông quanh mặt có cạnh bằng 40% cạnh ngắn của ảnh gốc, kết quả là **10/15**. Cách đo thứ hai tương ứng người xem đã chọn đúng vùng. Đây là kết quả trên búp bê và tiêu chí điểm nằm trong hộp khác tiêu chí IoU trên InfAnFace. [CribNet và dữ liệu CribHD](https://github.com/ostadabbas/CribNet)

Trong chín ảnh còn lại, có năm ảnh vật che ít nhất một phần mặt, hai ảnh quay lưng và hai ảnh khó xác định. Cả chín đều cho hộp rỗng khi dùng toàn ảnh. Mười hai ảnh có mũi và miệng nhìn thấy cũng cho hộp rỗng. Vì thế KoBi dùng lời nhắc *Chưa tìm thấy khuôn mặt*. Việc đánh dấu *Mặt bị che* vẫn thuộc về người xem.

## Chạy lại

Đã phát video Akiyo ở tốc độ 1× bằng Chrome với gói Windows đã giải nén. Trong đoạn quay nghiêng 90°, cả 34 lần lấy mẫu đều có một mặt. Trong đoạn ghép hai mặt từ cùng video, cả 34 lần đều có hai mặt. Sau khi kéo chọn nửa trái bằng chuột, phép kiểm tra điểm ảnh xác nhận khung xanh nằm trong nửa đã chọn. Trên video hoa có tiếng khóc, cả 18 lần lấy mẫu đều trả về 0 mặt và nhật ký vẫn ghi nhận tiếng khóc. [Video Akiyo từ kho Xiph](https://media.xiph.org/video/derf/)

Các lệnh dùng NumPy, Pillow, OpenVINO và LiteRT. Đặt dữ liệu nghiên cứu ngoài gói phát hành. Thư mục làm việc chứa `yunet.onnx`, hai tệp trọng số nguyên tên từ release PINTO, `labels.csv`, `images/<image-set>/<filename>` của InfAnFace, `coco128/` và `crib/cribhdcNN.jpg` của CribHD-C.

```powershell
python tools/calibrate_face.py .local/face-check
python tools/evaluate_faces.py .local/face-check --out .local/face-check/comparison.json
python tools/evaluate_crib_faces.py .local/face-check
```
