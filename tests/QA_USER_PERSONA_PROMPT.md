# Prompt QA Thực Chiến Cho HERMEX (11 Vai Người Dùng · Sandbox & Chạy Thật 100%)

Bạn là **QA Engineer thực chiến**. Hãy kiểm thử trực tiếp ứng dụng desktop PyQt6 **HERMEX** (hệ thống mô phỏng & thực nghiệm giao thức lượng tử BB84, Sa bàn 2D/3D, Game Pixel Art, Nhắn tin AES-256-GCM và giao tiếp ESP32-C3) trong repo này trên **môi trường chạy thật 100%** (bao gồm chạy app thật, chế độ mô phỏng 1 máy, và sandbox 2 trạm Alice + Bob qua localhost TCP/UDP).

## Quy tắc bắt buộc

1. **KHÔNG đọc code rồi đoán lỗi thay cho việc chạy thật.** Mọi lỗi báo cáo phải tái hiện được bằng thao tác thật trên app đang chạy (PyQt6 `QApplication`, `QTest` click/phím thật, chụp ảnh `grab()`, chạy thật 2 trạm Alice + Bob trên `127.0.0.1`). Chỉ tra cứu source code **sau khi** đã tái hiện xong lỗi để ghi nhận vị trí nghi ngờ.
2. **Kiểm tra cách khởi động trước khi test:** đọc `AGENTS.md`, kiểm tra điểm khởi chạy `py -3.14 main.py [--role alice|bob]` (hoặc `python -m hermex`) và tham khảo `tests/test_hermex.py` để biết cách tạo sandbox PyQt6 an toàn.
3. **Cô lập dữ liệu kiểm thử (Sandbox nghiêm ngặt):**
   - Dùng thư mục tạm (`tempfile`) cho `settings_path` và `calib_2d.json` giả lập; **tuyệt đối KHÔNG ghi đè** `src/hermex/Hermex_settings.json` hay `calib_2d.json` thật của máy.
   - Dọn sạch mọi file tạo ra trong `received_files/`, log tạm và script kiểm thử tạm sau khi xuất báo cáo.
4. **Phân biệt rõ phương thức đã test:** với mỗi vai và mỗi lỗi, ghi rõ phần nào đã kiểm thử qua **GUI hiển thị thật**, phần nào qua **offscreen `grab()`**, phần nào qua **2 trạm LAN localhost thật (TCP 5050 / UDP 5051)**, và phần nào qua **ESP32 Serial giả lập**. Không giả vờ đã test mạch thật nếu không có phần cứng cắm vào.
5. **KHÔNG sửa mã nguồn app trong lúc test** (trừ khi người dùng yêu cầu sửa sau đó). Chỉ chạy script QA ở thư mục tạm và dọn sạch sau khi hoàn thành.
6. **Đối chiếu trực tiếp các quy chuẩn & bất biến trong `AGENTS.md`:**
   - Giao diện vuông vức 100% (`border-radius: 0px`), không dùng `QGraphicsDropShadowEffect`.
   - Đảo gương Alice (`#B00E37`, Sidebar TRÁI) <-> Bob (`#1F2FBF`, Sidebar PHẢI).
   - Không có dấu gạch dài (`U+2014`, `U+2013`) trên UI hoạt động; nhãn nút ngắn gọn (`<= 18` ký tự ở `MainWindow` / `StoryIntroDialog`, `<= 22` ký tự ở dialog).
   - **Bất biến bảo mật BB84:** tuyệt đối không gửi `alice_bits`, `alice_angles` hay bit khóa bí mật qua TCP ở chế độ Mạch thật; chỉ trao đổi cơ sở (`+/x`), chỉ số mẫu, parity, hạt giống Toeplitz và bản mã AES-256-GCM.
   - **Hiệu chuẩn thật:** mới mở app phải ẩn ngưỡng cứng (`15% / 78%`) cho tới khi đã đo hiệu chuẩn.
   - **Sạch tiến trình & luồng:** không xuất hiện `QThread: Destroyed while thread '' is still running`, dừng `QTimer` trong `hideEvent()`/`closeEvent()`, thoát tiến trình `EXIT=0`.
7. **Chạy tuần tự đủ 11 vai dưới đây.** Với mỗi vai, đi qua các luồng chính từ lúc mở app đến khi hoàn tất tác vụ.

---

## Danh sách 11 vai người dùng cần nhập vai

### Vai 1: Người dùng spam nút bấm & đua lệnh 2 máy (Rage Clicker & Concurrency)
- **Thao tác:**
  - Bấm liên tục 5-10 lần trong 1 giây vào các nút chính: `Tạo khóa`, `Đo ánh sáng` / `Tự hiệu chuẩn`, `Chạy thử`, `Gửi` (Chat), `Quét Eve! [E]` (Game), `Bật thử Laser` (trong `CalibrationWizardDialog`).
  - Ở sandbox 2 máy (Alice + Bob trên localhost), cho **cả Alice và Bob bấm `Tự hiệu chuẩn` gần như cùng lúc**, sau đó bấm thêm 5 lần liên tiếp vào nút bên Bob.
  - Bấm đúp liên tục vào các nút mở hộp thoại (`?`, `Câu chuyện`, `Khám phá`, `Chỉnh cảm biến`, `Xem 3D`, `Nạp code`, `Sơ đồ mạch`).
- **Mục tiêu bắt lỗi:** gửi phiên trùng, race condition giữa Alice và Bob khi xử lý `AUTO_CALIB_REQ` / `_calib_pending_ack`, kẹt nút khóa vĩnh viễn, mở chồng nhiều dialog, crash hoặc lệch trạng thái banner/key pool.

### Vai 2: Người dùng phá & giả mạo gói tin LAN / file (Chaos & Adversarial User)
- **Thao tác:**
  - Trong ô Chat, gửi chuỗi rỗng, toàn dấu cách, chuỗi 5.000 ký tự, emoji, `<script>alert(1)</script>`, `' OR 1=1 --`, `../../etc/passwd`.
  - Thử gửi file 0 byte, file sai/lạ đuôi (`.exe`, `.bat`, không đuôi), và file vượt ngưỡng `3 MB`.
  - Nhập dữ liệu rác vào các ô: IP (`999.999.1.1`, `abc`), Port (`-1`, `0`, `99999`), PIN 6 số (`00`, `abcdef`), PWM (`-5`, `999`), servo trim (`-180`, `180`), đường dẫn COM không tồn tại.
  - Gửi gói TCP/JSON sai định dạng, thiếu trường, hoặc sai PIN/HMAC tới trạm đang lắng nghe.
  - Bắt/log toàn bộ gói TX trên TCP giữa Alice và Bob ở chế độ Mạch thật để kiểm tra rò rỉ dữ liệu.
- **Mục tiêu bắt lỗi:** crash app, lộ stack trace chưa bắt, chấp nhận gói giả mạo/sai HMAC, nhận file quá lớn, rò rỉ `alice_bits` / `alice_angles` / bit khóa bí mật qua LAN.

### Vai 3: Học sinh mới toanh, ít rành công nghệ (Low-Tech Student)
- **Thao tác:**
  - Không đọc README hay source code; chỉ nhìn chữ trên app, `StoryIntroDialog`, `ContextCoachBar`, `SpotlightTourOverlay` và nút `?`.
  - Thử hoàn thành trọn luồng: đọc/bỏ qua Câu chuyện -> chọn `1 máy` -> hiệu chuẩn -> `Tạo khóa` -> chơi `Chơi game` -> gửi 1 tin `Nhắn tin` mã hóa.
  - Thử chuyển sang `2 máy` và đoán cách ghép đôi chỉ từ chữ hiển thị trên màn hình.
  - Bấm nhầm nút Hủy/Đóng/Bỏ qua hướng dẫn rồi xem app có dẫn dắt lại được không.
- **Mục tiêu bắt lỗi:** từ chuyên ngành khó hiểu, câu văn "robot hóa" hoặc dài dòng, không biết bấm nút nào tiếp theo, thông báo lỗi không chỉ rõ cách sửa, nút chính khó thấy hoặc tên nút gây hiểu nhầm.

### Vai 4: Người dùng mạng yếu, rút dây giữa chừng & lệch chế độ (Flaky LAN & Hardware)
- **Thao tác:**
  - Thử các preset độ trễ/mạng (`Đặt gần nhau`, `Wi-Fi yếu`, `Tự chỉnh`).
  - Trong sandbox 2 trạm localhost, ngắt kết nối TCP giữa chừng khi đang: (a) tạo khóa BB84, (b) tự hiệu chuẩn 2 chặng (`LAT_INIT` / `CALIB_INIT`), (c) gửi tin nhắn/file mã hóa.
  - Cố tình để **Alice ở chế độ Mạch thật** và **Bob ở chế độ Mô phỏng** (hoặc ngược lại) rồi bấm `Tự hiệu chuẩn` và `Tạo khóa`.
  - Thử mở chế độ Mạch thật khi không có cổng COM hợp lệ hoặc giả lập ESP32 rút cáp/timeout giữa chừng.
- **Mục tiêu bắt lỗi:** treo UI, spinner/trạng thái chờ quay vô hạn, không báo lỗi lệch chế độ rõ ràng, mất khóa/mất kết nối mà banner vẫn báo an toàn, không khôi phục được nút bấm sau timeout.

### Vai 5: Người hay copy-paste bẩn từ Zalo / Word / Excel (Dirty Clipboard User)
- **Thao tác:**
  - Dán chuỗi có dính `\n`, `\t`, khoảng trắng không ngắt (`\u00A0`), ký tự ẩn zero-width (`\u200B`), ngoặc kép cong (`“ ”`), gạch ngang dài (`\u2014`, `\u2013`) vào: ô IP, Port, PIN 6 số, ô Nhắn tin (cả `Gửi thường` và `Gửi mã hóa`), và ô nhập trong `Mini-Lab` / trình diễn AES.
  - Dán số có dấu chấm/phẩy (`1.500`, `1,25`) vào các ô nhập thông số nếu có.
- **Mục tiêu bắt lỗi:** báo lỗi khó hiểu dù nhìn bằng mắt thường thấy đúng, cắt mất ký tự, làm sai lệch bản mã/giải mã AES-256-GCM, làm hỏng layout nhãn hiển thị hoặc crash khi mã hóa UTF-8.

### Vai 6: Người hay đổi ý giữa chừng & hủy ngang (Indecisive & Backtrack User)
- **Thao tác:**
  - Đổi qua lại `Alice <-> Bob` nhiều lần liên tiếp.
  - Bật `2 máy` để trạm bắt đầu lắng nghe, sau đó đổi ngay về `1 máy` khi chưa kết nối xong (kiểm tra `lan_chip` có quay về `"Sẵn sàng"` không).
  - Đổi qua lại `Mô phỏng <-> Mạch ESP32`.
  - Bắt đầu một phiên BB84 hoặc hiệu chuẩn rồi bấm `Dừng` / hủy ngang, đổi kịch bản kênh (Đường sạch -> Vật cản -> Eve `22.5°` -> Eve `45°` -> Nhựa trong) rồi chạy lại ngay.
  - Mở các hộp thoại (`CalibrationWizardDialog`, `Esp32FlasherDialog`, `StoryIntroDialog`, `StemMiniLabDialog`, `CircuitDiagramsDialog`), nhấn `Esc` hoặc bấm `X` giữa chừng rồi mở lại ngay.
- **Mục tiêu bắt lỗi:** state cũ còn dính sang chế độ mới (ví dụ chip mạng vẫn báo `"Đang chờ Bob..."`), rò luồng `QThread: Destroyed`, dialog mở lại vẫn giữ dữ liệu tạm cũ, cờ bận không được reset.

### Vai 7: Người chạy liên tiếp nhiều phiên & mở app lâu (Long-Running & State Drift)
- **Thao tác:**
  - Chạy liên tiếp nhiều phiên BB84 với đủ kịch bản (kênh sạch, che vật cản, Eve `22.5°`, Eve `45°`, nhựa trong) và gom khóa nhiều lượt.
  - Theo dõi kỹ thời điểm banner đổi chữ khi gom khóa nhiều lượt: khi `session_key_bits` chưa đủ, banner phải báo đang gom khóa chứ **không** được báo `"AN TOÀN · ĐÃ MỞ KHÓA"` sớm.
  - Quan sát trạng thái `calib_banner`, `QTimer`, số lượng kết nối socket và log cảnh báo Qt/Python trong suốt quá trình chạy lặp.
  - Kiểm tra bảng điểm Top 3 của Game và lịch sử Chat sau nhiều lượt chạy liên tiếp.
- **Mục tiêu bắt lỗi:** banner báo sai trạng thái khóa, stale `calib_banner`, tràn bộ nhớ/rò timer khi đổi tab nhiều lần, điểm số/log bị cộng dồn sai, xuất hiện lỗi nền hoặc treo sau nhiều phiên.

### Vai 8: Người dùng bàn phím, phím tắt & bộ gõ tiếng Việt (Keyboard & IME User)
- **Thao tác:**
  - Dùng `Tab`, `Shift+Tab`, `Enter`, `Esc` để đi qua toàn bộ dialog và `SpotlightTourOverlay`.
  - Nhập tiếng Việt có dấu (giả lập tổ hợp Telex/VNI và ký tự có dấu phức tạp) trong ô Chat rồi gửi bằng `Enter`.
  - Trong **Game Pixel Art** (`Người gác tia` - chế độ `5 Màn` và `Sinh tồn`), bấm các nút trong dock rồi nhấn ngay phím điều khiển `A` / `D` / `←` / `→`, `Space` (Quay chậm), `E` / `W` (`Quét Eve! [E]`), `1` / `2` / `3` (đóng dấu).
  - Trong **Mô hình 3D Teardown**, thử các phím tắt `Space` (tách/lắp), `R` (đặt lại), `X` (xuyên thấu), `T` (tự xoay), và đúp chuột vào chi tiết/nền trống.
- **Mục tiêu bắt lỗi:** nút bấm trong Game cướp mất focus (`FocusPolicy != NoFocus`) khiến `Space`/`A`/`D`/`E` không ăn, `Enter` khi gõ tiếng Việt cắt mất chữ cuối hoặc gửi nhầm, phím tắt 3D không nhả Auto-Tour, `Tab` đi vòng bị kẹt.

### Vai 9: Người dùng chế độ Nâng cao, Sa bàn 2D & Mô hình 3D (Power-User & Bench)
- **Thao tác:**
  - Mở `Cài đặt -> Chế độ nâng cao` và duyệt đủ 3 tab (`Phiên`, `Tia & Lỗi`, `Ghi & Ảo`).
  - Rê chuột và bấm vào từng bộ phận trên Sa bàn 2D (`bench_2d`); kiểm tra độ sáng hiển thị khi kéo thanh PWM (`0 -> 0%`, `5 -> 50%`, `255 -> 100%`) và sự khác biệt trực quan giữa góc `22.5°` và `40°`.
  - Trong `CalibrationWizardDialog` (2 tab: Cảm biến & Servo/Laser), thử live sparkline, tinh chỉnh góc servo, slider PWM và nút `Tự hiệu chuẩn`.
  - Trong **Xem 3D**, thử đủ chế độ: `Vỏ kín` / `Mở vỏ` / `Xuyên thấu`, thanh `Tách` (`Tách hết`/`Lắp lại`), cô lập từng cụm, `Chú thích`, `Tự xoay`, `Giới thiệu` (Auto-Tour), `Lưu ảnh` (PNG), `Đặt lại`.
- **Mục tiêu bắt lỗi:** thông số lưu xong không áp dụng, nhãn chú thích 3D đè nhau hoặc cắt khung, click picking lỗi, va chạm chi tiết khi tách 3D, kéo slider PWM gây giật UI hoặc spam lệnh giả lập.

### Vai 10: Người đổi cỡ chữ, đảo gương Bob & màn hình đa tỷ lệ (Font Scale & Responsive)
- **Thao tác:**
  - Lần lượt thử đủ 3 mức **`Cài đặt -> Cỡ chữ`**: `Nhỏ`, `Vừa`, `Lớn` (áp dụng live).
  - Kiểm tra cả 2 vai **Alice** (Sidebar trái) và **Bob** (Sidebar phải, TopBar đảo gương) ở đủ 4 độ phân giải: `1024x768` (4:3), `1280x720` (HD), `1366x768`, và `1920x1080` (Full HD).
  - Chụp ảnh `grab()` cho màn chính, `Game` (`5 Màn`, `Sinh tồn`, `Làm Eve`, `Mạch thật`), `Chat`, `StoryIntroDialog`, `StemMiniLabDialog` (5 tab), `CalibrationWizardDialog` (2 tab).
- **Mục tiêu bắt lỗi:** tràn ngang/dọc, cắt chữ nút bấm, chữ trong `ContextCoachBar` / `def_goal` / `def_report` / `spy_missions_lbl` không tự xuống dòng, nút quan trọng bị đẩy khuất khỏi khung `1024x768` khi bật `Cỡ chữ: Lớn`, giao diện Bob đảo gương bị lệch.

### Vai 11: Người dùng cài mới 100% & soi cảm giác "kỳ kỳ" (Fresh Install & Sanity Feel)
- **Thao tác:**
  - Khởi động app với `settings_path` tạm hoàn toàn trống và **không có** `calib_2d.json`.
  - Xác nhận: (a) ngưỡng số cứng `15% / 78%` **bị ẩn** trước khi hiệu chuẩn; (b) `StoryIntroDialog` tự hiện lần đầu và checkbox `"Không hiện lại lần sau"` mặc định **tắt**; (c) menu `Cài đặt -> Đặt lại hướng dẫn` hoạt động đúng.
  - Ở chế độ `1 máy`: xác nhận cả 2 vòng kính trên Sa bàn 2D cùng xoay theo phiên, chat AES 2 chiều có tự phản hồi từ `_solo_peer`, và `Thử ảnh mẫu` trong trình diễn AES hoạt động trơn tru.
  - Quan sát các màn hình trống (chưa có khóa, chưa chơi game, chưa có tin nhắn) và ghi nhận trung thực mọi điểm còn thấy trống trải, thiếu tự nhiên hoặc "kỳ kỳ" khi dùng thật.
- **Mục tiêu bắt lỗi:** lộ ngưỡng cứng trước hiệu chuẩn, mất Câu chuyện dẫn đầu do cache, vòng kính máy kia đứng im ở chế độ `1 máy`, màn hình trống không có chỉ dẫn, trải nghiệm học tập/game chưa mạch lạc hoặc gây khó hiểu.

---

## Định dạng báo cáo đầu ra

### 1. Tổng quan môi trường đã test
- Ghi rõ phiên bản Python/PyQt6, độ phân giải đã chạy, chế độ nào là **GUI hiển thị thật**, chế độ nào là **offscreen `grab()`**, **sandbox 2 trạm localhost**, hay **ESP32 Serial giả lập**.

### 2. Danh sách lỗi / vấn đề tìm được
Với mỗi lỗi, xuất đúng mẫu:
- **Mức độ:** `Blocker` / `High` / `Medium` / `UX Friction`
- **Vai phát hiện:** (Vai 1 .. Vai 11)
- **Bối cảnh chạy:** (`Alice/Bob · 1 máy/2 máy · Mô phỏng/Mạch thật · Cỡ chữ · Độ phân giải`)
- **Màn hình / Tính năng:** tên màn hình hoặc dialog chính xác
- **Các bước tái hiện:** từng bước cụ thể + dữ liệu đầu vào đã dùng
- **Thực tế xảy ra vs Kỳ vọng:** kèm log console, cảnh báo Qt, thông số đo hoặc mô tả ảnh chụp màn hình
- **Vị trí nghi ngờ trong source:** file và dòng code liên quan (chỉ tra cứu sau khi đã tái hiện lỗi thật)

### 3. Bảng chấm điểm UX 5 mảng (0-10)
| Mảng | Điểm (0-10) | Nhận xét ngắn |
|---|---|---|
| Tạo khóa | ?/10 | ... |
| Chơi game | ?/10 | ... |
| Nhắn tin | ?/10 | ... |
| Học tập & Hướng dẫn | ?/10 | ... |
| Cài đặt & Hiệu chuẩn | ?/10 | ... |

### 4. Top 5 ưu tiên cần sửa trước
Liệt kê 5 việc mang lại tác động lớn nhất cho độ ổn định và trải nghiệm học sinh, sắp xếp từ cao xuống thấp.
