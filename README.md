<div align="center">

# HERMEX

**Optical BB84 Quantum Key Distribution STEM Demonstrator (PyQt6 + ESP32-C3 + OpenGL 3D).**  
*Hệ thống quang - điện tử để bàn mô phỏng giao thức phân phối khóa lượng tử BB84.*

![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?style=for-the-badge&logo=python&logoColor=white)
![PyQt6](https://img.shields.io/badge/PyQt6-41CD52?style=for-the-badge&logo=qt&logoColor=white)
![OpenGL](https://img.shields.io/badge/OpenGL_3D-5586A4?style=for-the-badge&logo=opengl&logoColor=white)
![ESP32-C3](https://img.shields.io/badge/ESP32--C3-v2.0_Zero--Heap-E7352C?style=for-the-badge&logo=espressif&logoColor=white)

[Tiếng Việt](#tiếng-việt) · [English](#english)

</div>

---

<h2 id="tiếng-việt">Tiếng Việt</h2>

## 1. Giới thiệu

**HERMEX** (phiên bản **Studio v7**) là sa bàn quang - điện tử để bàn (chi phí linh kiện < 1.000.000đ) mô phỏng giao thức phân phối khóa lượng tử **BB84** bằng ánh sáng phân cực thật, phục vụ giáo dục STEM và thực nghiệm bảo mật tầm gần giữa 2 máy tính qua mạng LAN.

> **Lưu ý trung thực khoa học:** HERMEX mô phỏng nguyên lý BB84 bằng **laser cổ điển kết hợp phim phân cực và cảm biến LDR** (chưa phải nguồn photon đơn lẻ lượng tử thực sự).

## 2. Tính năng nổi bật

- **Tự hiệu chuẩn môi trường thật (`calib_2d.json`)**: Mới mở ứng dụng luôn ẩn các ngưỡng số cứng; bắt buộc đo `ADC_dark` cùng 4 cặp góc `0°/90°/45°/135°` để tự suy ra ngưỡng `(t_q, t_l, t_block, optimal_wait_ms)` phù hợp với ánh sáng căn phòng.
- **Phát hiện 3 trạng thái kênh bằng `QBER` + độ sáng `L`**:
  | Trạng thái | Ý nghĩa | Hành động |
  | :--- | :--- | :--- |
  | **Đèn Xanh** | Kênh an toàn, `QBER` thấp và độ sáng `L` đạt ngưỡng | Sửa lỗi Parity -> SHA-256 -> AES-256-GCM |
  | **Đèn Vàng** | Vật cản che tia (không báo nhầm Eve) | Dừng, kiểm tra đường truyền quang |
  | **Đèn Đỏ** | Bất thường phân cực (bắt cả góc điểm mù `22,5°` khi `L < t_l`) | Hủy khóa ngay lập tức |
- **Mật mã khép kín & Bảo mật LAN**: Sifting -> Kiểm tra mẫu -> Sửa lỗi Parity -> Rút trích khóa **Toeplitz** -> Băm **SHA-256** -> Mã hóa **AES-256-GCM** cho tin nhắn và tệp tin. Hỗ trợ xác thực PIN 6 số + `HMAC-SHA256` kèm `seq`; tuyệt đối không gửi `alice_bits` hay khóa bí mật qua mạng.
- **Sa bàn 2D & Mô hình 3D OpenGL + Teardown**:
  - Sa bàn 2D đồng bộ góc quay servo thật, HUD định luật Malus, sóng phân cực và dải Sifting.
  - Mô hình 3D OpenGL 1-pass VBO (32 chi tiết cơ khí, **0 va chạm** khi tháo tung với khoảng hở `>= 4 mm`), hỗ trợ:
    - Chọn góc camera, xem riêng từng cụm linh kiện, 3 chế độ vỏ (**Vỏ kín** / **Mở vỏ** / **Xuyên thấu**).
    - Thanh trượt **Tách** nội suy mượt theo 4 tầng lắp ráp, kèm hướng dẫn bước (`Bước 1/4..4/4`).
    - **Chú thích** 3D-to-2D (mặc định tắt để mô hình thoáng), **Tự xoay** bàn quay 360°, **Giới thiệu** (Auto-Tour nhả quyền tức thì khi chạm chuột), **Lưu ảnh** PNG cho báo cáo thực hành và **Đặt lại**.
    - Đúp chuột vào chi tiết để phóng nhanh vào cụm; phím tắt `Space` (tách/lắp), `R` (đặt lại), `X` (xuyên thấu), `T` (tự xoay).
    - Bộ bảo vệ hiệu năng ngầm `PerfTierGuard` (60 FPS -> 30 FPS -> Nhẹ) giúp chạy ổn định trên máy yếu.
- **Trải nghiệm STEM & Tiện ích 1 chạm**: Game Pixel Art 3 chế độ độc lập, Câu chuyện nhập môn 4 chương, Mini-Lab lượng tử 5 tab, Trình diễn AES-256-GCM 3 chặng, 4 sơ đồ mạch vector chuẩn datasheet ESP32-C3 Super Mini, phát Wi-Fi nội bộ 1 chạm (WinRT), và Nạp Firmware v2.0 + Driver CH340/CP2102 trực tiếp từ ứng dụng.

## 3. Cấu trúc thư mục chuẩn công nghiệp

Repo sử dụng chuẩn **Python `src`-layout** phân tách rõ ứng dụng, firmware, cơ khí, thực nghiệm, kiểm thử và mã nguồn cũ lưu trữ:

```text
hermex/
├── main.py                              # Điểm khởi chạy gốc (`py -3.14 main.py`)
├── pyproject.toml                       # Metadata gói Python (PEP 621, src-layout)
├── requirements.txt                     # Thư viện Python cần thiết
├── run.bat                              # Khởi chạy nhanh trên Windows
├── README.md                            # Tài liệu song ngữ Việt - Anh
├── AGENTS.md                            # Quy chuẩn kiến trúc cho Dev & AI Agents
├── src/
│   └── hermex/                          # Gói ứng dụng PyQt6 chính
│       ├── __init__.py
│       ├── __main__.py                  # Hỗ trợ `python -m hermex`
│       ├── app.py                       # Khởi tạo Qt, bảng màu sáng, crash guard
│       ├── core/                        # Logic BB84, hiệu chuẩn, serial, LAN, flasher
│       │   ├── calibration.py
│       │   ├── esp32_flasher.py
│       │   ├── hardware.py
│       │   ├── lan_transport.py
│       │   ├── protocol_session.py
│       │   ├── qkd_engine.py
│       │   ├── sound_fx.py
│       │   └── wifi_hotspot.py
│       ├── ui/                          # Giao diện PyQt6, 2D/3D, Game, Sơ đồ mạch
│       │   ├── main_window.py
│       │   ├── theme.py
│       │   ├── optical_bench_2d.py
│       │   ├── optical_bench_3d.py
│       │   ├── teardown/                # Hệ thống tháo lắp 3D dạng module
│       │   │   ├── model_registry.py
│       │   │   ├── teardown_engine.py
│       │   │   ├── callout_overlay.py
│       │   │   └── teardown_controls.py
│       │   ├── pixel_game.py
│       │   ├── chat_panel.py
│       │   ├── aes_visualizer.py
│       │   ├── quantum_cards.py
│       │   ├── help_coach.py
│       │   ├── calibration_wizard.py
│       │   ├── firmware_dialog.py
│       │   ├── circuit_schematics.py
│       │   ├── circuit_viewer.py
│       │   ├── pixel_sprites.py
│       │   ├── click_guard.py
│       │   └── ux_tour.py
│       └── assets/                      # Model 3D JSON, config teardown, sprite, SFX
├── firmware/                            # Nguồn sự thật duy nhất cho ESP32-C3 v2.0
│   ├── firmware_manifest.json
│   ├── hermex_alice_esp32c3/
│   └── hermex_bob_esp32c3/
├── hardware/                            # Bản vẽ cơ khí & điện tử
│   ├── cad/                             # FreeCAD .FCStd + ảnh sơ đồ hàn
│   ├── stl/                             # 11 chi tiết in 3D STL
│   └── schematics/                      # Sơ đồ SVG tham khảo
├── experiments/                         # Kịch bản thực nghiệm TN0-TN5 & vẽ đồ thị
├── data/                                # Dữ liệu CSV/JSON thu từ phần cứng thật
├── scripts/                             # Công cụ dev (export_3d_model.py, test_board_bench.py)
├── tests/                               # Bộ kiểm thử tự động (`tests/test_hermex.py`)
├── web/                                 # Web thuyết trình & WebGL 3D (GitHub Pages)
├── logs/                                # Nhật ký runtime (.gitkeep)
└── legacy/                              # Mã nguồn đời trước lưu trữ tham khảo
    ├── cli_src/
    ├── esp32/
    ├── pyqt6/
    ├── qthread/
    ├── tcp/
    ├── tests/
    ├── config.py
    └── config_local.example.py
```

## 4. Phần cứng & Firmware v2.0 (Zero-Heap)

- **Trạm phát (Alice - Hộp DT-7009C #1 - Adapter 5V 2A)**: ESP32-C3 Super Mini điều khiển Servo `MG996R` (`GPIO 4`) xoay phim phân cực 4 góc (`0°`, `90°`, `45°`, `135°`) và điều khiển Laser đỏ `MXD1230` (650 nm, 5 mW) qua transistor NPN `2N2222` (`E-B-C`) + trở `R1 10Ω` tại `GPIO 3` (PWM LEDC `2500 Hz`, 8-bit `0-255`).
- **Trạm thu (Bob - Hộp DT-7009C #2 - Adapter 5V 1A + tụ 2000µF)**: ESP32-C3 xoay Servo `MG996R` (`GPIO 4`, bước mềm `4°/20 ms`) chọn cơ sở `+` (`0°`) hoặc `×` (`45°`) và đọc module `LM393` (`AO` -> `GPIO 1`, ADC 12-bit, `ADC_11db`).
- **Serial `115200` baud**: Giữ nguyên lệnh v1 (`<angle>`, `L:<pwm>`, `LON`, `LOFF`, `<angle>,<wait_ms>`, `R`) và bổ sung lệnh chẩn đoán/an toàn v2 (`VER`, `PING`, `STAT`, `STOP`, `DETACH`, `BL:0/1`, `TEST`, `WD:<sec>`, `RS`). Có Watchdog (`esp_task_wdt`) và chống tràn buffer (`F_RX_OVF`).

## 5. Cài đặt & Sử dụng

Yêu cầu **Python 3.11 - 3.14**.

```bash
git clone https://github.com/epic-qhqn/hermex.git
cd hermex
py -3.14 -m pip install -r requirements.txt
```

### Chạy ứng dụng

```bash
# Mở nhanh trên Windows
run.bat

# Hoặc chạy trực tiếp theo vai trò
py -3.14 main.py --role alice
py -3.14 main.py --role bob

# Hoặc chạy dưới dạng Python module
py -3.14 -m hermex --role alice
```

### Kiểm thử tự động

```bash
py -3.14 tests/test_hermex.py
```

Bộ kiểm thử gồm **16 bài test tích hợp** bao phủ: toàn vẹn model 3D & 0 va chạm 4 mm, mô phỏng 5 kịch bản Malus, kết nối LAN 2 trạm TCP/UDP, xác thực PIN + HMAC-SHA256, hiệu chuẩn thích nghi 3 môi trường, kiểm tra 0 dấu gạch dài, an toàn Firmware v2.0 và kiểm tra Responsive trên 4 tỷ lệ màn hình (`1024×768`, `1280×720`, `1366×768`, `1920×1080`).

### Thí nghiệm TN0-TN5 & Kiểm tra mạch rời

```bash
py -3.14 scripts/test_board_bench.py --role alice --selftest
py -3.14 experiments/run_experiments.py --task check
py -3.14 experiments/run_experiments.py --task tn1 --repeats 3
py -3.14 experiments/analyze_and_plot.py
```

## 6. Trang web thuyết trình & WebGL 3D

Thư mục `web/` chứa trang thuyết trình dạng slide HTML/CSS/JS thuần và mô hình WebGL 3D (`web/mo-hinh-3d.html`). Mỗi lần đẩy lên `main` có thay đổi trong `web/`, GitHub Actions tự triển khai lên GitHub Pages.

## 7. Nhóm thực hiện & Giấy phép

Dự án được thực hiện bởi **Bảo Châu** và **Anh Khoa** (Trường THPT Quốc Học Quy Nhơn) cho cuộc thi Khoa học Kỹ thuật.
Phát hành theo giấy phép **MIT** (xem [LICENSE](LICENSE)).

---

<h2 id="english">English</h2>

## 1. Overview

**HERMEX** (**Studio v7**) is a low-cost desktop opto-electronic demonstrator (< 1,000,000 VND BOM) of the **BB84** Quantum Key Distribution protocol using real polarized laser light, built for STEM education and short-range LAN security experiments across two computers.

> **Scientific honesty:** HERMEX simulates BB84 with a **classical 650 nm laser, polarizer films, and an LDR sensor** rather than a single-photon quantum source.

## 2. Key Features

- **Adaptive 2D Calibration (`calib_2d.json`)**: Hard-coded thresholds remain hidden at launch until `ADC_dark` and the four angle pairs (`0°/90°/45°/135°`) are measured to compute room-specific `(t_q, t_l, t_block, optimal_wait_ms)`.
- **3-State Detection via `QBER` + Brightness `L`**:
  - **Green**: Safe channel -> Parity reconciliation -> Toeplitz privacy amplification -> SHA-256 -> AES-256-GCM.
  - **Yellow**: Opaque obstacle blocking the beam (not misclassified as Eve).
  - **Red**: Polarization anomaly (catches the `22.5°` blind spot where `QBER` is low but `L < t_l`).
- **Closed-Loop Cryptography & LAN Security**: Sifting, sample check, Parity correction, Toeplitz amplification, SHA-256 hashing, and AES-256-GCM messaging/file transfer with optional 6-digit PIN + `HMAC-SHA256` sequencing. Secret bits and keys never leave the local station over LAN.
- **2D Optical Bench & Modular 3D OpenGL Teardown**:
  - Single-pass VBO OpenGL viewer (32 mechanical parts, **zero collisions** with >= 4 mm clearance at 100% explode).
  - Single compact Vietnamese toolbar (`42px`): camera preset, subsystem focus (`Toàn bộ máy` + dynamic groups), 3 shell modes (`Vỏ kín` / `Mở vỏ` / `Xuyên thấu`), damped 4-layer explode slider with step hints, optional 3D-to-2D callouts, 360° turntable, Auto-Tour with instant user takeover, PNG snapshot export, and quick reset.
  - Double-click a part to isolate its subsystem; keyboard shortcuts: `Space`, `R`, `X`, `T`.
  - Silent `PerfTierGuard` auto-scales frame timing (`60 FPS` -> `30 FPS` -> `Lite`) for weak laptops.
- **STEM Suite**: 3-mode Pixel Art game, 4-chapter interactive intro story, 5-tab Mini-Lab, 3-stage AES-256-GCM visualizer, 4 datasheet-verified PyQt6 circuit schematics, 1-click WinRT Wi-Fi Hotspot, and built-in ESP32-C3 Firmware v2.0 flasher + USB driver manager.

## 3. Repository Layout

HERMEX follows an industry-standard **Python `src`-layout** monorepo separating active desktop code (`src/hermex/`), embedded firmware (`firmware/`), CAD/STL/schematics (`hardware/`), experiments (`experiments/`, `data/`), tooling (`scripts/`), automated tests (`tests/`), static WebGL site (`web/`), and archived generations (`legacy/`). See the full tree above.

## 4. Quick Start & Testing

Requires **Python 3.11 - 3.14**.

```bash
git clone https://github.com/epic-qhqn/hermex.git
cd hermex
py -3.14 -m pip install -r requirements.txt

# Launch Alice or Bob
py -3.14 main.py --role alice
py -3.14 main.py --role bob

# Run the 16-test integration suite
py -3.14 tests/test_hermex.py
```

## 5. Team & License

Built by **Bảo Châu** and **Anh Khoa** (Quoc Hoc Quy Nhon High School) for the Science & Engineering Fair. Released under the **MIT License** ([LICENSE](LICENSE)).
