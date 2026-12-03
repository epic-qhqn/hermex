/*
  hermex_bob_esp32c3.ino
  ==========================
  Nap cho ESP32-C3 Super Mini gan voi MAY SON (Bob - tram nhan) trong
  du an KHKT Hermex.

  Khac voi ban truoc (chi doc LDR dinh ky, khong co Servo), board nay
  gio dam nhan CA HAI nhiem vu: xoay Servo (dai dien cho kinh phan
  tich/basis do cua Bob) VA doc cam bien LDR ngay sau khi xoay xong -
  vi ve mat vat ly, ket qua do sang chi co y nghia SAU KHI kinh phan
  tich da o dung goc.

  Luong hoat dong khi nhan lenh tu may tinh:
    1. Lenh cu "<goc>\n" (vi du "90\n"): xoay Servo (0..180 do), cho mac
       dinh 200ms, doc LDR va gui "LDR:<gia_tri>\n" (tuong thich nguoc 100%).
    2. Lenh mo rong "<goc>,<wait_ms>\n" (vi du "90,50\n"): xoay Servo,
       cho dung `wait_ms` (0..5000ms), doc LDR va gui "LDR:<gia_tri>\n"
       (dung cho TN2 do thoi gian on dinh LDR).
    3. Lenh doc nhanh "R\n": khong xoay Servo, khong cho 200ms, doc ngay
       gia tri LDR hien tai va gui "LDR:<gia_tri>\n" (lay trung vi nhanh).

  Board nay KHONG tu dong gui LDR dinh ky nhu ban truoc - chi gui
  DUNG 1 lan sau moi lenh goc nhan duoc, dong vai tro vua la xac nhan
  da xoay xong vua la ket qua do.

  Board: ESP32-C3 Super Mini

  Ket noi phan cung:
    - Servo, day tin hieu (thuong mau vang/cam) -> GPIO4
    - Servo, day nguon (do)                      -> 5V (hoac 3V3 tuy loai servo)
    - Servo, day mass (nau/den)                  -> GND
    - LDR (mach chia ap voltage divider voi 1 dien tro co dinh, vi du 10k):
        3V3 -> mot dau LDR -> diem giua (GPIO1) -> dien tro 10k -> GND

  Luu y ve chan: GPIO4 va GPIO1 deu KHONG phai chan strapping cua
  ESP32-C3 (cac chan strapping can tranh la GPIO2/8/9), an toan de
  dung cho Servo va ADC.

  Cau hinh trong Arduino IDE (menu Tools) - BAT BUOC voi board C3
  Super Mini, khac voi ESP32 DevKit thuong:
    - Board: "ESP32C3 Dev Module"
    - USB CDC On Boot: "Enabled"
      (board nay dung cong USB gan lien ngay tren chip, KHONG co IC
      chuyen doi USB-Serial rieng nhu CH340/CP2102. Neu de "Disabled",
      Serial Monitor tren may tinh se KHONG nhan duoc gi ca, du code
      van bien dich va chay dung.)

  Thu vien can cai (Arduino IDE > Tools > Manage Libraries): "ESP32Servo".
*/

#include <ESP32Servo.h>

// ============================================================
// 1. CAU HINH CHAN
// ============================================================
const int SERVO_PIN = 4;   // GPIO4 - tin hieu PWM dieu khien Servo (kinh phan tich)
const int LDR_PIN = 1;      // GPIO1 - kenh ADC1_CH1, doc gia tri sang tu LDR

// ============================================================
// 2. THOI GIAN CHO ON DINH SAU KHI XOAY SERVO
// ============================================================
const unsigned long SETTLE_DELAY_MS = 200;
const unsigned long MAX_WAIT_MS = 5000;

// ============================================================
// 3. GOC HOP LE - ho tro toan dai 0..180 do (giu tuong thich 0/45/90/135)
// ============================================================
const int MIN_ANGLE = 0;
const int MAX_ANGLE = 180;

Servo myServo;
String inputBuffer = "";   // gom ky tu Serial cho den khi gap '\n'

// ============================================================
// 4. KIEM TRA GOC CO HOP LE KHONG (0..180)
// ============================================================
bool isValidAngle(int angle) {
  return (angle >= MIN_ANGLE && angle <= MAX_ANGLE);
}

// ============================================================
// 5. KIEM TRA CHUOI CO PHAI TOAN CHU SO KHONG
//    (String::toInt() tra ve 0 ca khi chuoi khong phai so hop le,
//    nen can kiem tra rieng de phan biet "0" that voi du lieu rac).
// ============================================================
bool isNumericString(const String &s) {
  if (s.length() == 0) return false;
  for (unsigned int i = 0; i < s.length(); i++) {
    if (!isDigit(s.charAt(i))) return false;
  }
  return true;
}

// ============================================================
// 6. XU LY 1 LENH DA NHAN TRON VEN
//    - "R"              -> doc nhanh LDR khong xoay/khong delay
//    - "<goc>"          -> xoay Servo -> cho 200ms -> doc LDR
//    - "<goc>,<wait_ms>"-> xoay Servo -> cho wait_ms -> doc LDR
// ============================================================
void handleAngleCommand(String line) {
  line.trim();

  // Lenh doc nhanh ADC phuc vu lay trung vi nhieu mau
  if (line.equalsIgnoreCase("R")) {
    int ldrValue = analogRead(LDR_PIN);
    Serial.print("LDR:");
    Serial.println(ldrValue);
    return;
  }

  int comma = line.indexOf(',');
  int angle = 0;
  unsigned long waitMs = SETTLE_DELAY_MS;

  if (comma == -1) {
    if (!isNumericString(line)) {
      Serial.print("ERR:NOT_A_NUMBER:");
      Serial.println(line);
      return;
    }
    if (line.length() > 4) {
      Serial.print("ERR:INVALID_ANGLE:");
      Serial.println(line);
      return;
    }
    angle = line.toInt();
  } else {
    String anglePart = line.substring(0, comma);
    String waitPart = line.substring(comma + 1);
    anglePart.trim();
    waitPart.trim();

    if (!isNumericString(anglePart) || !isNumericString(waitPart)) {
      Serial.print("ERR:NOT_A_NUMBER:");
      Serial.println(line);
      return;
    }
    if (anglePart.length() > 4) {
      Serial.print("ERR:INVALID_ANGLE:");
      Serial.println(anglePart);
      return;
    }
    angle = anglePart.toInt();

    long parsedWait = waitPart.toInt();
    if (waitPart.length() > 5 || parsedWait < 0 || (unsigned long)parsedWait > MAX_WAIT_MS) {
      Serial.print("ERR:INVALID_WAIT:");
      Serial.println(waitPart);
      return;
    }
    waitMs = (unsigned long)parsedWait;
  }

  if (!isValidAngle(angle)) {
    Serial.print("ERR:INVALID_ANGLE:");
    Serial.println(angle);
    return;
  }

  myServo.write(angle);

  // Cho dung thoi gian on dinh yeu cau (mac dinh 200ms voi lenh "<goc>")
  if (waitMs > 0) {
    delay(waitMs);
  }

  int ldrValue = analogRead(LDR_PIN);
  Serial.print("LDR:");
  Serial.println(ldrValue);
}

// ============================================================
// 7. DOC SERIAL KHONG CHAN (non-blocking) - gom ky tu cho den '\n'
// ============================================================
void readSerialCommands() {
  while (Serial.available() > 0) {
    char c = Serial.read();

    if (c == '\n') {
      if (inputBuffer.length() > 0) {
        handleAngleCommand(inputBuffer);
      }
      inputBuffer = "";  // xoa bo dem ngay sau khi xu ly, du lenh hop le hay loi
    } else if (c != '\r') {
      inputBuffer += c;

      if (inputBuffer.length() > 32) {
        inputBuffer = "";  // chong tran buffer neu nhan phai du lieu rac khong co '\n'
      }
    }
  }
}

// ============================================================
// SETUP / LOOP
// ============================================================
void setup() {
  Serial.begin(115200);
  analogReadResolution(12);  // ESP32-C3: ADC 12-bit -> gia tri doc duoc trong khoang 0-4095

  myServo.attach(SERVO_PIN);
  myServo.write(0);  // vi tri mac dinh khi vua khoi dong

  inputBuffer.reserve(32);
}

void loop() {
  readSerialCommands();
}
