# AGENTS.md - Hướng dẫn tổng quan dự án HERMEX

## 1. Giới thiệu dự án
**HERMEX** là hệ thống quang - điện tử để bàn (chi phí linh kiện < 1.000.000đ) mô phỏng giao thức phân phối khóa lượng tử **BB84** bằng ánh sáng phân cực thật, phục vụ giáo dục STEM và thực nghiệm bảo mật tầm gần giữa 2 máy tính trong mạng nội bộ (LAN).
- **Trạm phát (Alice · Hộp DT-7009C #1 · Adapter 5V 2A)**: ESP32-C3 Super Mini điều khiển Servo `MG996R` (`GPIO 4`) xoay phim phân cực theo 4 góc BB84 (`+`: `0°`=0, `90°`=1; `×`: `45°`=0, `135°`=1) và đóng/cắt/PWM Laser đỏ `SYD1230` (650 nm) qua transistor `2SC1815` + trở `R1 47Ω` tại `GPIO 3` (LEDC `2500 Hz`, 8-bit `0-255`).
- **Trạm thu (Bob · Hộp DT-7009C #2 · Adapter 5V 1A + 2000µF)**: ESP32-C3 xoay Servo `MG996R` (`GPIO 4`, bước mềm `5°/18 ms`) chọn cơ sở `+` (`0°`) hoặc `×` (`45°`) và đọc module quang trở `LM393` (`AO` -> `GPIO 1`, ADC 12-bit).
- **Điểm kỹ thuật cốt lõi**:
  1. **Tự hiệu chuẩn môi trường thật 2D & trừ nền mỗi lượt**: Không hiển thị sẵn ngưỡng cứng từ đầu; luôn đo `ADC_dark` + 4 cặp góc sáng/tối (`0°/90°/45°/135°`) chung 1 đường ống cho cả Mạch thật và Mô phỏng để suy ra ngưỡng động `(t_q, t_l, t_block, wait_ms)` phù hợp căn phòng.
  2. **Kết hợp QBER + mức sáng chuẩn hóa $L$** tách bạch 3 trạng thái: **Đèn Xanh** (an toàn), **Đèn Vàng** (vật cản che tia, không báo nhầm Eve), và **Đèn Đỏ** (bất thường phân cực - bắt gọn cả **góc điểm mù $22,5^\circ$** khi QBER thấp nhưng $L \approx 65-73\% < t_l$).
  3. **Mật mã sau tạo khóa**: Sifting -> Lấy mẫu kiểm tra -> Sửa lỗi Parity -> Băm **SHA-256** -> Mã hóa **AES-256-GCM** cho tin nhắn và tệp tin (khóa bí mật không bao giờ truyền qua Wi-Fi/LAN).

## 2. Cấu trúc thư mục chính
- `Hermex_app/`: Ứng dụng PyQt6 trung tâm (**Hermex Studio v3**):
  - `Hermex_app.py`: Điểm khởi chạy chính (`--role alice|bob`, `--mode learn|lab`).
  - `core/`: Tầng nghiệp vụ gồm `qkd_engine.py` (BB84, Parity, AES-256-GCM), `calibration.py` (hiệu chuẩn 2D thật, tính ngưỡng động `compute_adaptive_thresholds`, bù lệch góc `servo_trim`), `hardware.py` (ESP32-C3 thật tự dò nền & test nhanh Servo/Laser, Sa bàn Giả lập Malus), `esp32_flasher.py` (đọc trực tiếp `firmware/firmware_manifest.json` + tự kiểm tra SHA-256 `.ino`, nạp qua `arduino-cli`/`esptool`, quét & cài Driver CH340/CP2102), `lan_transport.py` (UDP Auto-Discovery `5051`, TCP `5050`, Heartbeat & Chẩn đoán Firewall), `wifi_hotspot.py` (1 chạm bật/tắt Windows Mobile Hotspot qua WinRT), `sound_fx.py` (âm thanh 8-bit chiptune offline), `protocol_session.py` (state machine đa nhiệm).
  - `ui/`: Giao diện Đảo gương Alice (trái · `#B00E37`) <-> Bob (phải · `#1F2FBF`) vuông vức 100% (`border-radius: 0px`), co giãn đa tỷ lệ màn hình (`1024×768` đến `1920×1080`), tối ưu máy yếu (`QPixmap` cache nền tĩnh, animation theo `dt` thực, 30/60 FPS, tự dừng timer khi ẩn tab), dùng icon Pixel Art 16×16 (`pixel_sprites.py`): 3 tab chính (`Tạo khóa` dùng `optical_bench_2d.py` có HUD Malus, sóng phân cực & dải bit Sifting; `Chơi game` dùng `pixel_game.py` 3 chế độ độc lập có 2 màn hình tường, Combo & Bí mật lượng tử; `Nhắn tin` tích hợp `aes_visualizer.py` 3 chặng + thẻ khởi đầu thử nhanh 1 chạm). Kho tri thức lượng tử duy nhất đặt tại `quantum_cards.py` (dùng chung cho Sidebar, Game & `help_coach.py` 5 tab); công cụ `calibration_wizard.py`, `firmware_dialog.py`, `circuit_viewer.py`, `optical_bench_3d.py` nằm gọn trong Sidebar/`Cài đặt`.
  - `assets/`: Chứa `hermex_model_3d.json` (mesh 3D 32 chi tiết), `diagrams/` (4 sơ đồ SVG mạch điện chuẩn), `sprites/` (26 sprite Pixel Art `16×16` CC0) và `sfx/` (8 hiệu ứng âm thanh 8-bit WAV).
- `firmware/`: Nguồn duy nhất (Single Source of Truth) cho Arduino ESP32-C3 (`firmware_manifest.json`, `hermex_alice_esp32c3/`, `hermex_bob_esp32c3/`, Serial `115200` baud).
- `web/`: Trang thuyết trình HTML/CSS/JS tĩnh và trình xem 3D WebGL (`mo-hinh-3d.html`).
- `experiments/` & `data/`: Bộ công cụ chạy và phân tích thực nghiệm TN0-TN5 (`run_experiments.py`, `analyze_and_plot.py`).
- `hardware/` & `scripts/`: Bản vẽ FreeCAD (`.FCStd`), file STL, sơ đồ hàn và `export_3d_model.py`.
- `test/`: Bộ kiểm thử tích hợp (`test_hermex_v3.py`, `test_pipeline.py`, `check_step1.py`).
- `PyQt6/`, `src/`, `QThread/`, `TCP/`, `ESP32/`: Mã nguồn đời trước giữ lại để tham khảo lịch sử; không phát triển tính năng mới tại đây.

## 3. Lệnh chạy nhanh (Windows · Python 3.14)
- **Mở ứng dụng (2 cửa sổ trên cùng 1 máy hoặc 2 máy LAN)**:
  - Máy Alice: `py -3.14 Hermex_app/Hermex_app.py --role alice`
  - Máy Bob: `py -3.14 Hermex_app/Hermex_app.py --role bob`
- **Chạy kiểm thử tích hợp v3**: `py -3.14 test/test_hermex_v3.py`
- **Xem mô hình 3D WebGL toàn màn hình**: Mở `web/mo-hinh-3d.html` trên trình duyệt.

## 4. Quy tắc cho Agent khi làm việc với repo
1. **Giữ chuẩn Python & phụ thuộc**: Dùng `py -3.14` với các thư viện trong `requirements.txt` (`PyQt6`, `opencv-python`, `numpy`, `pyserial`, `cryptography`, `matplotlib`). Không tự ý thêm dependency nặng như `PyQt6-WebEngine`.
2. **Bảo mật giao thức BB84**: Tuyệt đối không gửi bit khóa bí mật, `alice_bits` hay `alice_angles` qua TCP khi chạy phần cứng thật; gói tin LAN chỉ trao đổi tên cơ sở (`+/×`), chỉ số mẫu, parity và bản mã AES-GCM.
3. **Tách biệt tầng code & 1 nguồn sự thật**: Logic ở `Hermex_app/core/`; giao diện ở `Hermex_app/ui/`; firmware chỉ lưu tại `firmware/` (không copy `.ino` sang Python); nội dung vật lý lượng tử chỉ lưu tại `Hermex_app/ui/quantum_cards.py`.
4. **Chỉ dùng dấu gạch ngắn `-`**: Tuyệt đối không dùng dấu gạch dài (`U+2014`, `U+2013`) trong mã nguồn `Hermex_app/`, giao diện và `AGENTS.md`.
5. **Tương thích Firmware**: Giữ nguyên giao thức Serial ESP32-C3 (`<angle>\n` -> `OK:<angle>`, `L:<pwm>` / `LON` / `LOFF` -> `LASER:<pwm>` ở Alice; `<angle>,<wait_ms>\n` và `R\n` -> `LDR:<val>` ở Bob).
6. **Trung thực khoa học**: Luôn nêu rõ đây là mô hình mô phỏng bằng laser cổ điển (chưa phải photon đơn lẻ) theo đúng giới hạn đề tài.
7. **Kiểm tra trước khi kết thúc**: Sau mọi thay đổi code, chạy `py -3.14 test/test_hermex_v3.py` và dọn sạch file tạm / `__pycache__`.
