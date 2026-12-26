# AGENTS.md - Quy chuẩn phát triển & Kiểm thử HERMEX (Studio v7)

## 1. Tổng quan & Phần cứng chốt (Firmware v2.1.0 Zero-Heap)
**HERMEX** là hệ quang - điện tử để bàn (< 1 triệu đồng) mô phỏng **BB84 QKD** bằng laser phân cực thật, chạy 1 máy (Mô phỏng / 2 mạch ESP32) hoặc 2 máy LAN.

- **Alice (`DT-7009C #1`, `5V 2A`)**: ESP32-C3 Super Mini, `MG996R` (`GPIO 4`, liền mạch `6°/20 ms` 50 Hz, `BL:0`, bù rung cuối `40-140 ms` khi `>30°`, góc `+`: `0°=0`/`90°=1`, `×`: `45°=0`/`135°=1`), Laser đỏ `MXD1230` (650 nm, 5 mW, 3-5V, <40 mA) qua NPN `S8050` (`E-B-C`) + `R1 10Ω` + `R3 1kΩ` + `R4 10kΩ` tại `GPIO 3` (LEDC `500 Hz`, 8-bit `0-255`, `DEFAULT_LASER_PWM = 5`, luôn reset về `5` khi mở app, `WD:300`, ánh xạ 2D `0->0%/1->50%/5->75%/255->100%`, cảnh báo đỏ khi `PWM > 5`).
- **Bob (`DT-7009C #2`, `5V 1A + 2000µF`)**: ESP32-C3, `MG996R` (`GPIO 4`, `5°/20 ms`, `BL:0`, `bob_mirror=True` hành trình ngắn `0->180°`, `45->135°`, `90->90°`, `135->45°`), `LM393` (`AO -> GPIO 1`, ADC 12-bit, `ADC_11db`).
- **Bảo vệ Firmware v2.1.0**: Boot `GPIO 4` LOW (servo detached, tránh ngược áp khi chỉ cắm USB), `BOOT_SETTLE_MS = 250`, bỏ `HOST_LOST_MS`, soft-start Laser, không tự bật sau brownout, `TEST` trần `PWM <= 5`, `delay(1)` khi rỗi.
- **Tính năng ổn định (38/38 test)**: Tự hiệu chuẩn 2D thật 1 chạm cho 6 kịch bản (ẩn ngưỡng cứng lúc mở, đo `ADC_dark` + 4 cặp góc -> `t_q, t_l, t_block, timing`); tách **Xanh** (an toàn) / **Vàng** (vật cản liên tục & che tay ngắt quãng) / **Đỏ** (Eve, gồm điểm mù `22,5°`); Sifting -> Sample -> Parity -> Toeplitz -> SHA-256 -> AES-256-GCM (chat, tệp, ảnh mẫu, `Khóa tức thì` 1 lô); Game Pixel Art (`5 Màn`, `Sinh tồn`, `Làm Eve` + heatmap, `Mạch thật` H1/H2); Mini-Lab 5 tab, Story 4 chương, tour ngữ cảnh, cỡ chữ `Nhỏ/Vừa/Lớn`, Wi-Fi hotspot 1 chạm (WinRT), nạp Firmware/Driver trực tiếp, `HermexLogger` ghi `.txt`.

## 2. Cấu trúc thư mục (`src`-layout & Single Source of Truth)
```text
hermex/
├── main.py, pyproject.toml, requirements.txt, run.bat, README.md, AGENTS.md
├── src/hermex/
│   ├── app.py                   # Bootstrap Qt, light palette, crash guard
│   ├── core/                    # app_logger, calibration, esp32_flasher, hardware,
│   │                            # lan_transport, latency, protocol_session, qkd_engine,
│   │                            # sound_fx, threads, wifi_hotspot (.py)
│   ├── ui/                      # main_window, theme, optical_bench_2d, optical_bench_3d,
│   │   │                        # pixel_game, chat_panel, aes_visualizer, quantum_cards,
│   │   │                        # help_coach, calibration_wizard, firmware_dialog,
│   │   │                        # circuit_schematics, circuit_viewer, pixel_sprites,
│   │   │                        # click_guard, ux_tour (.py)
│   │   └── teardown/            # model_registry, teardown_engine, callout_overlay, teardown_controls (.py)
│   └── assets/                  # hermex_model_3d.json, hermex_teardown_config.json, sprites/, sfx/
├── firmware/                    # firmware_manifest.json + hermex_{alice,bob}_esp32c3/ (v2.1.0, 115200)
├── hardware/                    # cad/, stl/, schematics/
├── experiments/, data/, scripts/, web/
├── tests/test_hermex.py         # 38 bài test tích hợp & hồi quy
├── logs/                        # .gitkeep (ignore logs/*.txt)
└── legacy/                      # Lưu trữ mã cũ, không phát triển mới
```

## 3. Quy chuẩn UI/UX (Bắt buộc)
1. **Vuông 100% (`border-radius: 0px`)**: Không bo góc ở mọi widget; viền `1.5-2px solid #080B33`.
2. **Đảo gương**: Alice `#B00E37` (Sidebar TRÁI), Bob `#1F2FBF` (Sidebar PHẢI, TopBar đối xứng).
3. **Màu chuẩn**: Navy `#080B33`/`#060A28`, trắng `#FFFFFF`/`#EEF1FC`, Vàng `#FFD43B`, Xanh `#00E5A8`, Đỏ `#FF2E55`.
4. **Hiệu năng**: Cấm `QGraphicsDropShadowEffect`; mặc định **60 FPS** (`16 ms`) + tùy chọn lưu bền `Tiết kiệm pin (30 FPS)` (`_low_power_fps`); dừng `QTimer` trong `hideEvent()`; cache nền tĩnh `QPixmap`; tính motion theo `dt` thực.
5. **Ngôn ngữ & Responsive**: Tiếng Việt ngắn tự nhiên, icon `get_icon()` Pixel Art thay emoji, **cấm `U+2013`/`U+2014`** (chỉ dùng `-`), viết `&&` cho `&` trên nút/tab Qt. Sạch từ `1024x768`..`1920x1080` kể cả `Cỡ chữ: Lớn` (`fit_to_screen()`, `_exec_dialog()`, `QScrollArea`, `setWordWrap(True)`, nút `MainWindow`/`StoryIntroDialog` `<= 18` ký tự, `NoFocus` cho nút Game/3D).

## 4. Bất biến KHÔNG ĐƯỢC PHÁ HỎNG
1. **Bảo mật BB84**: Cấm gửi `alice_bits`, `alice_angles`, bit khóa bí mật qua TCP ở chế độ Mạch thật (TN5 xuất CSV cục bộ, ghép qua `experiments/merge_tn5.py`); LAN dùng PIN 6 số + `__AUTH__` HMAC-SHA256 + `seq`.
2. **Hiệu chuẩn thật**: Ẩn ngưỡng cứng lúc mở; đo qua `compute_quick_calib_2d` + `compute_adaptive_thresholds` + `has_bad_calib_contrast()`; `timing` từ `core/latency.py` ưu tiên hơn gợi ý sáng.
3. **1 nguồn sự thật**: `esp32_flasher.py` đọc trực tiếp `firmware/` + SHA-256; lý thuyết ở `quantum_cards.py`; toán Eve duy nhất `qkd_engine.eve_expected()`; sửa nhãn 3D đồng bộ `hermex_model_3d.json`, `web/js/mo-hinh-data.js`, `scripts/export_3d_model.py`, `web/index.html` (giữ khóa `ref_laser_syd1230`).
4. **Serial & Phụ thuộc**: Giữ lệnh v1 (`<angle>\n`->`OK:<angle>`, `L:<pwm>`/`LON`/`LOFF`->`LASER:<pwm>`, `<angle>,<wait_ms>\n`/`R\n`->`LDR:<val>`) + v2 (`VER`, `PING`, `STAT`, `STOP`, `DETACH`, `BL:0/1`, `TEST`, `WD:<sec>`, `RS`); luôn mở bằng `open_serial_no_reset()` (`dtr=False, rts=False`); chỉ dùng `requirements.txt` (`py -3.14`), cấm `PyQt6-WebEngine`.
5. **Trung thực khoa học**: Luôn nêu rõ HERMEX mô phỏng BB84 bằng laser cổ điển, chưa phải photon đơn lẻ.

## 5. Luật sống & Sổ tay phòng lỗi lặp lại (61 lỗi đã xử lý)
> **Luật sống**: Mọi luật mới, đổi phần cứng hoặc lỗi vừa sửa phải ghi vào mục 5 trong cùng commit và **giữ `AGENTS.md` `< 19 KB`** để không bị cắt cụt ở hội thoại mới.

### 5.1 Serial, Laser, Cảm biến & Phần cứng
- 1 cổng COM chỉ 1 luồng giữ (`SyncESP32Board` tự khóa); dialog đọc Serial dừng worker ở cả `done()` và `closeEvent()`.
- **An toàn Laser**: Bật tay đặt `ctrl.manual_laser_on = True` (`WD:0`); mọi đường thoát (`CalibrationWizardDialog.done()`, `_open_calibration_wizard()`, `MainWindow.closeEvent()`) gọi `turn_off_manual_laser()` (`L:0` + `WD:300`). **Cấm gửi `L:255` khi dò COM** (chỉ gửi `L:0`). `DEFAULT_LASER_PWM = 5` luôn reset khi mở app & bấm `Mặc định`.
- **Cổng Bob & Đo sáng**: Dùng `_resolve_bob_port()` (không mở COM Alice gửi `R\n`); `_toggle_live_meter`/`_toggle_h2_live` kiểm `_live_worker is not None`, ngủ lát `20 ms`, `retire_thread()`; ẩn preset ảo ở Mạch thật.
- **Nhận diện & Race COM**: KHÔNG tự `_switch_role()` khi cắm mạch khác vai (chỉ hiện `role_suggest_bar` có `Bỏ qua`, ưu tiên cổng chưa định danh để nạp mạch; badge màu `Đang ở trạm: ALICE/BOB`). Dừng `_detect_worker` khi về Mô phỏng; `_on_ports_detected()` return nếu `hw_mode != "real"`, chỉ cập nhật nhãn khi `is_busy()`; `_refresh_com_ports()` cấm gọi `set_hw_mode()` lúc bận.
- **Cơ khí & Hiệu chuẩn**: `bob_mirror=True` dùng hành trình ngắn `180°<->135°` (45° thay 135°). Ép Alice `0°` (`r_idx=-1`) trước khi đo `bob_servo`/`alice_servo`. `laser_off`/`laser_on` lặp #2 đợi `_lat_laser_cb` (`_on_alice_laser_done()`) mới gửi `LAT_PROBE`. `_persist_timing()` tạo khung `calib_2d` tối thiểu nếu chưa quét sáng. Đo 15 mẫu tối kèm `dark_sd` thật; quét 2D 3 vòng (`12` bước) mạch thật / 2 vòng (`9` bước) mô phỏng; bắt `col_span_net <= 0` để báo đảo/mất tương phản.

### 5.2 Mạng LAN, Giao thức 2 máy & Quản lý phiên
- `connect_lan()` luôn phát `offline` trước -> hiện `pin_show` và bật `LanDiscoveryBroadcaster` **sau** `connect_lan()`; tắt broadcaster ở trạng thái khác "đang chờ".
- Bắt tay `__AUTH__` HMAC đúng PIN mới phát `connected`; sai PIN giữ PIN chờ tiếp (tối đa 8 lần, 4s timeout); `_release_net()` trả `ctrl.net = None`; lọc PIN/IP qua `_clean_pin_input()` & `_read_address()`.
- Dữ liệu mạng phải kiểm kiểu (`parse_discovery_packet()`); **cấm tạo widget ngoài UI thread** (crash guard ghi `data/crash.log`, chỉ mở `QMessageBox` trên UI thread).
- Chờ máy kia đi qua `_begin_net_task()` + `_stall_timer`; `PEER_SILENT_S = 12s`; ngắt socket cưỡng bức trên Windows dùng `_close_quietly()` (gồm `close()`); dừng phiên gọi `_abort_peer(reason)` (`reason=="user"` không phát `[ERROR]`); `btn_stop` đặt banner `"ĐÃ DỪNG"`.
- Gửi mạng async qua `_tx_queue` + `_sender_loop` (cấm `sendall()` trên UI thread); tệp có `xfer_id`, báo `"Đã gửi xong"` khi có `FILE_ACK`; nhận qua `safe_received_name()`, `unique_path()`, `is_risky_file()` (tên gốc dùng xác thực AES-GCM).
- `2 máy` chưa nối gọi `_warn_need_peer()`, không âm thầm chạy 1 máy; đủ 2 mạch thật cắm chung 1 máy tự bật `1 máy`; mọi phiên kiểm `mode_mismatch()`, lỗi qua `friendly_hw_error()` (cấm `emit(str(e))`); solo sandbox nối `peer.angle_updated` và `blockSignals(True)` khi dừng.
- **Khóa gắn 1 kết nối**: ngắt/đổi vai/đổi chế độ gọi `_after_link_lost()` + `_drop_key()` + `_reset_result_view()` (reset `progress_bar`); lệch khóa trả `CHAT_NACK`.
- **Gom khóa nhiều lô**: đồng bộ `new_key`/`fill` cả 2 máy; chỉ hiện `"ĐÃ MỞ KHÓA"` ở `_on_key_state_changed(True)` (không hiện ở `GREEN` khi `is_gathering_key()`); kiểm bận bằng `is_busy()` (gồm `_refill_pending`, `_fill_origin`); cầu chì `_zero_gain_streak` chặn lặp `0 bit/lượt`; `MAX_FILL_REAL=16`, `MAX_FILL_VIRTUAL=8`; `_resume_pool` giữ bit sạch cho nút `Tiếp tục`; mạch thật mặc định `per_round_dark_diff=False` (**bật Laser trong `_send_init()` trước Round 0**), `64 tia / 16 bit` (`Khóa tức thì` thật `72/6` = 1 lô; ảo `240/128`, `Khóa tức thì` ảo `96/12`). Hiệu chuẩn 2 máy Single Master (`Alice`) qua `AUTO_CALIB_REQ` + `_calib_pending_ack` (`3.5s`).

### 5.3 Vật cản (Vàng) vs Eve (Đỏ)
- `analyze_obstacle_bursts()` (`qkd_engine.py`) dùng `_scan_runs()` (`t_burst=0.06`, `t_black=0.032`): bắt cụm che tay ngắn khi ngoài cụm sạch (`unblocked_clean=False` nếu hết mẫu bit-0) và không lệch cực (`polarizer_bias` siết cho mẫu 64 lượt). `strong_burst` đòi tối đen thật (`max_black_run>=5`, `black_rounds>=5`, `unmatched_black_dark>=2`, `len(black_bases)>=2 or max_black_run>=7`): **0 báo Vàng nhầm** trên kênh sạch mạch thật, bắt trọn che tay ngắt quãng (`5s -> nghỉ -> 3-4s`).
- `refine_eve_case()` chỉ gọi "góc khéo 22,5°" khi góc trong `15°-30°`; `eve_expected()` duy nhất ở `qkd_engine.py` (chạy `test_31` khi đổi `VirtualBenchConfig`).

### 5.4 Luồng nền (`QThread`), Hiệu năng & Log
- Cấm gọi `arduino-cli`, PowerShell, Serial hay socket chặn trên UI thread.
- Dọn luồng qua `core/threads.py: retire_thread()` + `_unhook()` + `atexit`; cấm `deleteLater()` QThread đang chạy hay lambda signal giữ chính worker.
- `HermexLogger` (`core/app_logger.py`) ghi `logs/hermex_<role>_*.txt` (xoay 20 file, `flush()` ngay, mirror `hermex_latest.txt`) kể cả khi nút `Hiện log` tắt.

### 5.5 Giao diện, Chat, Game, 3D & Onboarding
- Dữ liệu từ máy kia (chat, tên, tệp) bắt buộc `PlainText`; lọc `strip_invisible()`, ngắt `_soft_wrap()`, cuộn `rangeChanged`, tối đa 200 dòng; xóa style bằng `theme.clear_inline_style()`; lỗi gọi thêm `show_note()`; `QCheckBox` rõ trên Dark Mode Windows, `#SoftCobaltBtn:disabled` mờ; `QSpinBox`/`QComboBox` dùng `arrow_up.png`/`arrow_down.png`; PWM gom qua `_vsync_timer` (`120 ms`).
- Ẩn mục không thuộc vai (Bob ẩn Laser/PWM/trừ nền, chỉ `0°/45°`; Alice không có Bob ẩn LDR); khóa toàn bộ nút/menu/demo khi `busy_changed(True)` (trừ `btn_stop`).
- Game: `eventFilter` ưu tiên phím, nút `NoFocus`, quay lại tab đếm `_tab_paused`, `save_running_score()` trước khi bỏ ván, `hw_h1` riêng + `_hw_h1_awaiting`. Toast 3D chỉ tab 0 sát đáy phải; `"Mức tối"` sparkline tụt dưới đường đứt khi sát mép trên; `circuit_schematics.py` đồng bộ `6°/20 ms` / `5°/20 ms`.
- Onboarding: KHÔNG commit `src/hermex/Hermex_settings.json`; `"Không hiện lại lần sau"` mặc định tắt; `fs()` + `rescale_inline_fonts()` đổi cỡ chữ toàn app; đọc đúng `last_role` + `_challenges_done`; gọi `_update_next_step_guidance()` khi đổi trạng thái/hết bận (`keep_title=True`).

## 6. Teardown 3D
- 4 lớp `src/hermex/ui/teardown/` (`model_registry`, `teardown_engine`, `callout_overlay`, `teardown_controls`) + `hermex_teardown_config.json`, giữ **1-pass VBO trên VRAM** (không FBO/bloom, 31 chi tiết 0 va chạm).
- Picking qua `_read_gl_pixel_rgba` (`ctypes.windll.opengl32.glReadPixels` Windows); phím `Space`/`R`/`X`/`T`; control bar 1 hàng `<= 44px`; đổi model chỉ cần thay JSON; dừng `QTimer` trong `hideEvent()`/`closeEvent()`.

## 7. Quy trình Test App trực tiếp & Phối hợp Người dùng Test Phần cứng

### 7.1 Test tự động & tĩnh (PowerShell 5.1, dùng `;` thay `&&`)
- Unit test (`38/38 OK`, ~80s):
  `$env:QT_QPA_PLATFORM='offscreen'; $env:HERMEX_DISABLE_FILE_LOG='1'; py -3.14 -m unittest tests/test_hermex.py -v`
- Quét dấu gạch dài (`U+2013`/`U+2014`) trong `src/hermex/`, `firmware/`, `scripts/`, `tests/`, `AGENTS.md` phải rỗng `[]`.

### 7.2 Mở App thật & Test trực tiếp (Real GUI + ESP32 / Mô phỏng)
- **Cô lập file tạm**: Script & PNG lưu trong `<appDataDir>\brain\<conversation-id>\scratch\`, **cấm tạo file tạm trong repo**.
- **Chạy thật 100%**: KHÔNG đặt `QT_QPA_PLATFORM=offscreen` hay `HERMEX_DISABLE_FILE_LOG=1` để cửa sổ PyQt6 hiện thật và `HermexLogger` ghi `logs/hermex_<role>_*.txt`.
- **Cấu hình an toàn**: Trỏ `settings_path` sang JSON tạm trong scratch (`_story_seen/_tour_seen/_game_tour_seen: True`); **không sửa tay `calib_2d.json`**; chỉ stub `QMessageBox` để ghi nhận popup.
- **Dialog phi-modal**: Dùng `.show()` + `widget.grab().save(...)` + `.close()` (không `.exec()` trong auto-test) để `done()` dừng QThread & nhả COM sạch.
- **Mạch thường dùng**: 1 máy 2 bo (`COM6=Alice`, `COM7=Bob`; xác nhận nếu đổi cổng).
- **Luồng cần kiểm**: Tự dò 2 bo -> Hiệu chuẩn 1 chạm (`0` null latency) -> BB84 64 tia sạch (`GREEN`, khóa nút bận) -> Chat/ảnh mẫu AES-256 -> `Khóa tức thì` 1 lô -> Game H1/H2 -> `btn_stop` giữa phiên -> `CalibrationWizardDialog` (LDR live + Laser tự tắt khi đóng) -> `Esp32FlasherDialog` -> Eve `22.5°` ảo + race `real->virtual` -> Mini-Lab/Sơ đồ/3D -> `1024x768` cỡ Lớn cả Alice/Bob.
- **Bắt buộc**: Đọc **HẾT** `logs/hermex_*.txt` (không đoán từ `stdout`) và xem **MỌI PNG chụp được**; sửa xong chạy lại tới khi sạch.

### 7.3 Phối hợp Người dùng Test Vật lý (Che tay / Kính Eve / 2 máy)
Với thao tác vật lý (che tay `5s -> nghỉ -> 3-4s`, kính Eve `22.5°`/`45°`, rút USB, LAN 2 máy), mở **HERMEX thật** kèm **thanh nhắc nổi vuông `0px`, tương phản cao, always-on-top ở mép trên**, cập nhật theo `win.ctrl.progress_changed` và phát `SFX.play("alarm"/"click"/"green_ok")`:
1. Hiệu chuẩn khe sạch trước (`"GIỮ KHE SẠCH, CHƯA CHE TAY"`).
2. Đếm ngược `6-8 s` để người dùng vào vị trí.
3. Đổi màu + chữ to + còi theo lượt (VD `r=0..7` sạch -> `r=8..14` **`CHE TAY 1 (~5s)`** -> `r=15..22` **`BỎ TAY NGHỈ`** -> `r=23..28` **`CHE TAY 2 (~3-4s)`** -> `r=29..63` **`BỎ TAY HẲN`**).
4. Nhắn người dùng ngay khi cửa sổ mở.
- Bắt `channel_result`, `bob_adcs`, `bob_norm_l`, `bob_bases`, `matched_indices` trong callback `channel_result` đầu tiên từ `win._solo_peer`/Bob; xuất JSON + PNG + đối chiếu `.txt`.

### 7.4 Trạng thái kiểm chứng
- **Đã kiểm thật (Windows + `COM6`/`COM7`)**: 1 máy 2 mạch, hiệu chuẩn 1 chạm, BB84 sạch, AES chat/ảnh mẫu, `Khóa tức thì` 1 lô, Game H1/H2, `btn_stop`, Laser tự tắt, LDR live, che tay ngắt quãng (`11/11` `YELLOW`), 3D OpenGL.
- **Cần kiểm 2 máy riêng** (cùng bản app): Wi-Fi/tường lửa LAN, nạp firmware từ app, rút USB đột ngột.

## 8. Lệnh chạy, Mở rộng & Checklist trước Push
- **Chạy**: `py -3.14 main.py --role alice` / `--role bob` (hoặc `python -m hermex`, `run.bat`).
- **Mở rộng**: Căn Yaw/Pitch theo `LiveLdrSparkline`, xuất báo cáo STEM HTML/PDF nhẹ (`QPainter`/HTML thuần), màn Game nhiễu đèn động/LAN 2 máy, kiểm `VER\n` khi nâng firmware.
- **Trước push**: Giữ `AGENTS.md < 19 KB`, pass `38/38` test + `0` dấu gạch dài, xóa `logs/*.txt`, `__pycache__`, `data/crash.log`, file tạm; giữ `src/hermex/Hermex_settings.json` untracked; `git status` sạch.
