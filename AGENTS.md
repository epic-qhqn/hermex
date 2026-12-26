# AGENTS.md - Hướng dẫn tổng quan & Quy chuẩn phát triển HERMEX

## 1. Giới thiệu & Hiện trạng dự án (Hermex Studio v7)
**HERMEX** là hệ thống quang - điện tử để bàn (chi phí linh kiện < 1.000.000đ) mô phỏng giao thức phân phối khóa lượng tử **BB84** bằng ánh sáng phân cực thật, phục vụ giáo dục STEM và thực nghiệm bảo mật tầm gần giữa 2 máy tính qua LAN.
- **Trạm phát (Alice · Hộp DT-7009C #1 · Adapter 5V 2A)**: ESP32-C3 Super Mini điều khiển Servo `MG996R` (`GPIO 4`) xoay phim phân cực 4 góc BB84 (`+`: `0°`=0, `90°`=1; `×`: `45°`=0, `135°`=1) và đóng/cắt/PWM Laser đỏ `MXD1230` (650 nm, 5 mW, DC 3-5V, < 40 mA) qua NPN `S8050` (`E-B-C`) + trở `R1 10Ω` tại `GPIO 3` (LEDC **`500 Hz`**, 8-bit `0-255`, mặc định **`PWM = 5/255`**, luôn reset về `5` khi mở app; watchdog mặc định **`300 s`**; ánh xạ hiển thị 2D `0->0%`, `1->50%`, `5->75%`, `255->100%`; cảnh báo đỏ khi `PWM > 5`).
- **Trạm thu (Bob · Hộp DT-7009C #2 · Adapter 5V 1A + 2000µF)**: ESP32-C3 xoay Servo `MG996R` (`GPIO 4`, liền mạch `5°/20 ms` đồng bộ 50 Hz, `BL:0` mặc định) chọn cơ sở `+` (`0°`) hoặc `×` (`45°`) và đọc module `LM393` (`AO` -> `GPIO 1`, ADC 12-bit, `ADC_11db`).
- **Trạng thái ổn định hiện tại (đã vượt 38/38 bài test tích hợp trong `tests/test_hermex.py`, gồm 15 bài hồi quy `TestQaRegression` cho mục 5B)**:
  1. **Tự hiệu chuẩn môi trường thật trước khi hiển thị ngưỡng**: Mới mở app luôn ẩn ngưỡng số cứng (`15% / 78%`), bắt buộc đo `ADC_dark` + 4 cặp góc `0°/90°/45°/135°` qua cùng 1 đường ống 2D cho cả Mạch thật và Mô phỏng để suy ra `(t_q, t_l, t_block, optimal_wait_ms)` phù hợp căn phòng.
  2. **Tách bạch 3 trạng thái bằng QBER + độ sáng $L$**: **Đèn Xanh** (an toàn), **Đèn Vàng** (vật cản che tia, không báo nhầm Eve), **Đèn Đỏ** (bất thường phân cực - bắt gọn cả góc điểm mù $22,5^\circ$ khi QBER thấp nhưng $L \approx 73\% < t_l$).
  3. **Mật mã khép kín**: Sifting -> Kiểm tra mẫu -> Sửa lỗi Parity -> Băm **SHA-256** -> Mã hóa **AES-256-GCM** cho tin nhắn và tệp tin.
  4. **Trải nghiệm STEM & Tiện ích 1 chạm**: Game Pixel Art nâng cấp Phương án B (`5 Màn` + `Sinh tồn` có Timer, Hạt nhiễu Eve, `Quét Eve! [E]`, Bão ánh sáng, Top 3 kỷ lục; `Làm Eve` có Bản đồ nhiệt `0°..90°` + 3 nhiệm vụ trinh sát; `Mạch thật` H1/H2), Mini-Lab lượng tử 5 tab, Trình diễn AES-256-GCM 3 chặng (kèm thử ảnh mẫu), âm thanh 8-bit offline, phát Wi-Fi nội bộ 1 chạm (WinRT), và Nạp Firmware + Driver ESP32-C3 trực tiếp từ app.
  5. **Kết nối ESP32-C3 ổn định & Điều khiển Laser trực tiếp**: Dùng `open_serial_no_reset()` (`dtr=False, rts=False`) để không reset USB-CDC khi mở cổng; gửi `WD:0` khi bật Laser thủ công và `WD:300` khi tắt; đóng hộp thoại hoặc đóng app là tự gửi `L:0` (xem lỗi 21); thanh trượt PWM `0-255` live (`sliderReleased` gửi ngay `L:<pwm>`).
  6. **Gợi ý đổi vai không ép buộc & Nhãn vai màu trong Cài đặt**: Không tự động nhảy tab khi cắm mạch khác vai (chỉ hiện thanh gợi ý có nút `Bỏ qua`, vẫn cho chọn cổng COM còn lại để nạp bo chưa có code); cắm đồng thời 2 mạch sẽ giữ nguyên vai hiện tại. Menu `Cài đặt`, `Chế độ nâng cao`, `Chỉnh cảm biến` và `Cài mạch ESP32` luôn hiện nhãn `Đang ở trạm: ALICE` (đỏ `#B00E37`) / `BOB` (xanh `#1F2FBF`).
  7. **Tối ưu Firmware ESP32-C3 v2.1.0 Zero-Heap & Chống shock nguồn**: Cả 2 bo khởi động với `GPIO 4` LOW (servo detached, tránh ngược áp khi chỉ cắm USB), đợi `BOOT_SETTLE_MS = 250 ms` ổn định nguồn, không tự tắt Laser khi app đóng cổng COM sau `WD:0` (bỏ `HOST_LOST_MS`), không tự bật Laser sau brownout, soft-start Laser, xoay liền mạch đồng bộ khung 50 Hz (`6°/20 ms` Alice, `5°/20 ms` Bob, không nghỉ giữa chặng để giữ đà bánh răng in 3D, `BL:0` mặc định, chỉ bù nhẹ `40-140 ms` cuối lệnh cho góc `> 30°`), tự kiểm tra `TEST` chỉ phát `PWM <= 5`, và dùng `delay(1)` nhường CPU khi nhàn rỗi.
  8. **Mô phỏng 1 máy / 2 máy rõ ràng, Hướng dẫn ngữ cảnh & Cỡ chữ toàn cục**: Khối 2 tách riêng `1 máy` (tự đóng vai kia, 2 vòng kính 2D cùng xoay, chat AES 2 chiều tự phản hồi) và `2 máy` (hướng dẫn 3 bước theo vai Alice/Bob + PIN 6 số). Tích hợp `ContextCoachBar` + `SpotlightTourOverlay` tự cuộn (luôn có `Bỏ qua`), `StoryIntroDialog` có checkbox `"Không hiện lại lần sau"` (mặc định tắt) + nút **`Đặt lại hướng dẫn`**, và menu **`Cài đặt -> Cỡ chữ`** (`Nhỏ / Vừa / Lớn` qua `theme.py: fs/fpt/build_hermex_qss`) áp dụng live toàn app.
  9. **Tự hiệu chuẩn 1 chạm xử lý đủ 6 kịch bản & nâng cấp đo độ trễ mạch thật**: `start_smart_full_calibration()` tự nhận diện và chạy đúng cho: (1) 1 máy Mô phỏng, (2) 2 máy Mô phỏng, (3) 2 máy Mạch thật (nối chuỗi 2 chặng: Độ trễ -> Ánh sáng 2D), (4) 1 máy cắm cả 2 mạch ESP32 thật (`start_local_dual_real_sandbox`), (5) 1 máy 1 mạch lẻ, và (6) báo rõ khi 2 máy lệch chế độ. Cơ chế Single Master (`Alice`) qua gói `AUTO_CALIB_REQ` + cờ `_calib_pending_ack` chống bấm trùng Alice/Bob và chống spam hoàn toàn. Tách riêng `laser_on_ms` / `laser_off_ms`, ép Alice về `0°` trước khi đo `bob_servo`/`alice_servo`, lặp 2 lần lấy trung vị khử jitter Wi-Fi, lưu `timing` độc lập dù chưa có `calib_2d`, và thu gọn `CalibrationWizardDialog` xuống **2 tab** dễ dùng.

## 2. Cấu trúc thư mục chuẩn công nghiệp & Nguồn sự thật duy nhất (Single Source of Truth)
Repo áp dụng chuẩn **Python `src`-layout** kết hợp phân tách rõ Embedded / Hardware / Experiments / Web / Legacy. Khi thêm file mới, bắt buộc đặt đúng vị trí quy định:
```text
hermex/
├── main.py                              # Điểm khởi chạy gốc (`py -3.14 main.py [--role alice|bob]`)
├── pyproject.toml                       # Metadata gói Python (PEP 621, src-layout)
├── requirements.txt                     # Phụ thuộc runtime Python
├── run.bat                              # Khởi chạy nhanh trên Windows
├── README.md                            # Tài liệu song ngữ Việt - Anh mới nhất
├── AGENTS.md                            # Quy chuẩn phát triển cho Dev & AI Agents
├── src/hermex/                          # Ứng dụng desktop PyQt6 chính (Single Active Package)
│   ├── __init__.py
│   ├── __main__.py                      # Hỗ trợ `python -m hermex`
│   ├── app.py                           # Bootstrap Qt, light palette, crash guard
│   ├── core/                            # Logic thuần, BB84, hiệu chuẩn, phần cứng, LAN, flasher
│   │   ├── app_logger.py                # Hệ thống log chẩn đoán tập trung ra logs/hermex_*.txt + lọc UI
│   │   ├── calibration.py               # Hiệu chuẩn 2D thật, compute_adaptive_thresholds, servo_trim
│   │   ├── esp32_flasher.py             # Đọc firmware/firmware_manifest.json + SHA-256 + cài driver
│   │   ├── hardware.py                  # Serial ESP32-C3 thật + Sa bàn ảo Malus
│   │   ├── lan_transport.py             # UDP 5051, TCP 5050, bắt tay PIN, hàng đợi gửi, Heartbeat & Firewall
│   │   ├── latency.py                   # Tự đo độ trễ mạch thật, laser_on/off_ms, Single Master AUTO_CALIB_REQ
│   │   ├── protocol_session.py          # Phiên BB84 đầy đủ, Sifting, Parity, AES-256-GCM
│   │   ├── qkd_engine.py                # Động cơ QKD BB84, Parity, Toeplitz, SHA-256, AES-256-GCM
│   │   ├── sound_fx.py                  # Âm thanh 8-bit WAV offline
│   │   ├── threads.py                   # retire_thread(): buông QThread an toàn khi đóng app/hộp thoại
│   │   └── wifi_hotspot.py              # Phát Wi-Fi nội bộ 1 chạm (WinRT)
│   ├── ui/                              # Giao diện PyQt6 (vuông 0px, đảo gương Alice/Bob)
│   │   ├── main_window.py               # Cửa sổ chính responsive 4 tỷ lệ màn hình
│   │   ├── theme.py                     # QSS chuẩn, cỡ chữ, fit_to_screen, clear_inline_style
│   │   ├── optical_bench_2d.py          # Sa bàn 2D (HUD Malus, sóng phân cực, dải Sifting)
│   │   ├── optical_bench_3d.py          # Trình xem 3D OpenGL GPU 1-pass VBO + click picking an toàn
│   │   ├── teardown/                    # Module tháo lắp 3D độc lập (dễ thay model JSON)
│   │   │   ├── model_registry.py        # Nạp model JSON + config, tự tính bbox/camera dự phòng
│   │   │   ├── teardown_engine.py       # StagedExplodeSolver, SmoothCameraRig, AutoTourDirector, PerfTierGuard
│   │   │   ├── callout_overlay.py       # Nhãn chú thích 3D-to-2D, bước tháo lắp & gợi ý phím tắt
│   │   │   └── teardown_controls.py     # Thanh điều khiển 1 hàng gọn (<= 44px)
│   │   ├── pixel_game.py                # Pixel Lab Game 3 chế độ
│   │   ├── chat_panel.py                # Nhắn tin mã hóa AES-256-GCM
│   │   ├── aes_visualizer.py            # Trình diễn AES-256-GCM 3 chặng
│   │   ├── quantum_cards.py             # Nguồn tri thức lượng tử duy nhất
│   │   ├── help_coach.py                # Nút `?`, Story 4 chương & Mini-Lab 5 tab
│   │   ├── calibration_wizard.py        # Hiệu chuẩn 2 tab (Cảm biến & Servo/Laser)
│   │   ├── firmware_dialog.py           # Nạp Firmware & Driver ESP32-C3 trực tiếp
│   │   ├── circuit_schematics.py        # 4 sơ đồ vector PyQt6 chuẩn datasheet ESP32-C3 Super Mini
│   │   ├── circuit_viewer.py            # Trình xem sơ đồ có zoom/pan
│   │   ├── pixel_sprites.py             # Trình nạp sprite 16x16 CC0
│   │   ├── click_guard.py               # Chống bấm lặp tạo nhiều phiên
│   │   └── ux_tour.py                   # Hướng dẫn từng bước tại chỗ
│   └── assets/                          # Tài nguyên đóng gói kèm app
│       ├── hermex_model_3d.json         # Mesh 3D 32 bộ phận
│       ├── hermex_teardown_config.json  # Tầng tháo, explode_overrides (0 va chạm), tour_steps
│       ├── sprites/                     # 28 sprite Pixel Art 16x16 CC0 (gồm arrow_up/arrow_down)
│       └── sfx/                         # 8 WAV 8-bit
├── firmware/                            # Nguồn duy nhất cho ESP32-C3 (v2.1.0 Zero-Heap, 115200 baud)
│   ├── firmware_manifest.json
│   ├── hermex_alice_esp32c3/
│   └── hermex_bob_esp32c3/
├── hardware/                            # Tài liệu cơ khí & điện tử
│   ├── cad/                             # FreeCAD .FCStd + ảnh sơ đồ hàn
│   ├── stl/                             # 11 chi tiết in 3D STL
│   └── schematics/                      # Bản vẽ SVG tham khảo
├── experiments/                         # Kịch bản đo thực nghiệm TN0-TN5 & vẽ đồ thị
├── data/                                # Dữ liệu CSV/JSON thu từ phần cứng thật
├── scripts/                             # Công cụ dev (export_3d_model.py, test_board_bench.py)
├── tests/                               # Bộ kiểm thử tự động (`tests/test_hermex.py`)
├── web/                                 # Web thuyết trình & WebGL 3D (GitHub Pages)
├── logs/                                # Nhật ký runtime (.gitkeep, bỏ qua logs/*.txt)
└── legacy/                              # Mã nguồn đời trước lưu trữ tham khảo (không phát triển mới)
    ├── cli_src/                         # Bản src/ cũ
    ├── esp32/                           # Firmware đời cũ
    ├── pyqt6/                           # Bản PyQt6 đời trước
    ├── qthread/                         # Worker đời đầu
    ├── tcp/                             # Kiểm thử TCP đời đầu
    ├── tests/                           # check_step1.py, test_pipeline.py cũ
    ├── config.py
    └── config_local.example.py
```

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
4. **Giao thức Serial ESP32-C3 (Firmware v2.0 Zero-Heap) & Phụ thuộc**: Giữ nguyên lệnh v1 `<angle>\n` -> `OK:<angle>`, `L:<pwm>` / `LON` / `LOFF` -> `LASER:<pwm>` (Alice, LEDC `500 Hz`, `DEFAULT_LASER_PWM = 5`, `DEFAULT_LASER_WD_SEC = 300`) và `<angle>,<wait_ms>\n` / `R\n` -> `LDR:<val>` (Bob); bổ sung lệnh bảo vệ/chẩn đoán v2 `VER`, `PING`, `STAT`, `STOP`, `DETACH`, `BL:0/1`, `TEST`, `WD:<sec>` (Alice) và `RS` (Bob). Luôn mở cổng qua `open_serial_no_reset()` để tránh reset USB-CDC. Chỉ dùng thư viện trong `requirements.txt` (`py -3.14`), không thêm dependency nặng như `PyQt6-WebEngine`.
5. **Trung thực khoa học**: Luôn nêu rõ HERMEX mô phỏng BB84 bằng laser cổ điển (chưa phải nguồn photon đơn lẻ).

### Lưu ý khi chạy mạch thật (bổ sung)
- Mỗi cổng COM chỉ một luồng được giữ (`SyncESP32Board` tự khóa). Hộp thoại có đọc Serial phải dừng luồng trong `done()`, không chỉ `closeEvent()`.
- Không gọi `arduino-cli`, PowerShell hay Serial trực tiếp trên luồng giao diện.
- Laser bật tay phải đi qua cờ `ctrl.manual_laser_on`; mọi đường thoát (đóng hộp thoại, đóng app) gọi `ctrl.turn_off_manual_laser()`.
- Hiệu chuẩn 2 trạm đo nền tối khi Laser Alice tắt trước, rồi mới quét 4 cặp góc.
- Thông số chờ (`alice_settle_ms`, `laser_on_ms`, `laser_off_ms`, `laser_settle_ms`, `wait_ms`) lấy từ `core/latency.py`; số đã đo hoặc chỉnh tay được ưu tiên hơn gợi ý theo ánh sáng.

## 5. Quy tắc cập nhật AGENTS.md & Sổ tay phòng lỗi lặp lại (Bắt buộc cho mọi Agent)
> **Luật sống**: Mỗi khi dự án có quy tắc mới, đổi phần cứng/kiến trúc, hoặc **phát hiện và sửa một lỗi thực tế**, bắt buộc ghi thẳng vào `AGENTS.md` ngay trong cùng commit trước khi push để mọi AI agent và dev kế nhiệm đọc được và tuyệt đối không lặp lại lỗi cũ.

### 5A. Sổ tay 12 lỗi đầu tiên cần phòng tránh vĩnh viễn
1. **Serial ESP32-C3 tự reset USB-CDC & tranh chấp cổng COM**: Luôn mở cổng qua `open_serial_no_reset()` (`dtr=False, rts=False`); mỗi cổng COM chỉ 1 luồng giữ (`SyncESP32Board` tự khóa).
2. **Lỗi `QThread: Destroyed while thread '' is still running`**: Mọi dialog có luồng nền phải dừng/tách worker trong cả `done()` và `closeEvent()`, không chỉ `closeEvent()`. Với luồng quét nền dài (như `_scan_worker` / `_verify_worker` trong `firmware_dialog.py`), dùng `_detach_worker` + `_ORPHAN_WORKERS` kèm `atexit.register(_wait_orphan_workers)` để tiến trình thoát sạch `EXIT=0`.
3. **Giật/đơ giao diện do gọi I/O nặng trên UI thread**: Tuyệt đối không gọi `arduino-cli`, PowerShell hay Serial trực tiếp trên luồng giao diện.
4. **Banner `"ĐÃ MỞ KHÓA"` hiện sớm khi đang gom khóa nhiều lượt**: Trong `_on_channel_result(GREEN)`, nếu `not session_key_bits` và `self.ctrl.is_gathering_key()` (đúng cho cả máy bấm nút lẫn máy kia), chỉ hiện `"KÊNH SẠCH · GOM KHÓA"` và ẩn `btn_goto_chat`; chỉ chuyển `"AN TOÀN · ĐÃ MỞ KHÓA"` trong `_on_key_state_changed(active=True)`.
5. **Vòng kính máy kia đứng im trên Sa bàn 2D ở chế độ 1 máy**: Trong `start_solo_sandbox()`, bắt buộc nối `peer.angle_updated.connect(self._on_angle_updated)` và gọi `sp.blockSignals(True)` khi `_stop_solo_peer()`. Khi đổi `2 máy -> 1 máy` lúc đang chờ kết nối, phải dừng `_broadcaster` và `disconnect_lan()` để `lan_chip` về `"Sẵn sàng"`.
6. **Nút bấm game nuốt phím `Space` / `A` / `D` / `E`**: Mọi nút điều khiển chơi trong `PixelGameWidget` phải đặt `Qt.FocusPolicy.NoFocus`.
7. **Tràn ngang ở màn `1024x768` khi bật `Cỡ chữ: Lớn`**: Mọi nhãn câu dài trong Dock/Coach (`def_goal`, `def_report`, `ContextCoachBar`, `spy_missions_lbl`) bắt buộc bật `setWordWrap(True)`, `ContextCoachBar` dùng `setMaximumHeight(72)`, và tên mọi `QPushButton` trong `MainWindow` / `StoryIntroDialog` giữ `<= 18` ký tự.
8. **Cache onboarding trong `Hermex_settings.json` làm mất Câu chuyện dẫn đầu**: Không commit `src/hermex/Hermex_settings.json` mang cờ `_story_seen: true` của máy dev. Trong `StoryIntroDialog`, giữ checkbox `"Không hiện lại lần sau"` mặc định **tắt**, chỉ lưu `_story_seen = True` khi user tự tick; giữ nút `Cài đặt -> Đặt lại hướng dẫn`.
9. **Dấu gạch dài & linh kiện cũ**: Tuyệt đối cấm `U+2014` / `U+2013` trên toàn bộ mã nguồn hoạt động (`src/hermex/`, `firmware/`, `scripts/`, `tests/`) và `AGENTS.md`; cấm để sót tên transistor NPN đời cũ hay giá trị trở hạn dòng laser cũ (phần cứng chốt: `S8050 E-B-C`, `R1 10Ω`, `MXD1230`, PWM `500 Hz`).
10. **Đo `bob_servo` báo `"không đo được"` do góc Alice lệch**: Trước khi đo độ trễ `bob_servo` và `alice_servo` trên mạch thật, luôn ép Alice xoay về `0°` (`enqueue_alice_angle(-1, 0, ...)`, bỏ qua emit `r_idx < 0`) để biên độ tương phản sáng/tối đạt tối đa.
11. **Mất số đo độ trễ khi tắt app nếu chưa có `calib_2d`**: `_persist_timing()` phải luôn tạo khung `calib_2d` tối thiểu và lưu xuống đĩa ở chế độ Mạch thật ngay cả khi người dùng đo độ trễ trước lúc đo ánh sáng.
12. **Xung đột khi Alice và Bob bấm hiệu chuẩn cùng lúc hoặc spam nút**: Mọi lệnh tự hiệu chuẩn 2 máy phải qua cơ chế Single Master (`Alice`) với gói `AUTO_CALIB_REQ`; Alice đang bận sẽ bỏ qua êm ái, Bob đặt `_calib_pending_ack` + khóa nút bấm cho tới khi nhận `LAT_INIT` / `CALIB_INIT` / `TASK_ABORT` hoặc hết timeout `3.5s`.

### 5B. Đợt QA 11 vai người dùng ngày 2026-12-25 (lỗi 13 đến 40)
Phạm vi: chạy app thật (2 cửa sổ Alice/Bob trên Linux, 2 bo ESP32-C3 giả lập qua cổng Serial ảo). **Chưa kiểm trên Windows và trên bo thật.** Mã trong ngoặc vuông là mã lỗi trong báo cáo QA. Mỗi mục ghi: triệu chứng, nguyên nhân, cách sửa, và luật phải giữ.

#### Nhóm 1: Kết nối 2 máy (`core/lan_transport.py`, `core/protocol_session.py`, `ui/main_window.py`)
13. **Alice không hiện mã PIN nên 2 máy không ghép được [B1]**
    - Triệu chứng: bấm `Chờ máy Bob`, chip báo đang chờ nhưng ô PIN trống, Bob không biết nhập gì.
    - Nguyên nhân: `_toggle_lan_connection` hiện PIN rồi mới gọi `connect_lan()`; hàm này gọi `disconnect_lan()` trước, phát trạng thái `offline`, và nhánh `offline` ẩn PIN đi.
    - Cách sửa: gọi `connect_lan()` xong mới hiện `pin_show` và mới bật `LanDiscoveryBroadcaster`.
    - Luật: `connect_lan()` luôn phát `offline` một nhịp; mọi thứ chỉ có nghĩa khi đang chờ phải bật **sau** lời gọi này. Test: `test_24`.
14. **Báo "Đã nối" trước khi kiểm PIN, sai PIN là mất trạm [M1]**
    - Triệu chứng: sai PIN vẫn thấy "Đã nối" khoảng 3 giây; máy lạ mở TCP rồi im lặng thì chiếm luôn chỗ của Bob; sau lỗi phải bấm nút nối 2 lần.
    - Nguyên nhân: `connected` phát ngay khi TCP thông; Alice đóng cổng khi có gói sai; `ctrl.net` không về `None` sau lỗi nên nút hiểu là đang nối.
    - Cách sửa: thêm bắt tay `__AUTH__` có HMAC trong `_handshake()`, đúng PIN mới phát `connected`. Alice mời máy sai ra (chờ tối đa 4 giây) và **giữ nguyên PIN, tiếp tục chờ**; sai 8 lần thì đóng trạm. `_release_net()` trả `net = None` ở mọi đường lỗi.
    - Luật: không phát `connected` khi chưa xác thực; không để `ctrl.net` trỏ tới worker đã chết. Test: `test_24`.
15. **Một gói UDP lạ làm app Bob thoát đột ngột [H3]**
    - Triệu chứng: gói `[]`, `5` hoặc `port: null` tới cổng 5051 làm app hiện hộp lỗi rồi segfault hoặc treo.
    - Nguyên nhân: listener gọi `.get()` trên dữ liệu không phải dict; crash guard trong `app.py` mở `QMessageBox` ngay trên luồng nền.
    - Cách sửa: gom việc đọc gói vào `parse_discovery_packet()`, gói sai trả về `None`. Crash guard luôn ghi `data/crash.log`, nhưng chỉ hiện hộp thoại khi lỗi ở luồng giao diện và tối đa 1 hộp cùng lúc.
    - Luật: dữ liệu từ mạng luôn kiểm kiểu trước khi dùng; **không tạo widget nào ngoài luồng giao diện**. Test: `test_26`.
16. **Máy kia im lặng hoặc rút cáp thì chờ vô hạn [H2]**
    - Triệu chứng: Bob ngủ máy, rớt Wi-Fi hay rút cáp ESP32 thì Alice đứng ở "Đang đo..." mãi; Bob xin tạo khóa lúc Alice bận thì không có phản hồi.
    - Nguyên nhân: hết lượt thử lại chỉ xóa bộ đếm; heartbeat không xét thời hạn; lỗi phần cứng không báo cho máy kia; `ROUND_READY` không có thử lại.
    - Cách sửa: (a) `_stall_timer` canh mọi phiên `calib`/`bb84` 2 máy, mỗi gói giao thức nhận được sẽ đặt lại giờ, quá hạn thì `_on_task_stalled()` dừng và báo; (b) không nhận gì trong `PEER_SILENT_S = 12` giây thì coi là mất kết nối; (c) `TASK_ABORT` kèm `reason` (`hw`, `timeout`, `mode`, `few_bits`, `user`) để máy kia nói đúng lý do; (d) `_bb84_req_timer` 6 giây cho yêu cầu của Bob.
    - Luật: thêm bước chờ máy kia thì phải đi qua `_begin_net_task()`; mọi đường dừng phiên phải gọi `_abort_peer(reason)`. Test: `test_27`, `test_28`.
17. **Gửi tệp làm đứng giao diện và báo "Đã gửi" dù hỏng [H7]**
    - Triệu chứng: máy kia không đọc thì cửa sổ đứng 9 giây, sau đó vẫn ghi "Đã gửi".
    - Nguyên nhân: `sendall()` chạy trên luồng giao diện; không xem kết quả gửi; `FILE_ACK` chỉ ghi nhật ký.
    - Cách sửa: `_send_raw()` chỉ xếp gói vào `_tx_queue`, luồng `_sender_loop` mới gửi. Tệp có `xfer_id`, thẻ chat ghi "Đang gửi", nhận `FILE_ACK` mới đổi thành "Đã gửi xong" hoặc "Gửi không thành công".
    - Luật: không gọi socket chặn trên luồng giao diện; chỉ báo thành công khi máy kia xác nhận. Test: `test_28`, `test_29`.
18. **Đang chờ Bob mà bấm Tạo khóa thì âm thầm chạy máy ảo [H9]**
    - Nguyên nhân: `_start_bb84_clicked`, game và chat gọi `start_solo_sandbox()` mà không xét `_link_mode`; broadcaster không dừng nên Bob vẫn thấy Alice.
    - Cách sửa: ở chế độ `2 máy` chưa nối thì gọi `_warn_need_peer()` (có nút `Dùng 1 máy`), giữ nguyên trạm đang chờ và giữ chữ trong ô chat. Thanh gợi ý cũng chỉ người dùng đi nối máy. Broadcaster dừng ở mọi trạng thái khác "đang chờ".
    - Luật: chỉ tự chạy 1 máy khi người dùng đang chọn `1 máy`. Test: `test_32`.
19. **Ô PIN, IP, cổng nhận sai mà không báo [M5]**: `setMaxLength(6)` cắt PIN dán kiểu `585 903`; cổng sai âm thầm thành 5050; IP sai chờ 25 giây. Sửa: `_clean_pin_input()` lọc còn 6 chữ số, `_read_address()` tự bỏ `http://`, tách `ip:cổng`, sai thì báo ngay. Lời báo phải dùng đúng tên nút đang có (`Chờ máy Bob`). Test: `test_24`.
20. **Lệch chế độ chỉ chặn ở Đo ánh sáng [M6]**: `Tạo khóa` vẫn chạy rồi báo lỗi Serial không dấu. Sửa: mọi nút chạy phiên (cả 2 vai) gọi chung `mode_mismatch()`; lỗi phần cứng đi qua `friendly_hw_error()` thành câu tiếng Việt có dấu, không lộ mã lỗi hệ thống. Luật: không `emit(str(e))` thẳng ra giao diện.

#### Nhóm 2: An toàn laser, khóa và luồng nền
21. **Laser sáng mãi sau khi đóng app [H8, an toàn mắt]**
    - Triệu chứng: bấm `Bật thử Laser` rồi đóng hộp thoại, đóng app; lệnh cuối bo nhận được là `WD:0` và `L:5` nên laser sáng tới khi rút điện.
    - Cách sửa: mỗi lần bật tay đặt `ctrl.manual_laser_on = True`; `CalibrationWizardDialog.done()`, `_open_calibration_wizard()` và `MainWindow.closeEvent()` gọi `turn_off_manual_laser()` để gửi `L:0` + `WD:300`. Không tắt được thì báo rút nguồn hộp Alice. Dò cổng với firmware v1 cũng gửi `L:0` ngay sau khi thử `L:255`.
    - Luật: có `WD:0` thì phải có đường chắc chắn dẫn tới `L:0`. Test: `test_33`.
22. **Khóa sống lâu hơn kết nối [H1]**
    - Triệu chứng: ngắt kết nối, đổi vai hay ghép máy khác mà vẫn báo an toàn; tin mật gửi đi máy kia không mở được nhưng máy gửi không biết.
    - Cách sửa: `_drop_key(reason)` chạy khi mất mạng, ngắt kết nối, đổi vai, đổi chế độ; giao diện về `_reset_result_view()`. Máy nhận không mở được tin thì trả `CHAT_NACK`, máy gửi hiện lời nhắc và hủy khóa lệch.
    - Luật: khóa thuộc về đúng 1 kết nối. Thêm đường ngắt mới thì phải đi qua `_after_link_lost()` và `_drop_key()`. Test: `test_25`.
23. **Tạo khóa lần 2 báo "ĐÃ MỞ KHÓA" khi mới gom một phần; Bob báo khác Alice [H6, U6]**: khóa cũ còn đó nên banner tưởng đã xong; chỉ máy bấm nút biết là đang gom. Sửa: cờ `new_key` và `fill` trong `BB84_REQUEST` và `SESSION_INIT` để **cả 2 máy** cùng bỏ khóa cũ và cùng biết `is_gathering_key()`. Số bit đang gom dở được giữ lại (`keep_pool=True`) để bấm lần nữa là gom tiếp. Test: `test_25`.
24. **Khe nghỉ giữa 2 lượt gom khóa bị coi là rảnh**: nút `Dừng` tắt, nút chạy bật lại trong 260-600 ms. Sửa: `_refill_pending` tính vào `is_busy()`. Luật: hỏi "đang bận" thì dùng `is_busy()`, không so `_active_task` trực tiếp.
25. **Mạch thật dừng gom khóa trước khi đủ 128 bit**: mỗi lượt 80 tia chỉ còn khoảng 8-15 bit sau Parity và biên an toàn, mà trần cũ là 8 lượt. Sửa: `MAX_FILL_REAL = 16`, `MAX_FILL_VIRTUAL = 8`; chạm trần thì báo đã gom bao nhiêu và mời bấm tiếp. Trên bo giả lập mỗi lượt mất hơn 2 phút, nên khi trình diễn hãy hạ `Khóa` trong Chế độ nâng cao hoặc tạo khóa sẵn từ trước.
26. **Luồng nền tích lũy và lỗi `QThread: Destroyed` khi đóng app [M15]**: 60 phiên để lại 216 QThread; worker dò cổng COM bị hủy lúc còn chạy. Sửa: `core/threads.py: retire_thread()` (xong thì hủy, còn chạy thì tách ra và chờ trong `atexit`); `_unhook()` ngắt từng tín hiệu trước khi `stop()`. Luật: không `deleteLater()` một QThread đang chạy, không nối tín hiệu worker vào lambda giữ chính worker đó.

#### Nhóm 3: Nhắn tin (`ui/chat_panel.py`)
27. **Tin nhắn chèn được HTML [M3]**: `QLabel` tự đoán RichText nên tin của máy kia tạo được chữ to, bong bóng trống, nạp ảnh trên máy nhận. Sửa và luật: mọi nhãn hiện dữ liệu từ máy kia (tin, tên người gửi, tên tệp) phải `setTextFormat(PlainText)`. Test: `test_34`.
28. **Tin mới nhất bị che [M4]**: cuộn trước khi khung tính lại chiều cao. Sửa: cuộn theo `rangeChanged`, và không giật xuống khi người dùng đang đọc tin cũ. Khung giữ tối đa 200 dòng. Test: `test_34`.
29. **Tệp nhận ghi đè nhau, tệp `.exe` mở ngay [M12]**: thêm `safe_received_name()`, `unique_path()` (thêm ` (2)`), `is_risky_file()` hỏi lại trước khi mở. Tên gốc vẫn phải dùng làm dữ liệu xác thực AES-GCM, chỉ đổi tên lúc lưu. Test: `test_29`.
30. **Lỗi chỉ hiện ở tab Tạo khóa [M2]**: `_on_ctrl_error` nay gọi thêm `show_note()` của tab đang mở (Nhắn tin hoặc Chơi game). Test: `test_32`.
31. **Các lỗi nhỏ của chat**: tin chỉ có ký tự ẩn bị chặn bằng `strip_invisible()` [U14]; chuỗi dài không dấu cách được chèn điểm ngắt `_soft_wrap()` [U15]; máy ảo trả lời sau 1,7 giây để kịp xem 3 bước AES [U16]; nút gửi nhanh dùng nhãn ngắn, câu đầy đủ nằm trong tooltip [U19].
32. **Nút `Gửi thường` và `Gửi mã hóa` cùng sáng**: `setStyleSheet("")` không làm Qt vẽ lại màu cũ. Luật: xóa style riêng của nút bằng `theme.clear_inline_style()`. Test: `test_34`.

#### Nhóm 4: Game, Mini-Lab và mô hình 3D
33. **Phím mũi tên và Space bị nút khác cướp [H4, M10]**
    - Triệu chứng: nhấn mũi tên phải lúc chơi thì Alice đổi thành Bob hoặc nhảy tab; Space làm ván chơi về đầu; Space trong 3D mở danh sách góc nhìn.
    - Cách sửa: `MainWindow.eventFilter` (chỉ gắn khi mở tab Chơi game) đưa phím cho `handle_key()` trước mọi nút, trừ ô nhập liệu và khi đang có hướng dẫn. Nút trong game và 3D đặt `NoFocus`.
    - Luật: nút mới trong tab game hoặc hộp 3D phải `NoFocus`. Test: `test_30`.
34. **Rời tab game rồi quay lại thì đứng hình [H5]**: `set_tab_active(True)` không chạy lại đồng hồ. Sửa: nhớ `_tab_paused`, quay lại đếm ngược 3-2-1 rồi chơi tiếp đúng chỗ. Test: `test_30`.
35. **Mất kỷ lục khi bấm Chơi lại [M8]**: gọi `save_running_score()` trước mọi đường bỏ ván (Chơi lại, đổi chế độ, đóng app). Test: `test_30`.
36. **Dạy sai tỉ lệ lỗi của Eve [H11]**
    - Triệu chứng: game và Mini-Lab ghi 0° và 90° có 0% lỗi, 22,5° có 13% lỗi, ngược với chính sa bàn mô phỏng.
    - Nguyên nhân: công thức `50 sin²(2θ) x 0,52` là số ước chừng, chép ở 2 nơi.
    - Cách sửa: 1 hàm duy nhất `qkd_engine.eve_expected(góc)` trả về (QBER, L), dùng Malus 2 lần lọc + hao hụt kính + ngưỡng nhận bit. Kết quả lý thuyết: 0° và 45° khoảng 25% lỗi, 22,5° khoảng 0% lỗi và sáng 67%, 90° khoảng 50% lỗi và sáng 12% (Đèn Vàng). Phiên thật chỉ lấy ít bit mẫu nên QBER dao động quanh các số này.
    - Luật: không chép công thức vật lý ra chỗ khác; đổi `VirtualBenchConfig` thì phải chạy `test_31` để so lại.
37. **Kính 45° bị gọi là "góc khéo 22,5°" [M11]**: tiêu đề chọn theo ngưỡng, không xét góc đã ước lượng. Sửa: `refine_eve_case()` chỉ giữ tên "22,5°" khi góc đo nằm trong 15°-30°. Test: `test_31`.
38. **Nhãn laser trong mô hình 3D sai [M9]**: ghi `SYD1230 (Class 2)`, `< 1 mW` trong khi phần cứng chốt `MXD1230`, 5 mW. Đã sửa ở `hermex_model_3d.json`, `web/js/mo-hinh-data.js`, `scripts/export_3d_model.py` và `web/index.html`, đồng thời bỏ dấu `U+2013`. Luật: sửa nhãn mô hình phải sửa cả 3 file mô hình và `web/index.html`; khóa `ref_laser_syd1230` chỉ là mã nội bộ, giữ nguyên. Hồ sơ KHKT ngoài repo cần nhóm đồng bộ cùng một số.
39. **Các lỗi nhỏ của game**: nút `22,5°` không còn bị cắt [U8]; kiểu chơi đang chọn có nền vàng [U9]; `Giữ tia sáng` chỉ tính giờ sau khi kính được xoay, và ghi "Độ sáng thử" khi không đọc cảm biến [U10]; bỏ số phần trăm vượt 100 ở "ít lộ nhất" [U11]; ngưỡng trong game lấy theo phòng đã đo [U12]; chữ "THỜI GIAN CHẬM LẠI" dời lên trên [U17].

#### Nhóm 5: Bố cục, hướng dẫn và ghi nhớ
40. **Cửa sổ lớn hơn màn hình laptop, cột bên tràn, hướng dẫn kẹt, app quên lựa chọn**
    - [H10] App mở 1320x800 trên màn 1366x768 nên mất nút ở đáy; hộp Chỉnh cảm biến cao tối thiểu 744 px. Sửa: `fit_to_screen()` cho cửa sổ chính và mọi hộp thoại, tab của wizard nằm trong `QScrollArea`. Luật: hộp thoại mới mở qua `_exec_dialog()`.
    - [M7] Chế độ nâng cao làm tràn cột bên. Sửa: ô số xếp 1 cột, cột bên hẹp là 278 px, tên tab viết `&&` để hiện dấu `&`.
    - [M13] Cỡ chữ chỉ đổi QSS chung. Sửa: `fs()` ghi kèm cỡ gốc `/*b..*/`, `rescale_inline_fonts()` đổi cả nhãn có `font-size` viết cứng.
    - [H12, U7] Thanh hướng dẫn kẹt ở "ĐANG CHẠY" hoặc sai chế độ. Sửa: gọi lại `_update_next_step_guidance()` khi hết bận, đổi chế độ, đổi kết nối; dùng `keep_title=True` để không xóa dòng báo lỗi.
    - [M14] Đọc nhầm khóa `_last_role` (file ghi `last_role`) và không lưu thử thách. Sửa: đọc đúng `last_role`, thêm `_challenges_done`.
    - [U1, U2, U3, U4, U5] Thẻ kết quả: không báo "Đã khóa" khi chưa từng có khóa; đèn Vàng thì dừng chữ "Đang gom"; số ADC/SD chuyển vào tooltip; Mô phỏng ghi "Máy tự đo khi tạo khóa"; độ sáng tối đa 100%.
    - [U13] Lớp hướng dẫn giữ phím Tab, bước 1 chỉ vào cả cặp nút `1 máy | 2 máy`.
    - [U18] Kéo thanh PWM gửi 52 gói. Sửa: `_vsync_timer` gom lại còn 1 gói mỗi 120 ms, và luôn gửi trước gói giao thức kế tiếp.
    - Test: `test_32`, `test_34`.
41. **Không phát hiện máy kia mất kết nối trên Windows khi đang gửi tệp lớn**:
    - Triệu chứng: `test_28` thất bại trên Windows (`disconnected` không phát trong 8 giây) khi máy kia ngừng đọc trong lúc gửi gói 6 MB.
    - Nguyên nhân: trên Winsock2, chỉ gọi `shutdown(SHUT_RDWR)` không đánh thức luồng `recv()` khi máy kia im lặng và bộ đệm gửi đã đầy.
    - Cách sửa: `_heartbeat_loop` và `_sender_loop` trong `lan_transport.py` đổi sang gọi `_close_quietly()` (gồm cả `close()`).
    - Luật: luôn dùng `_close_quietly()` khi cưỡng bức ngắt socket đang chờ `recv`/`sendall` trên Windows. Test: `test_28`.
42. **Dò cổng COM (nhánh dự phòng v1) nháy Laser 100% (`L:255`)**:
    - Triệu chứng: khi không có phản hồi `VER`, `probe_esp32_port()` và `SyncESP32Board._probe_laser_pwm()` gửi `L:255\n`, nếu quá hạn thì không kịp gửi `L:0\n`, có nguy cơ giữ tia sáng tối đa.
    - Cách sửa: đổi cả hai sang gửi `L:0\n` (firmware vẫn trả `LASER:0` để xác nhận hỗ trợ PWM mà không tự bật tia).
    - Luật: không bao giờ gửi `L:255` khi dò/nhận diện cổng COM. Test: `test_33`.
43. **Tự chuyển tab Alice/Bob khi cắm 1 mạch làm không nạp được mạch còn lại**:
    - Triệu chứng: Alice đã nạp firmware, Bob chưa nạp; mở app Bob trên cùng máy bị tự nhảy sang Alice nên không nạp code cho Bob được.
    - Cách sửa: bỏ tự động gọi `_switch_role()` trong `_on_ports_detected()`, thay bằng thanh gợi ý `role_suggest_bar` (có `Bỏ qua`) và ưu tiên chọn cổng COM chưa định danh để nạp mạch mới; thêm nhãn màu đỏ/xanh `Đang ở trạm: ALICE / BOB` ở menu Cài đặt và các hộp thoại. Test: `test_18`.
44. **Laser PWM mặc định quá sáng & giữ mức cũ qua lần mở sau**:
    - Cách sửa: chốt `DEFAULT_LASER_PWM = 5` ở cả app và firmware v2.1.0, luôn reset về `5` mỗi lần mở app (không nạp lại `laser_pwm` cũ từ settings/calib), ánh xạ 2D/3D `1 -> 50%`, `5 -> 75%`, `255 -> 100%`, và hiện cảnh báo đỏ khi `PWM > 5` (tự test `TEST` trên Alice cũng giới hạn `PWM <= 5`). Test: `test_18`, `test_15`.
45. **Servo kẹt nhẹ khi quay góc lớn (> 30°) & rủi ro cắm thiếu nguồn 5V / rút USB**:
    - Cách sửa: Firmware v2.1.0 khởi động servo detached với `GPIO 4 = LOW` (tránh cấp áp ngược khi chỉ cắm USB), xoay liền mạch đồng bộ 50 Hz (`6°/20 ms` Alice, `5°/20 ms` Bob) **bỏ nghỉ giữa chặng** để không rơi về ma sát tĩnh trên bánh răng in 3D khô dầu, tắt `F_BACKLASH` mặc định (`BL:0`); Alice settle 1 lần ở cuối `moveServoSmooth()` (`40-140 ms` cho góc `> 30°`); Bob chỉ đặt sàn tối thiểu `40-140 ms` (`0 ms` cộng thêm khi `waitMs >= 140`); Python `servo_move_extra_ms()` trả `0 ms` tới `90°` trên v2 (`<= 20 ms` ở `135°`). Gợi ý đổi vai hiển thị nổi bật ở cả `RoleSuggestBar` (Bước 1) và `bench_coach` (trên sa bàn 2D). Test: `test_15`, `test_18`, `test_19`.
46. **Bật thử Laser trên mạch thật rồi `1-2 s` sau tự tắt liền**:
    - Nguyên nhân: `HOST_LOST_MS = 1500` dựa vào `!(bool)Serial` trên ESP32-C3; khi `QuickHwTestWorker` gửi `WD:0` + `L:<pwm>` rồi đóng cổng COM để nhả khóa, firmware tưởng mất cáp USB và tự tắt Laser sau `1,5 s`.
    - Cách sửa: gỡ `HOST_LOST_MS` trên cả Alice và Bob (`AUTO_DETACH_MS` và `WD:300` vẫn bảo vệ đầy đủ; khi đóng app/hộp thoại app chủ động gửi `L:0` + `WD:300`). Test: `test_15`, `test_18`.
47. **Nút đo cảm biến LDR (`Xem trực tiếp` / `Đọc cảm biến`) chạy liên tục không dừng được**:
    - Nguyên nhân: `CalibrationWizardDialog._start_live()` gọi `_stop_live()` (đặt `live_btn.setChecked(False)`) rồi quên đặt lại `setChecked(True)`, khiến lần bấm kế tiếp luôn truyền `checked=True` và khởi động lại worker vô hạn.
    - Cách sửa: `_toggle_live_meter` và `_toggle_h2_live` kiểm tra trực tiếp `_live_worker is not None` / `_hw_live is not None`, ngắt tín hiệu + `retire_thread()` khi dừng, và `LiveLdrMonitorWorker` ngủ từng lát `20 ms` để dừng tức thì. Test: `test_18`.
48. **Tự hiệu chuẩn nhanh qua loa và thiếu nhiễu nền thật (`dark_sd = 0.0`)**:
    - Cách sửa: đo `15` mẫu nền tối kèm `last_dark_sd` thật trên `HardwareSessionWorker`, truyền `dark_sd` qua `CALIB_DARK_ACK`, quét mạch thật `3` vòng (`12` bước, `>= 7` mẫu/bước, `wait >= 320 ms`), mô phỏng `1` máy `2` vòng (`9` bước), thêm nhãn rõ ràng cho cả Chặng 1/2 (đo độ trễ) và Chặng 2/2 (đo ánh sáng 2D), giữ kết quả chốt `2,8-3,0 s`. Test: `test_04`, `test_23`.
49. **Servo Alice và Bob đặt đối mặt nhau gây đảo cực cơ sở `×` (`col_span_net < 0`)**:
    - Triệu chứng: hiệu chuẩn mạch thật ở cơ sở `+ (0°)` tương phản lớn (`+2262 ADC`), nhưng cơ sở `× (45°)` lại âm (`-269 ADC`) và báo `"Phòng tối / Ánh sáng chuẩn"` nhầm do nhánh `span_min <= 0` rơi về nhánh chưa quét 2D.
    - Cách sửa: thêm `get_bob_mirror()` (mặc định `True`) và `bob_physical_angle()` (đã nâng cấp sang hành trình ngắn `0->180`, `45->135`, `90->90`, `135->45` ở mục #56) trong `calibration.py`, áp dụng trong `SyncESP32Board.measure_bob_median()` và `_servo_extra_ms()`; thêm ô tick `"Đảo chiều Servo Bob (khi đặt đối mặt với Alice)"` trong Cài đặt; sửa `compute_adaptive_thresholds()` và `analyze_environment()` bắt rõ `col_span_net <= 0` để cảnh báo đúng cơ sở bị đảo/mất tương phản. Test: `test_35`.
50. **Đo độ trễ `laser_off`/`laser_on` lần lặp #2 trả về `null`**:
    - Nguyên nhân: `latency.py` gọi `enqueue_alice_laser(-1, ..., settle_s=0.35)` (bất đồng bộ) rồi gọi ngay `_lat_next_probe()`, khiến `LAT_PROBE` tới Bob trước khi Alice kịp bật/tắt lại Laser.
    - Cách sửa: thêm callback `_lat_laser_cb` trong `LatencyFlowMixin`, xếp hàng `enqueue_alice_laser(0, ..., settle_s=0.70)` và chỉ gửi `LAT_PROBE` lặp #2 trong `protocol_session.py:_on_alice_laser_done()`. Test: `test_35`.
51. **Nút đo sáng trong Cài đặt (`CalibrationWizardDialog`) gửi lệnh `R\n` sang cổng COM của Alice & nút `Mặc định` đặt lại `PWM = 255`**:
    - Cách sửa: thêm `_resolve_bob_port()` (dùng `ctrl.com_port` trên Bob, hoặc `_detected_bob_port` khi cắm 2 bo cùng máy trên Alice; nếu không có bo Bob thì báo `"Cần bo Bob"`, tuyệt đối không mở COM Alice); ẩn 3 nút preset ảo trong chế độ Mạch thật; nối `calib_step_detail` và `error_emitted` vào `auto_all_status` (ngắt kết nối sạch trong `done()`); sửa `_reset_defaults()` đưa `pwm_slider` về `DEFAULT_LASER_PWM` (`5`) và `chk_bob_mirror` về `True`. Test: `test_35`.
52. **Mất mũi tên `▲`/`▼` trên ô số `QSpinBox` & khó phân biệt đang ở chế độ `1 máy` hay `2 máy`**:
    - Cách sửa: tạo 2 ảnh pixel sắc nét `arrow_up.png`/`arrow_down.png` trong `src/hermex/assets/sprites/` và gán vào `QSpinBox::up-arrow`, `QSpinBox::down-arrow`, `QComboBox::down-arrow` trong `theme.py` (giữ vuông `0px`); thêm nút chọn `#SegModeBtn` nổi bật màu vàng `#FFD43B`, badge `mode_chip` trên TopBar (`1 MÁY · TỰ THỬ` / `1 MÁY · 2 MẠCH` / `2 MÁY · LAN` / `2 CỬA SỔ · 1 MÁY`), `link_mode_badge` ngay dưới Bước 2, và bật `1 máy` khi phát hiện đủ 2 mạch thật cắm chung 1 máy. Test: `test_35`.
53. **Vòng lặp gom khóa vô hạn `0 bit/lượt` khi `n_rounds = 32` trên mạch thật & chờ thừa khi cùng góc servo**:
    - Triệu chứng: hiệu chuẩn và BB84 mạch thật chạy sạch (`col_span_net = +2429 / +2951 ADC`, `QBER = 0%`, `L = 88-95%`), nhưng do `n_rounds = 32` chỉ còn `8-14` bit sau sàng lọc mà `secure_key_length()` trừ Parity + `t` + `PA_MARGIN_BITS` = `12-21` bit nên mỗi lượt đều ra `0` bit an toàn và `_finish_batch()` cứ lặp lại tới `MAX_FILL_REAL = 16` lần.
    - Cách sửa: thêm cầu chì chống lặp `_last_batch_added` / `_zero_gain_streak` trong `protocol_session.py` (dừng ngay nếu `n_rounds < 64` ra `0` bit, hoặc sau 2 lượt `0` bit liên tiếp); hiển thị rõ `0/<target> bit` trên UI; khi chuyển sang Mạch thật tự nâng `nbits_spin < 64` lên `128` và mặc định `keybits_spin = 24` (hoàn tác `240`/`128` khi về Mô phỏng), đồng thời tự nâng `rounds < 64` khi `fill=True`; rút ngắn chờ khi góc Alice/Bob không đổi (`0.02s` Alice, `off_ms + 120` Bob khi `dark_first`) và dùng `min(3, n_samples)` cho mẫu tối từng lượt BB84. Test: `test_36`.
54. **Tạo khóa mạch thật quá lâu (~9 phút cho 32 bit), trôi nền tối ở chế độ `dark_first` và thiếu nút `Tiếp tục` khi báo `RED`/`YELLOW`**:
    - Cách sửa: đặt mặc định Mạch thật `per_round_dark_diff = False`, thêm ô tick `Trừ nền mỗi lượt (chậm)` trong Tab `Tia & Lỗi` nếu phòng nhấp nháy đèn; thêm nút `Tiếp tục` (`btn_resume_bb84`) khi gặp Đèn Đỏ (Eve) hoặc Đèn Vàng (vật cản), dùng `_resume_pool` để luôn hủy khóa hoạt động và bỏ lô lỗi nhưng vẫn giữ được các bit sạch từ các lô XANH trước đó để gom nốt. Test: `test_36`.
55. **Tia Laser không bật khi chạy BB84 với `per_round_dark_diff = False` (`mean_l = 0.0`, `blocked_ratio = 1.0`)**:
    - Nguyên nhân: phiên hiệu chuẩn trước đó ngắt kết nối và gửi `STOP\n` tắt Laser; sang phiên BB84 mới khi `per_round_dark_diff = False`, `_begin_alice_bb84() -> _send_init()` quên gọi `enqueue_alice_laser(-1, self.laser_pwm)` trước lượt 0 nên Laser tắt suốt cả phiên.
    - Cách sửa: gọi `self.hw.enqueue_alice_laser(-1, self.laser_pwm, settle_s=0.20)` ngay trong `_send_init()` khi `not use_diff` (trước khi gửi `SESSION_INIT`); hạ mặc định Mạch thật xuống `64 tia / 16 bit` (hoàn tác `240/128` khi về Mô phỏng); dọn gọn sidebar (form 2 cột trong `lab_params_box`, gộp header `NÂNG CAO` với badge vai, ẩn `fact_card` ở chế độ `lab` hoặc `real-lan`, ẩn `lan_guide_lbl` sau khi đã nối). Test: `test_36`.
56. **Bob kẹt ~45° trước đích `0°` sau nhiều lần quét `135°`, mặc định 30 FPS hơi giật & bố cục/tên nút còn rối**:
    - Triệu chứng: sau 320 lượt quét `0° <-> 135°` mạch thật, cơ sở `× (135°)` vẫn đạt `+3018 ADC` (`1,5%` rò rỉ), nhưng cơ sở `+ (0°)` bị dừng thiếu ~45° (`col_span_net = -177 ADC`) làm `QBER = 50%` dù `mean_l = 96,3%`.
    - Cách sửa: (a) đổi `bob_physical_angle()` khi `mirror=True` sang hành trình ngắn `180° <-> 135°` (`0->180`, `45->135`, `90->90`, `135->45`, chỉ quay `45°` thay vì `135°`, không cần nạp lại firmware) kèm `has_bad_calib_contrast()` cảnh báo trước khi chạy BB84 mạch thật; (b) đổi mặc định toàn app sang `60 FPS` (`16 ms`) ở `optical_bench_2d.py`, `pixel_game.py`, `aes_visualizer.py`, `help_coach.py` (`_StoryStageWifi` dùng `dt` thực) và `optical_bench_3d.py`, thêm tùy chọn lưu bền `Tiết kiệm pin (30 FPS)` (`_low_power_fps`); (c) gọn giao diện: ghép cặp `mode_chip` + `lan_chip` vào `status_box`, neo `sensor_quick_card` vào Bước 3 (`ĐO SÁNG & CHẠY`), thu `solo_info_box` thành 1 hàng ngang, bỏ nút `Chơi game` trùng ở `res_strip`, chia menu `Cài đặt` thành 3 nhóm rõ ràng, rút gọn tên nút (`Âm`, `Quét`, `Thử ngay`, `Chờ Bob`, `Tìm Alice`, `Ngắt nối`, `Nhập IP ▾`, `Đo sáng`). Test: `test_32`, `test_35`, `test_36`.
57. **Che tay ngắn/ngắt quãng bị báo nhầm Eve, còn nút thừa theo vai Alice/Bob, chưa khóa đủ nút khi bận, Game khó nhìn & Chat thiếu `Khóa tức thì`**:
    - Cách sửa: (a) thêm `analyze_obstacle_bursts()` trong `qkd_engine.py` (tích hợp trong `classify_channel()`, `identify_channel_case()` và `protocol_session.py`): nhận diện cụm tối sâu liên tiếp (`>= 3` lượt có ít nhất 1 lượt lệch cơ sở tối sâu `<= t_deep`, hoặc `>= 5` lượt tối) trong khi các mẫu ngoài đoạn che vẫn sạch (`QBER <= t_q`, `L >= t_l - 0.04`) và không bị thiên lệch 1 cơ sở phân cực, từ đó báo đúng **Đèn Vàng** (vật cản ngắt quãng) mà không báo nhầm Eve; (b) ẩn điều khiển không dùng theo vai (Bob ẩn PWM/trừ nền/`laser_card`/chỉ hiện góc `0°/45°`; Alice mạch thật chưa cắm bo Bob ẩn đồng hồ LDR và nút đọc cảm biến) và khóa toàn bộ nút/menu khi `busy_changed(True)` (riêng `btn_stop` vẫn bấm được); (c) nâng cấp `pixel_game.py`: click chuột / phím `W` đổi kính, click trực tiếp bắt Eve, đếm ngược `380 ms`, huy hiệu `+`/`×` lớn trên photon, khung `KHỚP ✓`/`ĐỔI KÍNH!` quanh kính Bob, 2 thanh đo trực quan `_VerdictGaugeStrip`, và 2 đồng hồ sống QBER + `L` khi `Làm Eve`; (d) nâng cấp `chat_panel.py` + `aes_visualizer.py` + `protocol_session.py`: thêm chế độ **`Khóa tức thì`** (`key_target_override` tự hoàn tác sau phiên, dải tiến trình & hoạt ảnh tạo khóa ngay trên sân khấu, chặn gửi & giữ nguyên tin khi gặp Eve/vật cản), bóng chat click phát lại hoạt ảnh kèm dải xem dữ liệu trên Wi-Fi, và chọn nhanh kênh ảo ngay trong tab Nhắn tin. Test: `test_37`.
58. **Hệ thống log chẩn đoán tập trung `HermexLogger` & sửa race `Khóa tức thì` khi gom nhiều lượt**:
    - Cách sửa: thêm `src/hermex/core/app_logger.py` (tự tạo `logs/hermex_<role>_*.txt` UTF-8 có header + xoay vòng 20 file + `flush()` ngay mỗi dòng + mirror `hermex_latest.txt`); gắn log ở `app.py` (crash hook), `hardware.py`, `protocol_session.py` (`CALIB_DONE`, `CHANNEL_CHECK`, lỗi mạng/phần cứng/stall), `calibration_wizard.py`, `pixel_game.py`, `chat_panel.py` và `main_window.py` (cả `_solo_peer`). Tab `Nhật ký` thêm nút `Hiện log: Bật/Tắt` (chỉ tắt hiển thị trên UI, file `.txt` vẫn luôn ghi đầy đủ), bộ lọc nhóm (`ERR/HW/BB84/CAL/LAN/SET/UI/CHAT/GAME/SYS`), ô tick `Chi tiết`, nút `Mở file .txt` và `Thư mục log`. Sửa `_on_busy_changed(False)` không hủy `quick_key_bar` khi còn đang gom lượt tiếp theo (`_fill_origin`/`_refill_pending`) và tăng `rounds=96, target=12` ở chế độ Mô phỏng `Khóa tức thì`. Test: `test_37`, `test_38`.
59. **Đèn Vàng nhầm trên kênh sạch mạch thật (phim lệch nhẹ + LM393 phi tuyến) & `unblocked_clean` mặc định `True` khi hết mẫu bit-0**:
    - Triệu chứng: trên `COM6`/`COM7` thật (rò sáng `Bob 0°` ~26-27%, cặp `(135°, 0°)` rơi `0.056-0.092`), 6 lượt liên tiếp không phải bit-0 ngẫu nhiên đạt `<= 0.08` với `bit0_blocked = 0` khiến `strong_burst = True` và báo nhầm `YELLOW`.
    - Cách sửa: trong `qkd_engine.py:analyze_obstacle_bursts()`, tách helper `_scan_runs()`, hạ `t_burst = 0.06` và thêm ngưỡng tối đen sâu `t_black = 0.032`; `strong_burst` đòi hỏi tối đen thực sự (`max_black_run >= 5`, `black_rounds >= 5`, `unmatched_black_dark >= 2`) và (`len(black_bases) >= 2` hoặc `max_black_run >= 7`); sửa `unblocked_clean = False` khi `not clean_bit0_ls`; siết `polarizer_bias` cho mẫu 64 lượt. Đã xác minh trên `COM6`/`COM7`: 200 lượt sạch `max_black_run = 0` và test che tay thật (`5s -> nghỉ -> 3-4s`) bắt đúng 11/11 lượt `YELLOW` (`6 + 5`), không báo nhầm Eve. Test: `test_37`.
60. **Race condition `_on_ports_detected` / `_refresh_com_ports` hủy phiên Mô phỏng khi đang cắm ESP32 thật**:
    - Triệu chứng: `AutoDetectComWorker` trả kết quả trễ khi người dùng đã chuyển sang Mô phỏng hoặc đang chạy phiên BB84, gọi `set_hw_mode("real", ...)` làm hủy phiên giữa chừng.
    - Cách sửa: dừng `_detect_worker` khi chuyển về Mô phỏng; trong `_on_ports_detected()`, return ngay nếu `hw_mode != "real"` và chỉ cập nhật `esp_status_lbl` nếu `is_busy()`; chặn `_refresh_com_ports()` gọi `set_hw_mode()` khi đang bận (kể cả trong `_start_quick_keygen_bb84` / `_start_bb84_session`). Test: `test_37`.
61. **Tổng hợp lỗi UI/UX, dừng phiên và `1 máy 2 mạch` từ đợt QA chạy thật trên Windows + `COM6`/`COM7` (Round 1-3)**:
    - `QCheckBox` mất chữ ở Dark Mode Windows & `#SoftCobaltBtn:disabled` chưa mờ (`theme.py`).
    - Nhãn `"Khóa && Gửi"` tránh phím tắt `_Gửi`, khóa nút demo/ảnh mẫu khi bận, chỉnh `Khóa tức thì` mạch thật `72 tia / target 6` xong trong 1 lô, tách hex mã hóa sạch & ảnh mẫu `76x36` không chạm chữ (`chat_panel.py`, `aes_visualizer.py`).
    - Tự chọn `1 máy` khi phát hiện đủ 2 mạch thật + ẩn `fact_card`; toast `"Xem 3D lúc truyền khóa?"` chỉ hiện ở tab 0 và đặt sát đáy phải; `btn_stop` đưa banner về `"ĐÃ DỪNG"` + không phát `[ERROR]` khi `TASK_ABORT` có `reason == "user"`; reset `progress_bar` về `"Sẵn sàng"` khi đổi vai; chế độ `hw_h1` riêng + cờ `_hw_h1_awaiting` chống kết quả lạc trong `pixel_game.py`; banner hiệu chuẩn 2D co dãn theo `QFontMetrics`, hạ nhãn `"Mức tối 4095"` khỏi mép trên sparkline (`calibration_wizard.py`), và đồng bộ nhãn servo `6°/20 ms` / `5°/20 ms` trong `circuit_schematics.py`. Test: `test_14`, `test_37`, `test_38`.

#### Việc đã kiểm thật & còn phải kiểm thêm
- **Đã kiểm trực tiếp trên Windows + bo thật `COM6` (Alice) / `COM7` (Bob)**: tự nhận diện 2 bo cùng máy, tự hiệu chuẩn 1 chạm (`0` null latency), BB84 kênh sạch (`GREEN`, `QBER=0.0%`), chat + ảnh mẫu AES-256-GCM, `Khóa tức thì` 1 lô, Game H1/H2, `btn_stop` giữa phiên, âm thanh, bật/tắt Laser tự tắt khi đóng hộp thoại, đọc LDR trực tiếp, che tay thật ngắt quãng (`5s + 3-4s` -> `YELLOW` 11/11 lượt), 3D OpenGL.
- **Còn phải kiểm trên 2 máy tính riêng**: phát Wi-Fi / tường lửa giữa 2 máy khác nhau, nạp firmware trực tiếp từ app, và rút cáp USB đột ngột giữa phiên.
- Hai máy phải chạy **cùng phiên bản app**, vì đợt này thêm gói `__AUTH__`, `CHAT_NACK` và các trường `new_key`, `fill`, `xfer_id`, `reason`.

## 6. Kiến trúc Teardown 3D (đúc kết từ `elvarofficial/teardown`)
Hệ thống tháo lắp 3D được tách module độc lập tại `src/hermex/ui/teardown/` + `src/hermex/assets/hermex_teardown_config.json`, giữ nguyên pipeline **1-pass VBO trên VRAM** của `optical_bench_3d.py` (không FBO, không bloom/GTAO, không cấp phát lại VBO mỗi khung hình):
- **Tách 4 lớp rõ ràng**:
  1. `model_registry.py` + `hermex_teardown_config.json`: nguồn dữ liệu duy nhất về tầng tháo (`layer: 1..4`), `explode_overrides` (31 chi tiết cơ khí **0 va chạm**, khoảng hở an toàn `>= 4 mm`, Alice/Bob đối xứng), danh sách ẩn `cutaway` / mờ `xray`, mô tả `layer_descriptions`, camera từng cụm, nhãn chỉ dẫn và kịch bản `tour_steps`. Tự tính `bbox`, tâm cụm và camera dự phòng nếu thiếu config.
  2. `teardown_engine.py` (toán thuần, không phụ thuộc PyQt/OpenGL): `StagedExplodeSolver` (`smootherstep` bóc tách tầng ngoài trước, lõi sau), `SmoothCameraRig` (nội suy `dt` thực + hủy glide ngay khi kéo chuột), `AutoTourDirector` (chạy vòng kịch bản, nhả quyền tức thì khi chạm chuột/phím hoặc bắt đầu phiên BB84), và `PerfTierGuard` (chạy ngầm 3 bậc: `60 FPS` 16ms -> `30 FPS` 33ms -> `Nhẹ` tắt nhãn khi kéo).
  3. `callout_overlay.py`: chiếu 3D-to-2D (`MVP`), tối đa 5 nhãn tiêu điểm vuông `0px` kèm đường dẫn (mặc định tắt để mô hình thoáng), thanh bước tháo lắp (`Bước 1/4..4/4`) và gợi ý phím tắt nhẹ ở cạnh dưới.
  4. `teardown_controls.py`: thanh điều khiển **1 hàng gọn duy nhất** (`<= 44px`), tiếng Việt tự nhiên: chọn góc nhìn, xem riêng từng cụm (`Toàn bộ máy` + các cụm tự sinh từ JSON), 3 chế độ vỏ (`Vỏ kín` / `Mở vỏ` / `Xuyên thấu`), thanh `Tách` nội suy mượt (`Tách hết`/`Lắp lại`), `Chú thích`, `Tự xoay` (bàn quay 360°), `Giới thiệu` (Auto-Tour), `Lưu ảnh` (PNG cho báo cáo STEM), và `Đặt lại`.
- **Tương tác nhanh & An toàn OpenGL**: Đúp chuột vào chi tiết để phóng vào cụm (đúp nền trống để về toàn cảnh); phím tắt `Space` (tách/lắp), `R` (đặt lại), `X` (xuyên thấu), `T` (tự xoay); click picking dùng `_read_gl_pixel_rgba` (`ctypes.windll.opengl32.glReadPixels` trên Windows) để tránh lỗi chữ ký PyQt6.
- **Đổi model 3D mới không cần sửa code Python**: chỉ cần thay `src/hermex/assets/hermex_model_3d.json` và (tùy chọn) cập nhật `hermex_teardown_config.json`; mọi cụm/chi tiết mới sẽ tự động sinh danh sách cụm, tầng tháo mặc định, camera theo `bbox` và chú thích.
- **Nguyên tắc giữ nguyên từ `teardown`**: một nguồn số liệu thật điều khiển cả hình học lẫn nhãn; luôn cô lập và mở vỏ phần đang hoạt động; camera mượt & rõ cơ cấu; 1 màu nhấn duy nhất (`#00E5A8` khi cô lập, `#FFD43B` khi tổng thể); dừng toàn bộ `QTimer` trong `hideEvent()`/`closeEvent()`.

## 7. Gợi mở phát triển thêm cho Dev & AI Agents kế nhiệm
Các hướng mở rộng an toàn có thể phát triển tiếp mà không phá vỡ lõi hiện tại:
- **Chẩn đoán căn chỉnh tia laser thực địa**: Bổ sung màn hình hướng dẫn căn chỉnh 2 vít Yaw/Pitch dựa trên đường cong `LiveLdrSparkline` khi góc sáng chưa đạt tương phản tối thiểu.
- **Nhật ký thí nghiệm lớp học (STEM Lab Report)**: Xuất báo cáo HTML/PDF nhẹ (dùng `QPainter` hoặc HTML thuần, không thêm thư viện nặng) gồm ảnh chụp đồ thị Sifting, QBER, độ sáng $L$ và kết luận cho nhóm học sinh nộp bài thực hành.
- **Mở rộng chế độ Game & Thử thách**: Thêm màn mô phỏng nhiễu ánh sáng đèn sân khấu động hoặc chế độ thi đấu LAN 2 máy (1 máy làm Alice/Bob, máy kia điều chỉnh góc Eve thời gian thực trong `Đổi vai làm Eve`).
- **Tối ưu phần cứng ESP32-C3**: Bổ sung lệnh kiểm tra phiên bản firmware (`VER\n`) nếu cập nhật đồng bộ cả `firmware/*.ino` và `firmware_manifest.json`.

## 8. Lệnh chạy nhanh & Checklist trước khi kết thúc
- **Chạy ứng dụng**: `py -3.14 main.py --role alice` và `--role bob` (hoặc `python -m hermex --role alice`, `run.bat`).
- **Kiểm thử bắt buộc sau mọi thay đổi**: `py -3.14 tests/test_hermex.py` (phải đạt 100% OK, bao gồm test 0 dấu gạch dài, hiệu chuẩn 3 môi trường x 5 kịch bản, Teardown 3D 0 va chạm và Responsive 4 tỷ lệ màn hình).
- **Dọn dẹp**: Xóa toàn bộ `__pycache__`, `.pyc`, `data/crash.log`, file tạm trước khi commit & push.
