# AGENTS.md — Hướng dẫn tổng quan dự án HERMEX

## 1. Giới thiệu dự án
**HERMEX** là hệ thống quang - điện tử để bàn (chi phí linh kiện < 1.000.000đ) mô phỏng giao thức phân phối khóa lượng tử **BB84** bằng ánh sáng phân cực thật, phục vụ giáo dục STEM và thực nghiệm bảo mật tầm gần giữa 2 máy tính trong mạng nội bộ (LAN).
- **Trạm phát (Alice · Hộp DT-7009C #1 · Adapter 5V 2A)**: ESP32-C3 Super Mini điều khiển Servo `MG996R` (`GPIO 4`) xoay phim phân cực theo 4 góc BB84 (`+`: `0°`=0, `90°`=1; `×`: `45°`=0, `135°`=1) và đóng/cắt/PWM Laser đỏ `SYD1230` (650 nm) qua transistor `2SC1815` + trở `R1 47Ω` tại `GPIO 3` (LEDC `2500 Hz`, 8-bit `0–255`).
- **Trạm thu (Bob · Hộp DT-7009C #2 · Adapter 5V 1A + 2000µF)**: ESP32-C3 xoay Servo `MG996R` (`GPIO 4`, bước mềm `5°/18 ms`) chọn cơ sở `+` (`0°`) hoặc `×` (`45°`) và đọc module quang trở `LM393` (`AO` → `GPIO 1`, ADC 12-bit).
- **Điểm kỹ thuật cốt lõi**:
  1. **Tự hiệu chuẩn sáng/tối 2D & trừ nền mỗi lượt**: Hiệu chuẩn theo từng góc (`0°`, `45°`) và đo cặp `ADC_dark` (tắt Laser) → `ADC_light` (bật `L:<pwm>`) ngay trong mỗi lượt để triệt nhiễu đèn phòng.
  2. **Kết hợp QBER + mức sáng chuẩn hóa $L$** để tách bạch 3 trạng thái: **Đèn Xanh** (an toàn), **Đèn Vàng** (vật cản che tia, $L < 24\%$, không báo nhầm Eve), và **Đèn Đỏ** (bất thường phân cực — bắt được cả **góc điểm mù $22{,}5^\circ$** khi QBER vẫn thấp nhưng $L \approx 65\text{–}73\% < 78\%$).
  3. **Mật mã sau tạo khóa**: Sifting → Lấy mẫu kiểm tra → Sửa lỗi Parity → Băm **SHA-256** → Mã hóa **AES-256-GCM** cho tin nhắn và tệp tin (khóa bí mật không bao giờ truyền qua Wi-Fi/LAN).

## 2. Cấu trúc thư mục chính
- `Hermex_app/`: Ứng dụng PyQt6 trung tâm (**Hermex Studio v3**):
  - `Hermex_app.py`: Điểm khởi chạy chính (`--role alice|bob`, `--mode learn|lab`).
  - `core/`: Tầng nghiệp vụ gồm `qkd_engine.py` (BB84, Parity, AES-256-GCM), `calibration.py` (`calib_2d.json`, phân tích môi trường), `hardware.py` (ESP32-C3 thật & Sa bàn Giả lập Malus `VirtualBenchConfig`), `lan_transport.py` (UDP Auto-Discovery cổng `5051`, TCP duy trì liên tục cổng `5050`, Heartbeat & Chẩn đoán Firewall), `protocol_session.py` (state machine đa nhiệm).
  - `ui/`: Giao diện Hybrid 2 tông Đỏ Alice (`#B00E37`) / Xanh Bob (`#1F2FBF`) vuông vức 100% (`border-radius: 0px`), cột trái gọn 3 bước (giữ rõ IP/LAN + nút `Thử 1 mình`), bên phải 3 tab mặc định (`Sa bàn & Tạo khóa` dùng `optical_bench_2d.py` 2 vòng kính xoay 60 FPS + hạt photon bay; `Chơi Game 4 Màn` trong `bb84_game.py` kết hợp Hứng photon & Đóng dấu bắt Eve 22,5°; `Nhắn tin mật` trong `chat_panel.py`). Công cụ nâng cao (`calibration_wizard.py`, `circuit_viewer.py` xem 4 SVG + BOM, `optical_bench_3d.py` OpenGL 32 chi tiết, `help_coach.py` Mini-Lab, Tab Nhật ký) gom gọn vào menu `⚙ Kỹ thuật ▾`.
  - `assets/`: Chứa `hermex_model_3d.json` (mesh 3D 32 chi tiết) và `diagrams/` (4 sơ đồ SVG mạch điện chuẩn).
- `web/`: Trang thuyết trình HTML/CSS/JS tĩnh và trình xem 3D WebGL nâng cấp (`mo-hinh-3d.html`, `js/mo-hinh.js`, `js/mo-hinh-data.js`, `css/mo-hinh.css`).
- `firmware/`: Mã nguồn Arduino cho ESP32-C3 Super Mini (`hermex_alice_esp32c3/`, `hermex_bob_esp32c3/`, giao thức Serial `115200` baud).
- `experiments/` & `data/`: Bộ công cụ chạy và phân tích thực nghiệm TN0–TN5 (`run_experiments.py`, `analyze_and_plot.py`).
- `hardware/`: Bản vẽ FreeCAD (`.FCStd`), file in 3D STL và sơ đồ hàn.
- `scripts/export_3d_model.py`: Script trích xuất mesh 3D từ bản vẽ FreeCAD sang `web/` và `Hermex_app/assets/`.
- `test/`: Bộ kiểm thử (`test_hermex_v3.py`, `test_pipeline.py`, `check_step1.py`).
- `PyQt6/`, `src/`, `QThread/`, `TCP/`, `ESP32/`: Mã nguồn đời trước giữ lại để tham khảo lịch sử; không phát triển tính năng mới tại đây.

## 3. Lệnh chạy nhanh (Windows · Python 3.14)
- **Mở ứng dụng (2 cửa sổ trên cùng 1 máy hoặc 2 máy LAN)**:
  - Máy Alice: `py -3.14 Hermex_app/Hermex_app.py --role alice`
  - Máy Bob: `py -3.14 Hermex_app/Hermex_app.py --role bob`
- **Chạy kiểm thử tích hợp v3 (6 bài test: 3D, Malus 5 tình huống, AES text, LAN 2 trạm + Eve 22,5°, GUI 2D + SVG + OpenGL 3D, Chiến dịch Game 4 màn & Thử 1 mình)**:
  - `py -3.14 test/test_hermex_v3.py`
- **Xem mô hình 3D WebGL toàn màn hình**: Mở `web/mo-hinh-3d.html` trên trình duyệt.

## 4. Quy tắc cho Agent khi làm việc với repo
1. **Giữ chuẩn Python & phụ thuộc**: Dùng `py -3.14` với các thư viện trong `requirements.txt` (`PyQt6`, `opencv-python`, `numpy`, `pyserial`, `cryptography`, `matplotlib`). Không tự ý thêm dependency nặng như `PyQt6-WebEngine`.
2. **Bảo mật giao thức BB84**: Tuyệt đối không gửi bit khóa bí mật, `alice_bits` hay `alice_angles` qua TCP khi chạy phần cứng thật; gói tin LAN chỉ trao đổi tên cơ sở (`+/×`), chỉ số mẫu, parity và bản mã AES-GCM.
3. **Tách biệt tầng code**: Logic BB84/mạng/phần cứng đặt trong `Hermex_app/core/`; code giao diện đặt trong `Hermex_app/ui/`.
4. **Tương thích Firmware**: Giữ nguyên giao thức Serial ESP32-C3 (`<angle>\n` -> `OK:<angle>`, `L:<pwm>` / `LON` / `LOFF` -> `LASER:<pwm>` ở Alice; `<angle>,<wait_ms>\n` và `R\n` -> `LDR:<val>` ở Bob).
5. **Trung thực khoa học**: Khi viết nội dung học tập cho học sinh, luôn nêu rõ đây là mô hình mô phỏng bằng laser cổ điển (chưa phải photon đơn lẻ) theo đúng giới hạn đề tài.
6. **Kiểm tra trước khi kết thúc**: Sau mọi thay đổi code, chạy `py -3.14 test/test_hermex_v3.py` và dọn sạch file tạm sinh ra trong quá trình thử nghiệm.
