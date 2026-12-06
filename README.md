<div align="center">

# HERMEX

**Quantum Key Distribution demo model based on the BB84 protocol.**  
*Sa bàn trình diễn phân phối khóa lượng tử theo giao thức BB84.*

![Python](https://img.shields.io/badge/Python-3776AB?style=for-the-badge&logo=python&logoColor=white)
![PyQt6](https://img.shields.io/badge/PyQt6-41CD52?style=for-the-badge&logo=qt&logoColor=white)
![OpenCV](https://img.shields.io/badge/OpenCV-5C3EE8?style=for-the-badge&logo=opencv&logoColor=white)
![ESP32](https://img.shields.io/badge/ESP32--C3-E7352C?style=for-the-badge&logo=espressif&logoColor=white)

[Tiếng Việt](#tiếng-việt) • [English](#english)

</div>

---

<h2 id="tiếng-việt">Tiếng Việt</h2>

## Giới thiệu

**Hermex** là một sa bàn quy mô nhỏ dùng để trình diễn cách hệ thống Quantum Key Distribution hoạt động theo giao thức **BB84**. Thay vì mô phỏng thuần phần mềm, dự án dựng một đường truyền quang thật: chùm laser đi qua hai tấm phim phân cực, mỗi tấm được một servo MG996 xoay đến góc cần thiết, và cảm biến LDR ở phía nhận đo cường độ ánh sáng còn lại. Khóa thu được sau đó được dùng để mã hóa một tệp thật, nên toàn bộ chuỗi từ vật lý đến dữ liệu đều quan sát được trên hai trạm.

Dự án được thực hiện cho cuộc thi Khoa học Kỹ thuật.

## Nguyên lý hoạt động

Alice sinh ngẫu nhiên một chuỗi bit và một chuỗi basis. Với mỗi bit, Alice xoay phim phân cực đến một trong bốn góc: 0° và 90° thuộc basis thẳng, 45° và 135° thuộc basis chéo. Bob chọn ngẫu nhiên basis của mình, xoay phim phân cực của Bob về 0° hoặc 45°, rồi đọc giá trị LDR. Khi hai basis trùng nhau, định luật Malus cho kết quả rõ ràng (sáng hoặc tối), nên Bob suy ra được bit. Khi hai basis lệch nhau, kết quả chỉ là ngẫu nhiên.

Sau lượt truyền, hai trạm công khai so sánh basis (không so sánh giá trị bit) và chỉ giữ lại những vị trí trùng basis, bước này gọi là sifting. Một phần mẫu của khóa đã sift được công bố để tính QBER. Từ QBER và độ sáng trung bình, ứng dụng phân loại kênh thành ba trạng thái:

| Trạng thái | Ý nghĩa | Hành động |
| :--- | :--- | :--- |
| Xanh | Kênh an toàn, QBER ≤ 11% và độ sáng đạt ngưỡng | Tiếp tục tạo khóa |
| Vàng | Mất tín hiệu hoặc có vật cản đục | Dừng, kiểm tra đường truyền |
| Đỏ | Phân cực bất thường, nghi ngờ Eve | Hủy khóa |

Khi kênh an toàn, hai trạm chạy Parity check để sửa các bit lệch còn sót, băm khóa bằng SHA-256 thành khóa 32 byte, rồi Alice mã hóa tệp bằng AES-256-GCM (tên tệp được dùng làm dữ liệu xác thực đi kèm). Khóa không bao giờ đi qua mạng, chỉ có tệp đã mã hóa được gửi qua TCP trong mạng LAN. Bob dùng khóa của mình để giải mã, và nếu khóa hoặc gói tin bị sai lệch thì bước giải mã bị từ chối.

## Hai trạm trong hệ thống

Hệ thống chạy trên hai máy tính trong cùng mạng LAN. Mỗi máy nối với một board ESP32-C3 Super Mini qua cổng USB.

| Trạm | Vai trò | Nhiệm vụ |
| :--- | :---: | :--- |
| **Alice** | Gửi | Sinh bit và basis, điều khiển servo qua ESP32, thực hiện sifting, mã hóa tệp và gửi đi. Alice lắng nghe kết nối TCP. |
| **Bob** | Nhận | Kết nối đến địa chỉ IP LAN của Alice, đọc LDR qua ESP32, tính QBER, giải mã và hiển thị kết quả. |

## Tính năng chính

Ứng dụng PyQt6 gộp toàn bộ logic vào một tệp duy nhất là `Hermex_app.py`: BB84, sifting, QBER, Parity check, AES-256-GCM, giao tiếp serial với ESP32 và truyền tệp qua TCP. Serial và mạng chạy trên các luồng nền riêng nên giao diện luôn mượt. Ứng dụng tự quét cổng COM để nhận ra board nào là Alice, board nào là Bob, lọc bỏ các dòng nhiễu từ ESP32 mà không dừng chương trình, và lưu cấu hình riêng cho từng vai (IP, port, cổng COM, số bit, tệp) vào `hermex_settings.json`.

Ngoài giao diện, repo còn có bộ công cụ đo đạc thực nghiệm: hiệu chuẩn Malus 169 cặp góc, đo thời gian đáp ứng của LDR, chạy BB84 trên phần cứng ở nhiều điều kiện, rồi vẽ biểu đồ từ dữ liệu thu được.

## Bộ thí nghiệm TN0-TN5

`run_experiments.py` thu dữ liệu từ hai board cắm cùng một máy. Mỗi phiên được lưu vào thư mục riêng trong `data/` gồm `raw.csv`, `summary.csv` và `meta.json`.

| Bài | Nội dung |
| :--- | :--- |
| TN0 | Đo độ đồng đều của nguồn sáng |
| TN1 | Quét Malus với 13 × 13 = 169 cặp góc, sinh bảng hiệu chuẩn `calib_2d.json` |
| TN2 | Đo thời gian ổn định của LDR theo các mức chờ |
| TN3 | BB84 trên phần cứng khi không có Eve |
| TN4 | BB84 khi có vật cản hoặc Eve ở các góc 0°, 22.5°, 45°, 67.5°, 90° |
| TN5 | Kiểm tra mù, sau đó xác minh Parity, SHA-256 và AES-256-GCM khi kênh xanh |

Thư mục `data/` hiện có sáu phiên đo ngày 24/11/2026. `analyze_and_plot.py` đọc các phiên này và xuất biểu đồ 300 DPI vào thư mục `figures/`.

## Cấu trúc thư mục

```text
hermex/
├── Hermex_app.py                 # Ứng dụng chính, một tệp duy nhất (khuyên dùng)
├── run_experiments.py            # Thu dữ liệu thí nghiệm TN0-TN5
├── analyze_and_plot.py           # Phân tích dữ liệu và vẽ biểu đồ
├── calibrate_bob.py              # Hiệu chuẩn ngưỡng ánh sáng nền cho Bob
├── ldr_calibration.py            # Hàm hiệu chuẩn LDR dùng chung
├── config.py                     # Cấu hình mặc định cho bản CLI
├── config_local.example.py       # Mẫu cấu hình riêng cho từng máy
├── requirements.txt
├── run.bat                       # Chạy nhanh bản CLI trên Windows
├── hermex_arduino/               # Firmware ESP32-C3 hiện dùng
│   ├── hermex_alice_esp32c3/
│   └── hermex_bob_esp32c3/
├── ESP32/                        # Firmware đời cũ và mạch tạo sương
├── Hermex_Final_Print_STL/       # 11 chi tiết in 3D và tệp FreeCAD tổng
├── module/                       # Mô hình FreeCAD và sơ đồ hàn
├── data/                         # Dữ liệu đo từ phần cứng
├── web/                          # Trang thuyết trình dạng slide
├── test/                         # Kịch bản kiểm thử và thử nghiệm
├── PyQt6/                        # Bản giao diện đời trước, tách nhiều tệp
├── src/                          # Bản CLI và giao diện theo module
├── QThread/ , TCP/               # Mã worker và kiểm thử mạng đời đầu
├── logs/
└── LICENSE
```

## Phần cứng

Mỗi trạm dùng một ESP32-C3 Super Mini điều khiển một servo ở chân GPIO4. Trạm Bob có thêm LDR mắc phân áp vào chân GPIO1 (ADC 12-bit). Firmware biên dịch bằng Arduino IDE với board `ESP32C3 Dev Module`, bật `USB CDC On Boot` và cài thư viện `ESP32Servo`.

Giao thức serial chạy ở 115200 baud. Gửi `<góc>` đến Alice thì servo quay mượt đến góc đó rồi trả về `OK:<góc>`. Gửi `<góc>` hoặc `<góc>,<thời gian chờ ms>` đến Bob thì servo quay, đợi ổn định, rồi trả về `LDR:<giá trị>` (trung bình đã cắt biên của 16 mẫu). Lệnh `R` chỉ đọc LDR mà không xoay. Lệnh sai trả về dòng bắt đầu bằng `ERR:`.

Các chi tiết in 3D nằm trong `Hermex_Final_Print_STL/`, gồm bệ laser, trạm phân cực, vành xoay, bánh răng servo, kẹp phim, bệ đặt Eve, bệ LDR và kẹp dây. Sơ đồ hàn nằm trong `module/Hermex_so_do_han.jpg`.

## Cài đặt

Yêu cầu Python 3.11 đến 3.14.

```bash
git clone https://github.com/epic-qhqn/hermex.git
cd hermex
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
```

## Chạy ứng dụng

```bash
python Hermex_app.py
```

Hai máy cùng chạy lệnh trên và chọn vai trong giao diện. Có thể mở thẳng một vai bằng `--role alice` hoặc `--role bob`, hữu ích khi thử hai cửa sổ trên một máy.

Trên máy Alice, chọn cổng COM của ESP32 (hoặc để ứng dụng tự nhận diện), chọn tệp cần gửi rồi bắt đầu truyền tin. Alice nên được khởi động trước. Trên máy Bob, nhập địa chỉ IP LAN của máy Alice, chọn cổng COM và bắt đầu. Nếu chưa có `calib_2d.json`, hãy chạy TN1 trước để có bảng hiệu chuẩn.

## Chạy thí nghiệm

```bash
python run_experiments.py --task check
python run_experiments.py --task tn1 --repeats 3
python run_experiments.py --task tn4 --condition eve_22.5 --rounds 120
python analyze_and_plot.py
```

Bỏ `--task` để dùng menu tương tác. Các tham số `--alice-port` và `--bob-port` cho phép chỉ định cổng COM thủ công. Khi cần hiệu chuẩn ngưỡng ánh sáng nền cho Bob, chạy `python calibrate_bob.py`.

## Trang web thuyết trình

Thư mục `web/` chứa trang thuyết trình dạng slide bằng HTML, CSS và JavaScript thuần, kèm các bản demo tương tác (định luật Malus, vòng BB84, mã hóa XOR, QBER). Mỗi lần đẩy lên nhánh `main` có thay đổi trong `web/`, GitHub Actions tự triển khai lên GitHub Pages.

## Nhóm thực hiện

Dự án do Bảo Châu và Anh Khoa thực hiện cho kỳ thi Khoa học Kỹ thuật.

- Anh Khoa phụ trách cơ khí và điện tử: chế tạo sa bàn vật lý, đấu nối các board ESP32, lắp servo và cảm biến LDR.
- Bảo Châu phụ trách phần mềm và thuật toán: logic BB84, sifting, mã hóa, mạng và giao diện PyQt6.

Trường THPT Quốc Học Quy Nhơn.

## Giấy phép

Dự án phục vụ mục đích học tập và tham dự cuộc thi Khoa học Kỹ thuật, không nhằm mục đích thương mại. Phát hành theo giấy phép MIT, có thể điều chỉnh theo quy định riêng của cuộc thi.

---

<h2 id="english">English</h2>

## Introduction

**Hermex** is a small-scale model that demonstrates how a Quantum Key Distribution system works under the **BB84** protocol. Instead of a pure software simulation, the project builds a real optical link: a laser beam passes through two polarizer films, each rotated to the required angle by an MG996 servo, and an LDR on the receiving side measures the light that gets through. The resulting key then encrypts a real file, so the whole chain from physics to data can be observed across two stations.

The project was built for the Science and Engineering Fair.

## How it works

Alice generates a random bit string and a random basis string. For each bit she rotates her polarizer to one of four angles: 0° and 90° belong to the rectilinear basis, 45° and 135° to the diagonal basis. Bob picks his own random basis, rotates his polarizer to 0° or 45°, and reads the LDR. When the two bases match, Malus's law gives a clear result (bright or dark) and Bob recovers the bit. When they differ, the outcome is random.

After the transmission, the stations publicly compare bases (never bit values) and keep only the positions where they matched, a step called sifting. A random sample of the sifted key is revealed to compute the QBER. From the QBER and the mean brightness, the app classifies the channel into three states:

| State | Meaning | Action |
| :--- | :--- | :--- |
| Green | Safe channel, QBER ≤ 11% and brightness within range | Continue to key generation |
| Yellow | Signal lost or an opaque obstacle is present | Stop and check the optical path |
| Red | Abnormal polarization, Eve suspected | Discard the key |

On a green channel, the two stations run a Parity check to fix leftover mismatches, hash the key with SHA-256 into a 32-byte key, and Alice encrypts the file with AES-256-GCM (the file name is bound in as authenticated data). The key never crosses the network, only the ciphertext is sent over TCP on the LAN. Bob decrypts with his own key, and decryption is rejected if the key or the packet differs.

## The two stations

The system runs on two computers on the same LAN, each connected to an ESP32-C3 Super Mini over USB.

| Station | Role | Task |
| :--- | :---: | :--- |
| **Alice** | Sender | Generates bits and bases, drives the servo through the ESP32, performs sifting, encrypts the file and sends it. Alice listens for the TCP connection. |
| **Bob** | Receiver | Connects to Alice's LAN IP address, reads the LDR through the ESP32, computes the QBER, decrypts and displays the result. |

## Key features

The PyQt6 application keeps all logic in a single file, `Hermex_app.py`: BB84, sifting, QBER, Parity check, AES-256-GCM, serial communication with the ESP32 and file transfer over TCP. Serial and network work run on separate background threads so the interface stays smooth. The app auto-scans COM ports to tell which board is Alice and which is Bob, discards noisy lines from the ESP32 without stopping, and saves per-role settings (IP, port, COM port, bit count, file) in `hermex_settings.json`.

Beyond the GUI, the repository includes tooling for experimental work: a 169-pair Malus calibration, LDR response timing, hardware BB84 runs under different conditions, and plotting from the collected data.

## Experiment suite TN0-TN5

`run_experiments.py` collects data from two boards plugged into one computer. Each session is saved in its own folder under `data/` with `raw.csv`, `summary.csv` and `meta.json`.

| Test | Content |
| :--- | :--- |
| TN0 | Light source uniformity |
| TN1 | Malus sweep over 13 × 13 = 169 angle pairs, produces the `calib_2d.json` calibration table |
| TN2 | LDR settling time across several wait levels |
| TN3 | Hardware BB84 without Eve |
| TN4 | BB84 with an obstacle or Eve at 0°, 22.5°, 45°, 67.5° and 90° |
| TN5 | Blind test, then Parity, SHA-256 and AES-256-GCM verification on a green channel |

The `data/` folder currently holds six sessions recorded on 24 Nov 2026. `analyze_and_plot.py` reads them and writes 300 DPI charts to `figures/`.

## Directory structure

```text
hermex/
├── Hermex_app.py                 # Main application, single file (recommended)
├── run_experiments.py            # TN0-TN5 data collection
├── analyze_and_plot.py           # Data analysis and plotting
├── calibrate_bob.py              # Ambient light threshold calibration for Bob
├── ldr_calibration.py            # Shared LDR calibration helpers
├── config.py                     # Default configuration for the CLI version
├── config_local.example.py       # Per-machine configuration template
├── requirements.txt
├── run.bat                       # Quick launcher for the CLI version on Windows
├── hermex_arduino/               # Current ESP32-C3 firmware
│   ├── hermex_alice_esp32c3/
│   └── hermex_bob_esp32c3/
├── ESP32/                        # Older firmware and the mist circuit
├── Hermex_Final_Print_STL/       # 11 printable parts and the combined FreeCAD file
├── module/                       # FreeCAD model and soldering diagram
├── data/                         # Hardware measurement data
├── web/                          # Slide-style presentation site
├── test/                         # Test and trial scripts
├── PyQt6/                        # Earlier multi-file GUI version
├── src/                          # Modular CLI and GUI version
├── QThread/ , TCP/               # Early worker and network test code
├── logs/
└── LICENSE
```

## Hardware

Each station uses an ESP32-C3 Super Mini driving one servo on GPIO4. Bob's station adds an LDR in a voltage divider on GPIO1 (12-bit ADC). The firmware is built in the Arduino IDE with the `ESP32C3 Dev Module` board, `USB CDC On Boot` enabled, and the `ESP32Servo` library installed.

The serial protocol runs at 115200 baud. Sending `<angle>` to Alice turns the servo smoothly to that angle and returns `OK:<angle>`. Sending `<angle>` or `<angle>,<wait ms>` to Bob turns the servo, waits for it to settle, then returns `LDR:<value>` (a trimmed mean of 16 samples). The `R` command reads the LDR without moving. Invalid commands return a line starting with `ERR:`.

The 3D-printed parts live in `Hermex_Final_Print_STL/` and include the laser sled, polarizer stations, rotor rings, servo pinions, film clips, the Eve sled, the LDR sled and cable clips. The soldering diagram is `module/Hermex_so_do_han.jpg`.

## Installation

Requires Python 3.11 to 3.14.

```bash
git clone https://github.com/epic-qhqn/hermex.git
cd hermex
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
```

## Running the application

```bash
python Hermex_app.py
```

Both computers run the same command and pick their role in the interface. A role can also be opened directly with `--role alice` or `--role bob`, which is handy for testing two windows on one machine.

On Alice's machine, choose the ESP32 COM port (or let the app detect it), pick the file to send and start the transmission. Start Alice first. On Bob's machine, enter Alice's LAN IP address, choose the COM port and start. If `calib_2d.json` does not exist yet, run TN1 first to create the calibration table.

## Running experiments

```bash
python run_experiments.py --task check
python run_experiments.py --task tn1 --repeats 3
python run_experiments.py --task tn4 --condition eve_22.5 --rounds 120
python analyze_and_plot.py
```

Omit `--task` to use the interactive menu. `--alice-port` and `--bob-port` set COM ports manually. To calibrate Bob's ambient light threshold, run `python calibrate_bob.py`.

## Presentation website

The `web/` folder holds a slide-style presentation built with plain HTML, CSS and JavaScript, including interactive demos (Malus's law, a BB84 round, XOR encryption, QBER). Every push to `main` that changes `web/` is deployed to GitHub Pages by GitHub Actions.

## Team

The project was carried out by Bao Chau and Anh Khoa for the Science and Engineering Fair.

- Anh Khoa leads mechanics and electronics: building the physical model, wiring the ESP32 boards, mounting the servos and LDR sensors.
- Bao Chau leads software and algorithms: BB84 logic, sifting, encryption, networking and the PyQt6 interface.

Quoc Hoc Quy Nhon High School.

## License

This project was created for educational purposes and participation in the Science and Engineering Fair, not for commercial use. Released under the MIT license, subject to adjustment per the competition's own rules.
