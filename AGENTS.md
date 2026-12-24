# AGENTS.md - Hướng dẫn tổng quan & Quy chuẩn phát triển HERMEX

## 1. Giới thiệu & Hiện trạng dự án (Hermex Studio v7)
**HERMEX** là hệ thống quang - điện tử để bàn (chi phí linh kiện < 1.000.000đ) mô phỏng giao thức phân phối khóa lượng tử **BB84** bằng ánh sáng phân cực thật, phục vụ giáo dục STEM và thực nghiệm bảo mật tầm gần giữa 2 máy tính qua LAN.
- **Trạm phát (Alice · Hộp DT-7009C #1 · Adapter 5V 2A)**: ESP32-C3 Super Mini điều khiển Servo `MG996R` (`GPIO 4`) xoay phim phân cực 4 góc BB84 (`+`: `0°`=0, `90°`=1; `×`: `45°`=0, `135°`=1) và đóng/cắt/PWM Laser đỏ `MXD1230` (650 nm, 5 mW, DC 3-5V, < 40 mA) qua NPN `S8050` (`E-B-C`) + trở `R1 10Ω` tại `GPIO 3` (LEDC **`500 Hz`**, 8-bit `0-255`, mặc định **`PWM = 5/255`**, watchdog mặc định **`300 s`**; ánh xạ hiển thị 2D `0->0%`, `5->50%`, `255->100%`).
- **Trạm thu (Bob · Hộp DT-7009C #2 · Adapter 5V 1A + 2000µF)**: ESP32-C3 xoay Servo `MG996R` (`GPIO 4`, bước mềm `4°/20 ms`) chọn cơ sở `+` (`0°`) hoặc `×` (`45°`) và đọc module `LM393` (`AO` -> `GPIO 1`, ADC 12-bit, `ADC_11db`).
- **Trạng thái ổn định hiện tại (đã vượt 23/23 bài test tích hợp trong `tests/test_hermex.py`)**:
  1. **Tự hiệu chuẩn môi trường thật trước khi hiển thị ngưỡng**: Mới mở app luôn ẩn ngưỡng số cứng (`15% / 78%`), bắt buộc đo `ADC_dark` + 4 cặp góc `0°/90°/45°/135°` qua cùng 1 đường ống 2D cho cả Mạch thật và Mô phỏng để suy ra `(t_q, t_l, t_block, optimal_wait_ms)` phù hợp căn phòng.
  2. **Tách bạch 3 trạng thái bằng QBER + độ sáng $L$**: **Đèn Xanh** (an toàn), **Đèn Vàng** (vật cản che tia, không báo nhầm Eve), **Đèn Đỏ** (bất thường phân cực - bắt gọn cả góc điểm mù $22,5^\circ$ khi QBER thấp nhưng $L \approx 73\% < t_l$).
  3. **Mật mã khép kín**: Sifting -> Kiểm tra mẫu -> Sửa lỗi Parity -> Băm **SHA-256** -> Mã hóa **AES-256-GCM** cho tin nhắn và tệp tin.
  4. **Trải nghiệm STEM & Tiện ích 1 chạm**: Game Pixel Art nâng cấp Phương án B (`5 Màn` + `Sinh tồn` có Timer, Hạt nhiễu Eve, `Quét Eve! [E]`, Bão ánh sáng, Top 3 kỷ lục; `Làm Eve` có Bản đồ nhiệt `0°..90°` + 3 nhiệm vụ trinh sát; `Mạch thật` H1/H2), Mini-Lab lượng tử 5 tab, Trình diễn AES-256-GCM 3 chặng (kèm thử ảnh mẫu), âm thanh 8-bit offline, phát Wi-Fi nội bộ 1 chạm (WinRT), và Nạp Firmware + Driver ESP32-C3 trực tiếp từ app.
  5. **Kết nối ESP32-C3 ổn định & Điều khiển Laser trực tiếp**: Dùng `open_serial_no_reset()` (`dtr=False, rts=False`) để không reset USB-CDC khi mở cổng; gửi `WD:0` khi bật Laser thủ công và `WD:300` khi tắt; thanh trượt PWM `0-255` live (`sliderReleased` gửi ngay `L:<pwm>`).
  6. **Tự nhận diện vai trò Alice/Bob chống xung đột & Giao diện Nâng cao 3 tab**: Cắm 1 mạch khi đang nhàn rỗi sẽ tự chuyển sang đúng vai Alice/Bob; cắm đồng thời 2 mạch trên 1 máy sẽ giữ nguyên vai hiện tại và hiển thị cả 2 cổng COM. Chế độ Nâng cao (`lab_params_box`) được tổ chức gọn thành 3 tab (`Phiên`, `Tia & Lỗi`, `Ghi & Ảo`).
  7. **Tối ưu Firmware ESP32-C3 v2.0 Zero-Heap**: Cả 2 bo dùng `delay(1)` nhường CPU tiết kiệm điện khi nhàn rỗi (độ trễ phản hồi `<= 1 ms`), gộp lệnh PWM trùng và chống spam lệnh Servo (`< 80 ms` phạt nhiệt).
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
│   │   ├── calibration.py               # Hiệu chuẩn 2D thật, compute_adaptive_thresholds, servo_trim
│   │   ├── esp32_flasher.py             # Đọc firmware/firmware_manifest.json + SHA-256 + cài driver
│   │   ├── hardware.py                  # Serial ESP32-C3 thật + Sa bàn ảo Malus
│   │   ├── lan_transport.py             # UDP 5051, TCP 5050, Heartbeat & Firewall
│   │   ├── latency.py                   # Tự đo độ trễ mạch thật, laser_on/off_ms, Single Master AUTO_CALIB_REQ
│   │   ├── protocol_session.py          # Phiên BB84 đầy đủ, Sifting, Parity, AES-256-GCM
│   │   ├── qkd_engine.py                # Động cơ QKD BB84, Parity, Toeplitz, SHA-256, AES-256-GCM
│   │   ├── sound_fx.py                  # Âm thanh 8-bit WAV offline
│   │   └── wifi_hotspot.py              # Phát Wi-Fi nội bộ 1 chạm (WinRT)
│   ├── ui/                              # Giao diện PyQt6 (vuông 0px, đảo gương Alice/Bob)
│   │   ├── main_window.py               # Cửa sổ chính responsive 4 tỷ lệ màn hình
│   │   ├── theme.py                     # QSS chuẩn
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
│       ├── sprites/                     # 26 sprite Pixel Art 16x16 CC0
│       └── sfx/                         # 8 WAV 8-bit
├── firmware/                            # Nguồn duy nhất cho ESP32-C3 (v2.0 Zero-Heap, 115200 baud)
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
├── logs/                                # Nhật ký runtime (.gitkeep)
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
- Hiệu chuẩn 2 trạm đo nền tối khi Laser Alice tắt trước, rồi mới quét 4 cặp góc.
- Thông số chờ (`alice_settle_ms`, `laser_on_ms`, `laser_off_ms`, `laser_settle_ms`, `wait_ms`) lấy từ `core/latency.py`; số đã đo hoặc chỉnh tay được ưu tiên hơn gợi ý theo ánh sáng.

## 5. Quy tắc cập nhật AGENTS.md & Sổ tay phòng lỗi lặp lại (Bắt buộc cho mọi Agent)
> **Luật sống**: Mỗi khi dự án có quy tắc mới, đổi phần cứng/kiến trúc, hoặc **phát hiện và sửa một lỗi thực tế**, bắt buộc ghi thẳng vào `AGENTS.md` ngay trong cùng commit trước khi push để mọi AI agent và dev kế nhiệm đọc được và tuyệt đối không lặp lại lỗi cũ.

### Sổ tay 12 lỗi đã sửa cần phòng tránh vĩnh viễn
1. **Serial ESP32-C3 tự reset USB-CDC & tranh chấp cổng COM**: Luôn mở cổng qua `open_serial_no_reset()` (`dtr=False, rts=False`); mỗi cổng COM chỉ 1 luồng giữ (`SyncESP32Board` tự khóa).
2. **Lỗi `QThread: Destroyed while thread '' is still running`**: Mọi dialog có luồng nền phải dừng/tách worker trong cả `done()` và `closeEvent()`, không chỉ `closeEvent()`. Với luồng quét nền dài (như `_scan_worker` / `_verify_worker` trong `firmware_dialog.py`), dùng `_detach_worker` + `_ORPHAN_WORKERS` kèm `atexit.register(_wait_orphan_workers)` để tiến trình thoát sạch `EXIT=0`.
3. **Giật/đơ giao diện do gọi I/O nặng trên UI thread**: Tuyệt đối không gọi `arduino-cli`, PowerShell hay Serial trực tiếp trên luồng giao diện.
4. **Banner `"ĐÃ MỞ KHÓA"` hiện sớm khi đang gom khóa nhiều lượt**: Trong `_on_channel_result(GREEN)`, nếu `not session_key_bits` và `self.ctrl._fill_origin`, chỉ hiện `"KÊNH SẠCH · GOM KHÓA"` và ẩn `btn_goto_chat`; chỉ chuyển `"AN TOÀN · ĐÃ MỞ KHÓA"` trong `_on_key_state_changed(active=True)`.
5. **Vòng kính máy kia đứng im trên Sa bàn 2D ở chế độ 1 máy**: Trong `start_solo_sandbox()`, bắt buộc nối `peer.angle_updated.connect(self._on_angle_updated)` và gọi `sp.blockSignals(True)` khi `_stop_solo_peer()`. Khi đổi `2 máy -> 1 máy` lúc đang chờ kết nối, phải dừng `_broadcaster` và `disconnect_lan()` để `lan_chip` về `"Sẵn sàng"`.
6. **Nút bấm game nuốt phím `Space` / `A` / `D` / `E`**: Mọi nút điều khiển chơi trong `PixelGameWidget` phải đặt `Qt.FocusPolicy.NoFocus`.
7. **Tràn ngang ở màn `1024x768` khi bật `Cỡ chữ: Lớn`**: Mọi nhãn câu dài trong Dock/Coach (`def_goal`, `def_report`, `ContextCoachBar`, `spy_missions_lbl`) bắt buộc bật `setWordWrap(True)`, `ContextCoachBar` dùng `setMaximumHeight(72)`, và tên mọi `QPushButton` trong `MainWindow` / `StoryIntroDialog` giữ `<= 18` ký tự.
8. **Cache onboarding trong `Hermex_settings.json` làm mất Câu chuyện dẫn đầu**: Không commit `src/hermex/Hermex_settings.json` mang cờ `_story_seen: true` của máy dev. Trong `StoryIntroDialog`, giữ checkbox `"Không hiện lại lần sau"` mặc định **tắt**, chỉ lưu `_story_seen = True` khi user tự tick; giữ nút `Cài đặt -> Đặt lại hướng dẫn`.
9. **Dấu gạch dài & linh kiện cũ**: Tuyệt đối cấm `U+2014` / `U+2013` trên toàn bộ mã nguồn hoạt động (`src/hermex/`, `firmware/`, `scripts/`, `tests/`) và `AGENTS.md`; cấm để sót tên transistor NPN đời cũ hay giá trị trở hạn dòng laser cũ (phần cứng chốt: `S8050 E-B-C`, `R1 10Ω`, `MXD1230`, PWM `500 Hz`).
10. **Đo `bob_servo` báo `"không đo được"` do góc Alice lệch**: Trước khi đo độ trễ `bob_servo` và `alice_servo` trên mạch thật, luôn ép Alice xoay về `0°` (`enqueue_alice_angle(-1, 0, ...)`, bỏ qua emit `r_idx < 0`) để biên độ tương phản sáng/tối đạt tối đa.
11. **Mất số đo độ trễ khi tắt app nếu chưa có `calib_2d`**: `_persist_timing()` phải luôn tạo khung `calib_2d` tối thiểu và lưu xuống đĩa ở chế độ Mạch thật ngay cả khi người dùng đo độ trễ trước lúc đo ánh sáng.
12. **Xung đột khi Alice và Bob bấm hiệu chuẩn cùng lúc hoặc spam nút**: Mọi lệnh tự hiệu chuẩn 2 máy phải qua cơ chế Single Master (`Alice`) với gói `AUTO_CALIB_REQ`; Alice đang bận sẽ bỏ qua êm ái, Bob đặt `_calib_pending_ack` + khóa nút bấm cho tới khi nhận `LAT_INIT` / `CALIB_INIT` / `TASK_ABORT` hoặc hết timeout `3.5s`.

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
