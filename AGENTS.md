# AGENTS.md - Hướng dẫn tổng quan & Quy chuẩn phát triển HERMEX

## 1. Giới thiệu & Hiện trạng dự án (Hermex Studio v7)
**HERMEX** là hệ thống quang - điện tử để bàn (chi phí linh kiện < 1.000.000đ) mô phỏng giao thức phân phối khóa lượng tử **BB84** bằng ánh sáng phân cực thật, phục vụ giáo dục STEM và thực nghiệm bảo mật tầm gần giữa 2 máy tính qua LAN.
- **Trạm phát (Alice · Hộp DT-7009C #1 · Adapter 5V 2A)**: ESP32-C3 Super Mini điều khiển Servo `MG996R` (`GPIO 4`) xoay phim phân cực 4 góc BB84 (`+`: `0°`=0, `90°`=1; `×`: `45°`=0, `135°`=1) và đóng/cắt/PWM Laser đỏ `MXD1230` (650 nm, 5 mW, DC 3-5V, < 40 mA) qua NPN `2N2222` (`E-B-C`) + trở `R1 10Ω` tại `GPIO 3` (LEDC `2500 Hz`, 8-bit `0-255`).
- **Trạm thu (Bob · Hộp DT-7009C #2 · Adapter 5V 1A + 2000µF)**: ESP32-C3 xoay Servo `MG996R` (`GPIO 4`, bước mềm `4°/20 ms`) chọn cơ sở `+` (`0°`) hoặc `×` (`45°`) và đọc module `LM393` (`AO` -> `GPIO 1`, ADC 12-bit, `ADC_11db`).
- **Trạng thái ổn định hiện tại (đã vượt 8/8 bài test tích hợp)**:
  1. **Tự hiệu chuẩn môi trường thật trước khi hiển thị ngưỡng**: Mới mở app luôn ẩn ngưỡng số cứng (`15% / 78%`), bắt buộc đo `ADC_dark` + 4 cặp góc `0°/90°/45°/135°` qua cùng 1 đường ống 2D cho cả Mạch thật và Mô phỏng để suy ra `(t_q, t_l, t_block, optimal_wait_ms)` phù hợp căn phòng.
  2. **Tách bạch 3 trạng thái bằng QBER + độ sáng $L$**: **Đèn Xanh** (an toàn), **Đèn Vàng** (vật cản che tia, không báo nhầm Eve), **Đèn Đỏ** (bất thường phân cực - bắt gọn cả góc điểm mù $22,5^\circ$ khi QBER thấp nhưng $L \approx 73\% < t_l$).
  3. **Mật mã khép kín**: Sifting -> Kiểm tra mẫu -> Sửa lỗi Parity -> Băm **SHA-256** -> Mã hóa **AES-256-GCM** cho tin nhắn và tệp tin.
  4. **Trải nghiệm STEM & Tiện ích 1 chạm**: Game Pixel Art 3 chế độ độc lập, Mini-Lab lượng tử 5 tab, Trình diễn AES-256-GCM 3 chặng (kèm thử ảnh mẫu), âm thanh 8-bit offline, phát Wi-Fi nội bộ 1 chạm (WinRT), và Nạp Firmware + Driver ESP32-C3 trực tiếp từ app.

## 2. Cấu trúc thư mục & Nguồn sự thật duy nhất (Single Source of Truth)
- `Hermex_app/`: Ứng dụng PyQt6 trung tâm:
  - `Hermex_app.py`: Điểm khởi chạy (`--role alice|bob`, `--mode learn|lab`, tự tìm Python 3.14-3.11 nếu thiếu PyQt6).
  - `core/`: `qkd_engine.py` (BB84, Parity, AES-256-GCM), `calibration.py` (hiệu chuẩn 2D thật, `compute_adaptive_thresholds`, `servo_trim`), `hardware.py` (Serial ESP32-C3 thật + Sa bàn ảo Malus), `esp32_flasher.py` (đọc trực tiếp `firmware/firmware_manifest.json` + tự kiểm tra SHA-256 `.ino`, nạp qua `arduino-cli`/`esptool`, quét & cài Driver CH340/CP2102), `lan_transport.py` (UDP `5051`, TCP `5050`, Heartbeat & Firewall), `wifi_hotspot.py`, `sound_fx.py`, `protocol_session.py`.
  - `ui/`: `main_window.py` (bố cục Đảo gương + Responsive), `theme.py` (QSS chuẩn), `optical_bench_2d.py` (Sa bàn 2D có HUD Malus, sóng phân cực & dải Sifting), `pixel_game.py` (Pixel Lab Game 3 chế độ), `chat_panel.py` & `aes_visualizer.py` (Nhắn tin + AES 3 chặng), `quantum_cards.py` (**nguồn tri thức lượng tử duy nhất**), `help_coach.py` (nút `?` & Mini-Lab 5 tab), `calibration_wizard.py` (2 tab Cảm biến & Servo/Laser), `firmware_dialog.py`, `circuit_schematics.py` (4 sơ đồ vector PyQt6 chuẩn datasheet ESP32-C3 Super Mini) & `circuit_viewer.py`, `optical_bench_3d.py`, `pixel_sprites.py`.
  - `assets/`: `hermex_model_3d.json`, `sprites/` (26 sprite Pixel Art `16×16` CC0), `sfx/` (8 WAV 8-bit).
- `firmware/`: **Nguồn duy nhất cho code ESP32-C3** (`firmware_manifest.json`, `hermex_alice_esp32c3/`, `hermex_bob_esp32c3/`, Serial `115200` baud).
- `web/`, `experiments/`, `data/`, `hardware/`, `scripts/`, `test/`: WebGL 3D, thực nghiệm TN0-TN5, bản vẽ FreeCAD/STL, và bộ test (`test_hermex_v3.py`).
- `PyQt6/`, `src/`, `QThread/`, `TCP/`, `ESP32/`: Mã nguồn đời trước giữ lại tham khảo; không sửa hoặc phát triển mới tại đây.

## 3. Quy chuẩn Style Thiết kế UI/UX (Bắt buộc tuân thủ)
1. **Vuông vức 100% (`border-radius: 0px`)**: Tuyệt đối không bo góc ở mọi khung, nút bấm, tab, thanh trượt `QSlider`, thanh tiến trình hay hộp thoại. Dùng viền sắc nét (`1.5px-2px solid #080B33`).
2. **Đảo gương 2 tông Alice <-> Bob**:
   - **Alice**: Nền chính `#B00E37` (đỏ), Sidebar nằm bên **TRÁI**, TopBar xếp từ trái sang phải.
   - **Bob**: Nền chính `#1F2FBF` (xanh dương), Sidebar đảo gương sang bên **PHẢI**, TopBar đảo đối xứng.
3. **Bảng màu chuẩn**: Navy sâu `#080B33` (TopBar/khung buồng tối `#060A28` / `#080D2E`), trắng sạch `#FFFFFF` / xanh nhạt `#EEF1FC` cho thẻ nội dung, điểm nhấn Vàng `#FFD43B`, Xanh an toàn `#00E5A8`, Cảnh báo vật cản `#FFD43B`, Báo động Eve `#FF2E55`.
4. **Tối ưu hiệu năng cho máy yếu**:
   - Tuyệt đối không dùng `QGraphicsDropShadowEffect` (gây giật khung hình); tạo độ nổi bằng viền cứng QSS (`border-bottom: 4px solid #080B33`).
   - Cache nền tĩnh/lưới vào `QPixmap` (chỉ vẽ lại trong `resizeEvent`), tính chuyển động theo `dt` thực (`time.perf_counter()`), hỗ trợ chế độ tiết kiệm 30 FPS / 60 FPS, và luôn dừng `QTimer` trong `hideEvent()`.
5. **Ngôn ngữ & Biểu tượng thân thiện học sinh**: Dùng tiếng Việt tự nhiên, ngắn gọn đúng trọng tâm chức năng; tránh chú thích thừa trong ngoặc; dùng icon Pixel Art 16×16 (`get_icon`) thay emoji hệ điều hành; và **chỉ dùng dấu gạch ngắn `-`** (tuyệt đối cấm `U+2014`, `U+2013`).
6. **Responsive đa tỷ lệ màn hình**: Mọi màn hình phải hiển thị sạch, không cắt chữ hay tràn khung từ `1024×768` (4:3), `1280×720` (HD), `1366×768` đến `1920×1080` (Full HD).

## 4. Những bất biến KHÔNG ĐƯỢC PHÁ HỎNG khi nâng cấp
1. **Bảo mật BB84**: Tuyệt đối không gửi `alice_bits`, `alice_angles` hay bit khóa bí mật qua TCP ở chế độ Mạch thật (đã xóa `TN5_AUDIT_REQ/DATA`, mỗi trạm tự xuất CSV cục bộ và ghép ngoại tuyến bằng `experiments/merge_tn5.py`); mọi gói LAN hỗ trợ xác thực PIN 6 số + `HMAC-SHA256` kèm `seq`; LAN chỉ trao đổi tên cơ sở (`+/×`), chỉ số mẫu, parity, hạt giống Toeplitz và bản mã AES-256-GCM.
2. **Đường ống hiệu chuẩn thật**: Giữ nguyên cơ chế ẩn ngưỡng cứng lúc mới mở và đo thật qua `compute_quick_calib_2d` + `compute_adaptive_thresholds` trước khi mở khóa ngưỡng số.
3. **1 nguồn sự thật**: Không copy code `.ino` vào Python (`esp32_flasher.py` luôn đọc trực tiếp `firmware/` và kiểm tra SHA-256); không nhân bản nội dung lượng tử ra ngoài `quantum_cards.py`.
4. **Giao thức Serial ESP32-C3 (Firmware v2.0 Zero-Heap) & Phụ thuộc**: Giữ nguyên lệnh v1 `<angle>\n` -> `OK:<angle>`, `L:<pwm>` / `LON` / `LOFF` -> `LASER:<pwm>` (Alice) và `<angle>,<wait_ms>\n` / `R\n` -> `LDR:<val>` (Bob); bổ sung lệnh bảo vệ/chẩn đoán v2 `VER`, `PING`, `STAT`, `STOP`, `DETACH`, `BL:0/1`, `TEST`, `WD:<sec>` (Alice) và `RS` (Bob). Chỉ dùng thư viện trong `requirements.txt` (`py -3.14`), không thêm dependency nặng như `PyQt6-WebEngine`.
5. **Trung thực khoa học**: Luôn nêu rõ HERMEX mô phỏng BB84 bằng laser cổ điển (chưa phải nguồn photon đơn lẻ).

## 5. Gợi mở phát triển thêm cho Dev & AI Agents kế nhiệm
Các hướng mở rộng an toàn có thể phát triển tiếp mà không phá vỡ lõi hiện tại:
- **Chẩn đoán căn chỉnh tia laser thực địa**: Bổ sung màn hình hướng dẫn căn chỉnh 2 vít Yaw/Pitch dựa trên đường cong `LiveLdrSparkline` khi góc sáng chưa đạt tương phản tối thiểu.
- **Nhật ký thí nghiệm lớp học (STEM Lab Report)**: Xuất báo cáo HTML/PDF nhẹ (dùng `QPainter` hoặc HTML thuần, không thêm thư viện nặng) gồm ảnh chụp đồ thị Sifting, QBER, độ sáng $L$ và kết luận cho nhóm học sinh nộp bài thực hành.
- **Mở rộng chế độ Game & Thử thách**: Thêm màn mô phỏng nhiễu ánh sáng đèn sân khấu động hoặc chế độ thi đấu LAN 2 máy (1 máy làm Alice/Bob, máy kia điều chỉnh góc Eve thời gian thực trong `Đổi vai làm Eve`).
- **Tối ưu phần cứng ESP32-C3**: Bổ sung lệnh kiểm tra phiên bản firmware (`VER\n`) nếu cập nhật đồng bộ cả `firmware/*.ino` và `firmware_manifest.json`.

## 6. Lệnh chạy nhanh & Checklist trước khi kết thúc
- **Chạy ứng dụng**: `py -3.14 Hermex_app/Hermex_app.py --role alice` và `--role bob`
- **Kiểm thử bắt buộc sau mọi thay đổi**: `py -3.14 test/test_hermex_v3.py` (phải đạt 100% OK, bao gồm test 0 dấu gạch dài, hiệu chuẩn 3 môi trường x 5 kịch bản và Responsive 4 tỷ lệ màn hình).
- **Dọn dẹp**: Xóa toàn bộ `__pycache__`, `.pyc`, file tạm trước khi commit & push.
