/*
  hermex_alice_esp32c3.ino - HERMEX Alice Firmware v2.1.0 (ESP32-C3 Super Mini)
  Board: ESP32C3 Dev Module | USB CDC On Boot: Enabled | Lib: ESP32Servo
  Kien truc Zero-Heap, nen co 1 byte, 7 lop phong ve phan cung & chong shock nguon.

  Phan cung chot:
    - Adapter 5V 2A -> Jack J1 -> C1A 1000uF + C2A 104
    - Servo MG996R: GPIO4 (qua tro R2A 220 Ohm) -> LEDC Timer 0, 50 Hz, 550..2400 us
    - Laser MXD1230 (650nm, 5mW, DC 3-5V, <40mA) qua NPN S8050 (TO-92: E-B-C):
      GPIO3 -> R3 1k (R4 10k keo GND) -> Base (B, chan giua) Q1
      5V -> R1 10 Ohm -> Laser(+) | Laser(-) -> Collector (C, chan phai) Q1 | E (chan trai) -> GND
      -> LEDC Timer 1 (channel 2), 500 Hz, 8-bit (0..255) - mac dinh PWM=5/255

  Giao thuc Serial (115200 baud, tuong thich nguoc v1 100%):
    - "<0..180>\n"   -> xoay lien mach 6 deg/20ms (50 Hz, khong ngat da, BL:0 mac dinh) -> "OK:<goc>"
    - "LON\n"         -> soft-start Laser 255 -> "LASER:255"
    - "LOFF\n"        -> tat tuc thi Laser 0  -> "LASER:0"
    - "L:<0..255>\n"  -> PWM Laser 0..255     -> "LASER:<pwm>"
    - "VER\n"         -> "VER:ALICE,2.1.0"
    - "PING\n"        -> "PONG"
    - "STOP\n"        -> dung khan, tat Laser 0, nha Servo -> "STOPPED"
    - "DETACH\n"      -> nha Servo chu dong (keo GPIO4 LOW chong nguoc ap) -> "DETACHED"
    - "BL:<0|1>\n"    -> tat/bat chong ro banh rang 1 chieu -> "BL:<0|1>"
    - "WD:<0..600>\n" -> dat idle watchdog tu tat Laser (giay) -> "WD:<sec>"
    - "STAT\n"        -> xuat 1 dong chan doan (goc, PWM, nhiet, brownout, uptime)
    - "TEST\n"        -> bai tu kiem tra ban han an toan (Laser <= 5 + 4 goc BB84)
*/

#include <ESP32Servo.h>
#include <esp_system.h>
#include <esp_task_wdt.h>

static constexpr const char* FW_VERSION = "2.1.0";

// Chan & hang so phan cung (0 byte SRAM)
static constexpr uint8_t SERVO_PIN = 4;
static constexpr uint8_t LASER_PIN = 3;

static constexpr uint8_t MIN_ANGLE = 0;
static constexpr uint8_t MAX_ANGLE = 180;
static constexpr uint16_t SERVO_MIN_US = 550;
static constexpr uint16_t SERVO_MAX_US = 2400;
static constexpr uint8_t SERVO_STEP_DEG = 6;              // 300 deg/s, dong bo khung 50 Hz (vuot deadband)
static constexpr uint8_t SERVO_STEP_DELAY_MS = 20;        // 1 cap nhat / 1 chu ky PWM 50 Hz (khong giat)
static constexpr uint8_t SERVO_LARGE_DEG = 30;            // Goc <= 30 deg khong cong them settle
static constexpr uint8_t SERVO_LARGE_EXTRA_BASE_MS = 40;  // Bu co khi cho banh rang in 3D kho dau (< 0.2s)
static constexpr uint8_t SERVO_LARGE_EXTRA_MAX_MS = 140;
static constexpr uint8_t BACKLASH_DEG = 8;

static constexpr uint16_t LASER_PWM_FREQ = 500;
static constexpr uint8_t LASER_PWM_RES = 8;
static constexpr uint8_t LASER_LEDC_CH = 2; // Tach timer voi ESP32Servo (timer 0)
static constexpr uint8_t DEFAULT_LASER_PWM = 5;

static constexpr uint32_t AUTO_DETACH_MS = 2000UL;
static constexpr uint32_t BOOT_SETTLE_MS = 250UL;
static constexpr uint16_t DEFAULT_LASER_WD_SEC = 300;
static constexpr uint16_t MAX_LASER_WD_SEC = 600;
static constexpr uint16_t THERMAL_MAX_DEG = 720;
static constexpr uint16_t THERMAL_LOW_DEG = 180;
static constexpr uint16_t THERMAL_RECOVER_DEG = 360;
static constexpr uint8_t THERMAL_RECOVER_PER_S = 90;
static constexpr uint8_t SERVO_SPAM_MS = 80;
static constexpr uint8_t SERVO_SPAM_PENALTY_DEG = 30;
static constexpr uint8_t WDT_TIMEOUT_S = 6;
static constexpr uint8_t RX_BUF_CAP = 32;

// 8 co trang thai nen vao dung 1 byte
static constexpr uint8_t F_ATTACHED = 1u << 0;
static constexpr uint8_t F_BACKLASH = 1u << 1;
static constexpr uint8_t F_RX_OVF   = 1u << 2;
static constexpr uint8_t F_THROTTLE = 1u << 3;
static constexpr uint8_t F_ABORT    = 1u << 4;
static constexpr uint8_t F_AUTO_DET = 1u << 5;
static constexpr uint8_t F_LASER_WD = 1u << 6;
static constexpr uint8_t F_BROWNOUT = 1u << 7;

// Struct sap xep theo alignment lon -> nho (0 byte padding thua)
struct AliceState {
  uint32_t lastActivityMs;
  uint32_t lastMoveEndMs;
  uint32_t lastServoCmdMs;
  uint32_t lastThermalMs;
  uint16_t laserWdSec;
  uint16_t thermalBudget;
  uint8_t curAngle;
  uint8_t curLaserPwm;
  uint8_t flags;
  uint8_t resetReason;
  uint8_t rxLen;
  char rxBuf[RX_BUF_CAP];
};

static Servo gServo;
static AliceState gSt;

// ----------------- TIEN ICH ZERO-HEAP -----------------

static inline void feedWdt() {
  esp_task_wdt_reset();
}

static void initHardwareWdt() {
#if defined(ESP_ARDUINO_VERSION_MAJOR) && ESP_ARDUINO_VERSION_MAJOR >= 3
  esp_task_wdt_config_t cfg = {};
  cfg.timeout_ms = (uint32_t)WDT_TIMEOUT_S * 1000UL;
  cfg.idle_core_mask = (1u << 0);
  cfg.trigger_panic = true;
  if (esp_task_wdt_reconfigure(&cfg) != ESP_OK) {
    (void)esp_task_wdt_init(&cfg);
  }
  esp_err_t err = esp_task_wdt_add(nullptr);
  if (err != ESP_OK && err != ESP_ERR_INVALID_ARG) {
    (void)err;
  }
#else
  (void)esp_task_wdt_init(WDT_TIMEOUT_S, true);
  (void)esp_task_wdt_add(nullptr);
#endif
}

static const char* resetReasonName(uint8_t r) {
  switch (r) {
    case ESP_RST_POWERON:  return "PWRON";
    case ESP_RST_SW:       return "SW";
    case ESP_RST_PANIC:    return "PANIC";
    case ESP_RST_INT_WDT:  return "INTWDT";
    case ESP_RST_TASK_WDT: return "TASKWDT";
    case ESP_RST_WDT:      return "WDT";
    case ESP_RST_BROWNOUT: return "BROWNOUT";
    case ESP_RST_EXT:      return "EXT";
    default:               return "OTHER";
  }
}

static inline void writeU32(uint32_t v) {
  char tmp[10];
  uint8_t n = 0;
  do {
    tmp[n++] = (char)('0' + (v % 10u));
    v /= 10u;
  } while (v != 0u);
  while (n > 0u) {
    Serial.write((uint8_t)tmp[--n]);
  }
}

static inline char toUpperAscii(char c) {
  return (c >= 'a' && c <= 'z') ? (char)(c - 32) : c;
}

static bool eqICase(const char* a, uint8_t len, const char* lit) {
  uint8_t i = 0;
  for (; i < len && lit[i] != '\0'; i++) {
    if (toUpperAscii(a[i]) != toUpperAscii(lit[i])) return false;
  }
  return (i == len && lit[i] == '\0');
}

static bool startsWithICase(const char* a, uint8_t len, const char* prefix) {
  for (uint8_t i = 0; prefix[i] != '\0'; i++) {
    if (i >= len) return false;
    if (toUpperAscii(a[i]) != toUpperAscii(prefix[i])) return false;
  }
  return true;
}

static void trimSlice(const char*& p, uint8_t& len) {
  while (len > 0 && (*p == ' ' || *p == '\t')) {
    p++;
    len--;
  }
  while (len > 0 && (p[len - 1] == ' ' || p[len - 1] == '\t')) {
    len--;
  }
}

static bool parseU16(const char* p, uint8_t len, uint16_t& out) {
  if (len == 0) return false;
  uint32_t acc = 0;
  for (uint8_t i = 0; i < len; i++) {
    char c = p[i];
    if (c < '0' || c > '9') return false;
    acc = acc * 10u + (uint32_t)(c - '0');
    if (acc > 65535u) return false;
  }
  out = (uint16_t)acc;
  return true;
}

// ----------------- DIEU KHIEN PHAN CUNG & BAO VE -----------------

static void writeLaserRaw(uint8_t pwm) {
#if defined(ESP_ARDUINO_VERSION_MAJOR) && ESP_ARDUINO_VERSION_MAJOR >= 3
  ledcWrite(LASER_PIN, pwm);
#else
  ledcWrite(LASER_LEDC_CH, pwm);
#endif
}

static void setLaserPwm(uint8_t target, bool softStart) {
  if (target == 0u) {
    gSt.curLaserPwm = 0u;
    writeLaserRaw(0u);
    return;
  }
  uint8_t cur = gSt.curLaserPwm;
  if (softStart && target > cur && (uint8_t)(target - cur) > 8u) {
    uint8_t span = (uint8_t)(target - cur);
    for (uint8_t i = 1u; i <= 4u; i++) {
      uint8_t v = (i == 4u) ? target : (uint8_t)(cur + ((uint16_t)span * i) / 4u);
      writeLaserRaw(v);
      if (i < 4u) delay(4);
    }
  } else {
    writeLaserRaw(target);
  }
  gSt.curLaserPwm = target;
}

static void detachServoNow() {
  if (gSt.flags & F_ATTACHED) {
    gServo.detach();
    gSt.flags &= (uint8_t)~F_ATTACHED;
  }
  // Keo chan tin hieu LOW khi nha de tranh cap ap nguoc qua servo khi chua cam nguon 5V ngoai
  pinMode(SERVO_PIN, OUTPUT);
  digitalWrite(SERVO_PIN, LOW);
}

static bool safeDelayMs(uint32_t ms);

static void ensureServoAttached() {
  if ((gSt.flags & F_ATTACHED) == 0u) {
    gServo.setPeriodHertz(50);
    gServo.attach(SERVO_PIN, SERVO_MIN_US, SERVO_MAX_US);
    gServo.write(gSt.curAngle);
    gSt.flags |= F_ATTACHED;
    (void)safeDelayMs(30u);
  }
}

static void emergencyStop() {
  gSt.flags |= F_ABORT;
  setLaserPwm(0u, false);
  detachServoNow();
  gSt.rxLen = 0u;
  gSt.flags &= (uint8_t)~F_RX_OVF;
}

// Quet nhanh lenh STOP / CTRL-X trong luc dang xoay hoac cho
static void pollAbortSerial() {
  while (Serial.available() > 0) {
    int raw = Serial.read();
    if (raw < 0) break;
    char c = (char)raw;
    if (c == 0x18) { // CTRL-X
      emergencyStop();
      return;
    }
    if (c == '\n') {
      if (gSt.flags & F_RX_OVF) {
        gSt.flags &= (uint8_t)~F_RX_OVF;
        gSt.rxLen = 0u;
        Serial.println("ERR:OVERFLOW");
        continue;
      }
      const char* p = gSt.rxBuf;
      uint8_t len = gSt.rxLen;
      gSt.rxLen = 0u;
      trimSlice(p, len);
      if (eqICase(p, len, "STOP")) {
        emergencyStop();
        return;
      }
      if (len > 0u) {
        Serial.println("ERR:BUSY");
      }
    } else if (c != '\r') {
      if (gSt.flags & F_RX_OVF) continue;
      if (gSt.rxLen < (uint8_t)(RX_BUF_CAP - 1u)) {
        gSt.rxBuf[gSt.rxLen++] = c;
      } else {
        gSt.flags |= F_RX_OVF;
        gSt.rxLen = 0u;
      }
    }
  }
}

static bool safeDelayMs(uint32_t ms) {
  uint32_t start = millis();
  while ((uint32_t)(millis() - start) < ms) {
    feedWdt();
    pollAbortSerial();
    if (gSt.flags & F_ABORT) return false;
    uint32_t rem = ms - (uint32_t)(millis() - start);
    delay((rem > 2u) ? 2u : rem);
  }
  return true;
}

static void updateThermalBudget(uint32_t now) {
  uint32_t elapsed = now - gSt.lastThermalMs;
  if (elapsed >= 250u) {
    uint32_t add = (elapsed * (uint32_t)THERMAL_RECOVER_PER_S) / 1000u;
    if (add > 0u) {
      uint32_t nb = (uint32_t)gSt.thermalBudget + add;
      gSt.thermalBudget = (nb > THERMAL_MAX_DEG) ? THERMAL_MAX_DEG : (uint16_t)nb;
      gSt.lastThermalMs = now;
      if ((gSt.flags & F_THROTTLE) && gSt.thermalBudget >= THERMAL_RECOVER_DEG) {
        gSt.flags &= (uint8_t)~F_THROTTLE;
      }
    }
  }
}

static void consumeThermal(uint8_t deg) {
  if (gSt.thermalBudget > deg) {
    gSt.thermalBudget = (uint16_t)(gSt.thermalBudget - deg);
  } else {
    gSt.thermalBudget = 0u;
  }
  if (gSt.thermalBudget < THERMAL_LOW_DEG) {
    gSt.flags |= F_THROTTLE;
  }
}

static bool rampServoTo(uint8_t targetAngle) {
  if (targetAngle > MAX_ANGLE) targetAngle = MAX_ANGLE;
  if (targetAngle == gSt.curAngle) {
    gSt.lastMoveEndMs = millis();
    return true;
  }
  ensureServoAttached();
  while (gSt.curAngle != targetAngle) {
    uint8_t diff = (targetAngle > gSt.curAngle)
      ? (uint8_t)(targetAngle - gSt.curAngle)
      : (uint8_t)(gSt.curAngle - targetAngle);
    uint8_t step = (diff < SERVO_STEP_DEG) ? diff : SERVO_STEP_DEG;
    if (targetAngle > gSt.curAngle) {
      gSt.curAngle = (uint8_t)(gSt.curAngle + step);
    } else {
      gSt.curAngle = (uint8_t)(gSt.curAngle - step);
    }
    gServo.write(gSt.curAngle);
    consumeThermal(step);
    uint32_t stepMs = (gSt.flags & F_THROTTLE)
      ? (uint32_t)(SERVO_STEP_DELAY_MS * 2u)
      : (uint32_t)SERVO_STEP_DELAY_MS;
    if (!safeDelayMs(stepMs)) return false;
  }
  gSt.lastMoveEndMs = millis();
  return true;
}

static bool moveServoSmooth(uint8_t targetAngle) {
  if (targetAngle > MAX_ANGLE) targetAngle = MAX_ANGLE;
  gSt.flags &= (uint8_t)~F_ABORT;
  uint8_t totalDelta = (targetAngle > gSt.curAngle)
    ? (uint8_t)(targetAngle - gSt.curAngle)
    : (uint8_t)(gSt.curAngle - targetAngle);
  if (totalDelta == 0u) {
    gSt.lastMoveEndMs = millis();
    return true;
  }
  // Chong ro banh rang 1 chieu: khi giam goc, lui qua 8 deg roi tien thuan
  if ((gSt.flags & F_BACKLASH) && targetAngle < gSt.curAngle) {
    uint8_t approach = (targetAngle > BACKLASH_DEG)
      ? (uint8_t)(targetAngle - BACKLASH_DEG)
      : MIN_ANGLE;
    if (approach != gSt.curAngle) {
      if (!rampServoTo(approach)) return false;
    }
  }
  if (!rampServoTo(targetAngle)) return false;
  // Settle 1 lan duy nhat o cuoi lenh cho goc > 30 deg (cho rotor kip bam duoi neu khựng nhe)
  if (totalDelta > SERVO_LARGE_DEG) {
    uint32_t extra = (uint32_t)SERVO_LARGE_EXTRA_BASE_MS +
      ((uint32_t)(totalDelta - SERVO_LARGE_DEG) * (uint32_t)(SERVO_LARGE_EXTRA_MAX_MS - SERVO_LARGE_EXTRA_BASE_MS)) / 105u;
    if (extra > SERVO_LARGE_EXTRA_MAX_MS) extra = SERVO_LARGE_EXTRA_MAX_MS;
    if (!safeDelayMs(extra)) return false;
    gSt.lastMoveEndMs = millis();
  }
  return true;
}

static void printStat() {
  Serial.print("STAT:ALICE,ANG=");
  writeU32(gSt.curAngle);
  Serial.print(",ATT=");
  Serial.write((gSt.flags & F_ATTACHED) ? '1' : '0');
  Serial.print(",PWM=");
  writeU32(gSt.curLaserPwm);
  Serial.print(",BL=");
  Serial.write((gSt.flags & F_BACKLASH) ? '1' : '0');
  Serial.print(",WD=");
  writeU32(gSt.laserWdSec);
  Serial.print(",THR=");
  Serial.write((gSt.flags & F_THROTTLE) ? '1' : '0');
  Serial.print(",RST=");
  Serial.print(resetReasonName(gSt.resetReason));
  Serial.print(",UP=");
  writeU32(millis() / 1000UL);
  Serial.println();
}

static void runSelfTest() {
  gSt.flags &= (uint8_t)~F_ABORT;
  Serial.println("TEST:ALICE_START");

  // Tu kiem tra an toan: khong bao gio ban PWM cao lam hong LDR
  static const uint8_t pwmSeq[6] = {0, 1, 3, 5, 0, 1};
  for (uint8_t i = 0; i < 6u; i++) {
    setLaserPwm(pwmSeq[i], true);
    Serial.print("TEST:LASER:");
    writeU32(gSt.curLaserPwm);
    Serial.println();
    if (!safeDelayMs(400u)) {
      Serial.println("STOPPED");
      return;
    }
  }

  static const uint8_t angSeq[5] = {0, 45, 90, 135, 0};
  for (uint8_t i = 0; i < 5u; i++) {
    if (!moveServoSmooth(angSeq[i])) {
      Serial.println("STOPPED");
      return;
    }
    Serial.print("TEST:SERVO:");
    writeU32(gSt.curAngle);
    Serial.println();
    if (!safeDelayMs(500u)) {
      Serial.println("STOPPED");
      return;
    }
  }

  Serial.println("TEST:DONE");
}

// ----------------- XU LY LENH SERIAL -----------------

static void handleCommand(const char* raw, uint8_t rawLen) {
  const char* p = raw;
  uint8_t len = rawLen;
  trimSlice(p, len);
  if (len == 0u) return;

  gSt.lastActivityMs = millis();

  if (eqICase(p, len, "VER")) {
    Serial.print("VER:ALICE,");
    Serial.println(FW_VERSION);
    return;
  }
  if (eqICase(p, len, "PING")) {
    Serial.println("PONG");
    return;
  }
  if (eqICase(p, len, "STOP")) {
    emergencyStop();
    Serial.println("STOPPED");
    return;
  }
  if (eqICase(p, len, "DETACH")) {
    detachServoNow();
    Serial.println("DETACHED");
    return;
  }
  if (eqICase(p, len, "STAT")) {
    printStat();
    return;
  }
  if (eqICase(p, len, "TEST")) {
    runSelfTest();
    return;
  }
  if (eqICase(p, len, "LON")) {
    if (gSt.curLaserPwm != 255u) {
      setLaserPwm(255u, true);
    }
    Serial.print("LASER:");
    writeU32(gSt.curLaserPwm);
    Serial.println();
    return;
  }
  if (eqICase(p, len, "LOFF")) {
    if (gSt.curLaserPwm != 0u) {
      setLaserPwm(0u, false);
    }
    Serial.println("LASER:0");
    return;
  }
  if (startsWithICase(p, len, "L:")) {
    const char* vp = p + 2;
    uint8_t vl = (uint8_t)(len - 2u);
    trimSlice(vp, vl);
    uint16_t pwm = 0;
    if (!parseU16(vp, vl, pwm) || pwm > 255u) {
      Serial.print("ERR:INVALID_LASER:");
      Serial.write((const uint8_t*)vp, vl);
      Serial.println();
      return;
    }
    if ((uint8_t)pwm != gSt.curLaserPwm) {
      setLaserPwm((uint8_t)pwm, true);
    }
    Serial.print("LASER:");
    writeU32(gSt.curLaserPwm);
    Serial.println();
    return;
  }
  if (startsWithICase(p, len, "BL:")) {
    const char* vp = p + 3;
    uint8_t vl = (uint8_t)(len - 3u);
    trimSlice(vp, vl);
    uint16_t en = 0;
    if (!parseU16(vp, vl, en) || en > 1u) {
      Serial.println("ERR:INVALID_BL");
      return;
    }
    if (en) gSt.flags |= F_BACKLASH;
    else gSt.flags &= (uint8_t)~F_BACKLASH;
    Serial.print("BL:");
    Serial.write(en ? '1' : '0');
    Serial.println();
    return;
  }
  if (startsWithICase(p, len, "WD:")) {
    const char* vp = p + 3;
    uint8_t vl = (uint8_t)(len - 3u);
    trimSlice(vp, vl);
    uint16_t sec = 0;
    if (!parseU16(vp, vl, sec) || sec > MAX_LASER_WD_SEC) {
      Serial.println("ERR:INVALID_WD");
      return;
    }
    gSt.laserWdSec = sec;
    if (sec > 0u) gSt.flags |= F_LASER_WD;
    else gSt.flags &= (uint8_t)~F_LASER_WD;
    Serial.print("WD:");
    writeU32(gSt.laserWdSec);
    Serial.println();
    return;
  }

  uint16_t angle = 0;
  if (!parseU16(p, len, angle)) {
    Serial.print("ERR:NOT_A_NUMBER:");
    Serial.write((const uint8_t*)p, len);
    Serial.println();
    return;
  }
  if (angle > MAX_ANGLE) {
    Serial.print("ERR:INVALID_ANGLE:");
    writeU32(angle);
    Serial.println();
    return;
  }

  uint32_t nowCmd = millis();
  if ((uint8_t)angle != gSt.curAngle && (uint32_t)(nowCmd - gSt.lastServoCmdMs) < SERVO_SPAM_MS) {
    consumeThermal(SERVO_SPAM_PENALTY_DEG);
  }
  gSt.lastServoCmdMs = nowCmd;

  if (moveServoSmooth((uint8_t)angle)) {
    Serial.print("OK:");
    writeU32(gSt.curAngle);
    Serial.println();
  } else {
    Serial.println("STOPPED");
  }
}

static void readSerialCommands() {
  while (Serial.available() > 0) {
    int raw = Serial.read();
    if (raw < 0) break;
    char c = (char)raw;
    if (c == 0x18) {
      emergencyStop();
      Serial.println("STOPPED");
      continue;
    }
    if (c == '\n') {
      if (gSt.flags & F_RX_OVF) {
        gSt.flags &= (uint8_t)~F_RX_OVF;
        gSt.rxLen = 0u;
        Serial.println("ERR:OVERFLOW");
        continue;
      }
      if (gSt.rxLen > 0u) {
        uint8_t n = gSt.rxLen;
        gSt.rxLen = 0u;
        handleCommand(gSt.rxBuf, n);
      }
    } else if (c != '\r') {
      if (gSt.flags & F_RX_OVF) continue;
      if (gSt.rxLen < (uint8_t)(RX_BUF_CAP - 1u)) {
        gSt.rxBuf[gSt.rxLen++] = c;
      } else {
        gSt.flags |= F_RX_OVF;
        gSt.rxLen = 0u;
      }
    }
  }
}

// ----------------- SETUP & LOOP -----------------

void setup() {
  // Giu ca Laser va tin hieu Servo o muc LOW ngay tu luc cap dien (chong giat / nguoc ap)
  pinMode(LASER_PIN, OUTPUT);
  digitalWrite(LASER_PIN, LOW);
  pinMode(SERVO_PIN, OUTPUT);
  digitalWrite(SERVO_PIN, LOW);

  Serial.begin(115200);

  gSt.lastActivityMs = millis();
  gSt.lastMoveEndMs = gSt.lastActivityMs;
  gSt.lastServoCmdMs = gSt.lastActivityMs;
  gSt.lastThermalMs = gSt.lastActivityMs;
  gSt.laserWdSec = DEFAULT_LASER_WD_SEC;
  gSt.thermalBudget = THERMAL_MAX_DEG;
  gSt.curAngle = 0u;
  gSt.curLaserPwm = 0u;
  // Tat F_BACKLASH mac dinh (BL:0) de banh rang in 3D kho dau khong phai dao chieu 2 lan
  gSt.flags = (uint8_t)(F_AUTO_DET | F_LASER_WD);
  gSt.resetReason = (uint8_t)esp_reset_reason();
  if (gSt.resetReason == ESP_RST_BROWNOUT) {
    gSt.flags |= F_BROWNOUT;
  }
  gSt.rxLen = 0u;

  // Cap Timer 0 cho Servo (de detached cho toi khi co lenh goc), gan Laser vao channel 2 (Timer 1)
  ESP32PWM::allocateTimer(0);
#if defined(ESP_ARDUINO_VERSION_MAJOR) && ESP_ARDUINO_VERSION_MAJOR >= 3
  ledcAttachChannel(LASER_PIN, LASER_PWM_FREQ, LASER_PWM_RES, LASER_LEDC_CH);
#else
  ledcSetup(LASER_LEDC_CH, LASER_PWM_FREQ, LASER_PWM_RES);
  ledcAttachPin(LASER_PIN, LASER_LEDC_CH);
#endif
  writeLaserRaw(0u);

  // Cho nguon 5V va tu 1000uF on dinh han truoc khi bat Laser
  delay(BOOT_SETTLE_MS);

  // Neu vua bi sut ap (brownout) thi giu Laser tat an toan; nguoc lai bat muc mac dinh 5/255
  if ((gSt.flags & F_BROWNOUT) == 0u) {
    setLaserPwm(DEFAULT_LASER_PWM, false);
  }
  gSt.lastActivityMs = millis();
  gSt.lastMoveEndMs = gSt.lastActivityMs;

  initHardwareWdt();

  Serial.print("READY:ALICE,");
  Serial.print(FW_VERSION);
  Serial.print(",RST=");
  Serial.println(resetReasonName(gSt.resetReason));
}

void loop() {
  feedWdt();
  readSerialCommands();

  uint32_t now = millis();
  updateThermalBudget(now);

  // Auto-detach Servo khi ranh de giam nhiet va tieng gam
  if ((gSt.flags & (F_ATTACHED | F_AUTO_DET)) == (F_ATTACHED | F_AUTO_DET)) {
    if ((uint32_t)(now - gSt.lastMoveEndMs) >= AUTO_DETACH_MS) {
      detachServoNow();
    }
  }

  // Tu tat Laser neu qua lau khong co lenh (WD:0 de tat tinh nang nay khi can chinh)
  if ((gSt.flags & F_LASER_WD) && gSt.laserWdSec > 0u && gSt.curLaserPwm > 0u) {
    if ((uint32_t)(now - gSt.lastActivityMs) >= (uint32_t)gSt.laserWdSec * 1000UL) {
      setLaserPwm(0u, false);
    }
  }

  // Nhuong CPU 1 ms khi ranh de giam nhiet/dien nang ma van phan hoi Serial <= 1 ms
  if (Serial.available() == 0) {
    delay(1);
  }
}
