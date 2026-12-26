/*
  hermex_bob_esp32c3.ino - HERMEX Bob Firmware v2.1.0 (ESP32-C3 Super Mini)
  Board: ESP32C3 Dev Module | USB CDC On Boot: Enabled | Lib: ESP32Servo
  Kien truc Zero-Heap, nen co 1 byte, khong dau phay dong, 7 lop phong ve phan cung & chong shock nguon.

  Phan cung chot:
    - Adapter 5V 1A + cum tu dem 2000uF (2x1000uF) -> xoay lien mach 5 deg/20ms (50 Hz, BL:0 mac dinh)
    - Servo MG996R: GPIO4 (qua tro R2B 220 Ohm) -> LEDC Timer 0, 50 Hz, 550..2400 us
    - Module LDR LM393 (3V3 + tu 104 C3B/C4B): AO -> GPIO1 (ADC1_CH1, 12-bit, ADC_11db)

  Giao thuc Serial (115200 baud, tuong thich nguoc v1 100%):
    - "<0..180>\n"          -> xoay mem + cho 300ms -> "LDR:<val>"
    - "<0..180>,<wait>\n"   -> xoay mem + cho wait_ms (0..5000) -> "LDR:<val>"
    - "R\n"                 -> doc nhanh 16 mau cat gon -> "LDR:<val>"
    - "RS\n"                -> thong ke 16 mau -> "LDR_STAT:<mean>,<min>,<max>,<spread>"
    - "VER\n"               -> "VER:BOB,2.1.0"
    - "PING\n"              -> "PONG"
    - "STOP\n"              -> dung khan, nha Servo (keo GPIO4 LOW) -> "STOPPED"
    - "DETACH\n"            -> nha Servo chu dong (keo GPIO4 LOW) -> "DETACHED"
    - "BL:<0|1>\n"          -> tat/bat chong ro banh rang 1 chieu -> "BL:<0|1>"
    - "STAT\n"              -> xuat 1 dong chan doan (goc, LDR, nhiet, brownout, uptime)
    - "TEST\n"              -> bai tu kiem tra ban han (LDR + canh bao noi/dut + Servo)
*/

#include <ESP32Servo.h>
#include <esp_system.h>
#include <esp_task_wdt.h>

static constexpr const char* FW_VERSION = "2.1.0";

// Chan & hang so phan cung (0 byte SRAM)
static constexpr uint8_t SERVO_PIN = 4;
static constexpr uint8_t LDR_PIN = 1;

static constexpr uint8_t MIN_ANGLE = 0;
static constexpr uint8_t MAX_ANGLE = 180;
static constexpr uint16_t SERVO_MIN_US = 550;
static constexpr uint16_t SERVO_MAX_US = 2400;
static constexpr uint8_t SERVO_STEP_DEG = 5;              // 250 deg/s, dong bo 50 Hz, diu cho nguon 5V 1A
static constexpr uint8_t SERVO_STEP_DELAY_MS = 20;        // 1 cap nhat / 1 chu ky PWM 50 Hz (khong giat)
static constexpr uint8_t SERVO_LARGE_DEG = 30;            // Goc <= 30 deg khong nang san
static constexpr uint8_t SERVO_LARGE_EXTRA_BASE_MS = 40;  // San toi thieu cho banh rang kho dau (< 0.2s)
static constexpr uint8_t SERVO_LARGE_EXTRA_MAX_MS = 140;
static constexpr uint8_t BACKLASH_DEG = 8;

static constexpr uint16_t SETTLE_DELAY_MS = 300;
static constexpr uint16_t MAX_WAIT_MS = 5000;
static constexpr uint8_t LDR_BURST_SAMPLES = 16;
static constexpr uint8_t LDR_TRIM_EDGE = 3;

static constexpr uint32_t AUTO_DETACH_MS = 2000UL;
static constexpr uint32_t BOOT_SETTLE_MS = 250UL;
static constexpr uint16_t THERMAL_MAX_DEG = 720;
static constexpr uint16_t THERMAL_LOW_DEG = 180;
static constexpr uint16_t THERMAL_RECOVER_DEG = 360;
static constexpr uint8_t THERMAL_RECOVER_PER_S = 80;
static constexpr uint8_t SERVO_SPAM_MS = 80;
static constexpr uint8_t SERVO_SPAM_PENALTY_DEG = 30;
static constexpr uint8_t WDT_TIMEOUT_S = 6;
static constexpr uint8_t RX_BUF_CAP = 32;

// 8 co trang thai nen vao dung 1 byte
static constexpr uint8_t F_ATTACHED   = 1u << 0;
static constexpr uint8_t F_BACKLASH   = 1u << 1;
static constexpr uint8_t F_RX_OVF     = 1u << 2;
static constexpr uint8_t F_THROTTLE   = 1u << 3;
static constexpr uint8_t F_ABORT      = 1u << 4;
static constexpr uint8_t F_AUTO_DET   = 1u << 5;
static constexpr uint8_t F_HAS_SAMPLE = 1u << 6;
static constexpr uint8_t F_BROWNOUT   = 1u << 7;

struct LdrStats {
  uint16_t mean;
  uint16_t minVal;
  uint16_t maxVal;
  uint16_t spread;
};

// Struct sap xep theo alignment lon -> nho (0 byte padding thua)
struct BobState {
  uint32_t lastMoveEndMs;
  uint32_t lastServoCmdMs;
  uint32_t lastThermalMs;
  uint16_t lastLdr;
  uint16_t thermalBudget;
  uint8_t curAngle;
  uint8_t lastMoveDelta;
  uint8_t flags;
  uint8_t resetReason;
  uint8_t rxLen;
  char rxBuf[RX_BUF_CAP];
};

static Servo gServo;
static BobState gSt;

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

// ----------------- DOC ADC 16 MAU (32 BYTE STACK) -----------------

static LdrStats readLdrStats() {
  uint16_t buf[LDR_BURST_SAMPLES];
  // 1 lan doc bo de xa dien ap cu trong S/H capacitor cua ADC1
  (void)analogRead(LDR_PIN);
  delayMicroseconds(100);

  for (uint8_t i = 0; i < LDR_BURST_SAMPLES; i++) {
    buf[i] = (uint16_t)analogRead(LDR_PIN);
    delayMicroseconds(250);
  }

  // Insertion sort tai cho (nhanh voi n=16, 0 heap)
  for (uint8_t i = 1; i < LDR_BURST_SAMPLES; i++) {
    uint16_t key = buf[i];
    uint8_t j = i;
    while (j > 0u && buf[j - 1u] > key) {
      buf[j] = buf[j - 1u];
      j--;
    }
    buf[j] = key;
  }

  uint32_t sum = 0;
  const uint8_t count = (uint8_t)(LDR_BURST_SAMPLES - 2u * LDR_TRIM_EDGE);
  for (uint8_t i = LDR_TRIM_EDGE; i < (uint8_t)(LDR_BURST_SAMPLES - LDR_TRIM_EDGE); i++) {
    sum += buf[i];
  }

  LdrStats st;
  st.mean = (uint16_t)((sum + (uint32_t)(count / 2u)) / count);
  st.minVal = buf[0];
  st.maxVal = buf[LDR_BURST_SAMPLES - 1u];
  st.spread = (uint16_t)(st.maxVal - st.minVal);

  gSt.lastLdr = st.mean;
  gSt.flags |= F_HAS_SAMPLE;
  return st;
}

static void printLdrStatLine(const LdrStats& st) {
  Serial.print("LDR_STAT:");
  writeU32(st.mean);
  Serial.write(',');
  writeU32(st.minVal);
  Serial.write(',');
  writeU32(st.maxVal);
  Serial.write(',');
  writeU32(st.spread);
  Serial.println();
}

// ----------------- DIEU KHIEN SERVO & BAO VE NGUON 1A -----------------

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
  detachServoNow();
  gSt.rxLen = 0u;
  gSt.flags &= (uint8_t)~F_RX_OVF;
}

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
  gSt.lastMoveDelta = (targetAngle > gSt.curAngle)
    ? (uint8_t)(targetAngle - gSt.curAngle)
    : (uint8_t)(gSt.curAngle - targetAngle);
  if (targetAngle == gSt.curAngle) {
    gSt.lastMoveEndMs = millis();
    return true;
  }
  if ((gSt.flags & F_BACKLASH) && targetAngle < gSt.curAngle) {
    uint8_t approach = (targetAngle > BACKLASH_DEG)
      ? (uint8_t)(targetAngle - BACKLASH_DEG)
      : MIN_ANGLE;
    if (approach != gSt.curAngle) {
      if (!rampServoTo(approach)) return false;
    }
  }
  return rampServoTo(targetAngle);
}

static void printStat() {
  Serial.print("STAT:BOB,ANG=");
  writeU32(gSt.curAngle);
  Serial.print(",ATT=");
  Serial.write((gSt.flags & F_ATTACHED) ? '1' : '0');
  Serial.print(",LDR=");
  writeU32(gSt.lastLdr);
  Serial.print(",BL=");
  Serial.write((gSt.flags & F_BACKLASH) ? '1' : '0');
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
  Serial.println("TEST:BOB_START");

  LdrStats st = readLdrStats();
  Serial.print("TEST:LDR:");
  writeU32(st.mean);
  Serial.write(',');
  writeU32(st.minVal);
  Serial.write(',');
  writeU32(st.maxVal);
  Serial.write(',');
  writeU32(st.spread);
  Serial.println();

  if (st.mean <= 20u || st.mean >= 4075u) {
    Serial.println("TEST:WARN_LDR_RAIL");
  }

  static const uint8_t angSeq[3] = {0, 45, 0};
  for (uint8_t i = 0; i < 3u; i++) {
    if (!moveServoSmooth(angSeq[i])) {
      Serial.println("STOPPED");
      return;
    }
    Serial.print("TEST:SERVO:");
    writeU32(gSt.curAngle);
    Serial.println();
    if (!safeDelayMs(450u)) {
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

  if (eqICase(p, len, "VER")) {
    Serial.print("VER:BOB,");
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
  if (eqICase(p, len, "R")) {
    LdrStats st = readLdrStats();
    Serial.print("LDR:");
    writeU32(st.mean);
    Serial.println();
    return;
  }
  if (eqICase(p, len, "RS")) {
    LdrStats st = readLdrStats();
    printLdrStatLine(st);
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

  // Tim dau phay de tach "<goc>,<wait_ms>"
  int8_t comma = -1;
  for (uint8_t i = 0; i < len; i++) {
    if (p[i] == ',') {
      comma = (int8_t)i;
      break;
    }
  }

  uint16_t angle = 0;
  uint16_t waitMs = SETTLE_DELAY_MS;

  if (comma < 0) {
    if (!parseU16(p, len, angle)) {
      Serial.print("ERR:NOT_A_NUMBER:");
      Serial.write((const uint8_t*)p, len);
      Serial.println();
      return;
    }
  } else {
    const char* ap = p;
    uint8_t al = (uint8_t)comma;
    const char* wp = p + comma + 1;
    uint8_t wl = (uint8_t)(len - (uint8_t)(comma + 1));
    trimSlice(ap, al);
    trimSlice(wp, wl);

    if (!parseU16(ap, al, angle)) {
      Serial.print("ERR:NOT_A_NUMBER:");
      Serial.write((const uint8_t*)ap, al);
      Serial.println();
      return;
    }
    if (!parseU16(wp, wl, waitMs) || waitMs > MAX_WAIT_MS) {
      Serial.print("ERR:INVALID_WAIT:");
      Serial.write((const uint8_t*)wp, wl);
      Serial.println();
      return;
    }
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

  if (!moveServoSmooth((uint8_t)angle)) {
    Serial.println("STOPPED");
    return;
  }
  // Chi dat san toi thieu (40..140 ms) cho goc > 30 deg; KHONG cong don len waitMs binh thuong
  uint16_t effWait = waitMs;
  if (gSt.lastMoveDelta > SERVO_LARGE_DEG) {
    uint16_t minExtra = (uint16_t)(
      (uint32_t)SERVO_LARGE_EXTRA_BASE_MS +
      ((uint32_t)(gSt.lastMoveDelta - SERVO_LARGE_DEG) * (uint32_t)(SERVO_LARGE_EXTRA_MAX_MS - SERVO_LARGE_EXTRA_BASE_MS)) / 105u
    );
    if (minExtra > SERVO_LARGE_EXTRA_MAX_MS) minExtra = SERVO_LARGE_EXTRA_MAX_MS;
    if (effWait < minExtra) {
      effWait = minExtra;
    }
  }
  if (effWait > 0u) {
    if (!safeDelayMs(effWait)) {
      Serial.println("STOPPED");
      return;
    }
  }

  LdrStats st = readLdrStats();
  Serial.print("LDR:");
  writeU32(st.mean);
  Serial.println();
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
  // Giu chan tin hieu Servo o muc LOW ngay tu luc cap dien (chong giat / nguoc ap)
  pinMode(SERVO_PIN, OUTPUT);
  digitalWrite(SERVO_PIN, LOW);

  Serial.begin(115200);

  gSt.lastMoveEndMs = millis();
  gSt.lastServoCmdMs = gSt.lastMoveEndMs;
  gSt.lastThermalMs = gSt.lastMoveEndMs;
  gSt.lastLdr = 0u;
  gSt.thermalBudget = THERMAL_MAX_DEG;
  gSt.curAngle = 0u;
  gSt.lastMoveDelta = 0u;
  // Tat F_BACKLASH mac dinh (BL:0) de banh rang in 3D kho dau khong phai dao chieu 2 lan
  gSt.flags = (uint8_t)(F_AUTO_DET);
  gSt.resetReason = (uint8_t)esp_reset_reason();
  if (gSt.resetReason == ESP_RST_BROWNOUT) {
    gSt.flags |= F_BROWNOUT;
  }
  gSt.rxLen = 0u;

  analogReadResolution(12);
  analogSetPinAttenuation(LDR_PIN, ADC_11db);

  // Cap Timer 0 nhung de Servo detached cho toi khi co lenh goc dau tien
  ESP32PWM::allocateTimer(0);
  delay(BOOT_SETTLE_MS);

  gSt.lastMoveEndMs = millis();
  initHardwareWdt();

  Serial.print("READY:BOB,");
  Serial.print(FW_VERSION);
  Serial.print(",RST=");
  Serial.println(resetReasonName(gSt.resetReason));
}

void loop() {
  feedWdt();
  readSerialCommands();

  uint32_t now = millis();
  updateThermalBudget(now);

  // Auto-detach Servo khi ranh de cat nhieu PWM 50Hz lot sang ADC GPIO1
  if ((gSt.flags & (F_ATTACHED | F_AUTO_DET)) == (F_ATTACHED | F_AUTO_DET)) {
    if ((uint32_t)(now - gSt.lastMoveEndMs) >= AUTO_DETACH_MS) {
      detachServoNow();
    }
  }

  // Nhuong CPU 1 ms khi ranh de giam nhiet/dien nang ma van phan hoi Serial <= 1 ms
  if (Serial.available() == 0) {
    delay(1);
  }
}
