/*
  mach_suong_cam_bien_nuoc.ino - Mach tao suong chong chay kho (phien ban cu)
*/

#define WATER_PIN            7
#define WATER_PRESENT_LEVEL  LOW
#define MIST_PIN             5
#define MIST_ON_LEVEL        HIGH
#define LED_PIN              LED_BUILTIN

const unsigned long WATER_ON_DELAY_MS  = 2000;
const unsigned long WATER_OFF_DELAY_MS = 1000;

#define USE_HUMIDITY_CONTROL 0
#if USE_HUMIDITY_CONTROL
  #include <DHT.h>
  #define DHT_PIN   4
  #define DHTTYPE   DHT22
  DHT dht(DHT_PIN, DHTTYPE);
  const float HUMIDITY_TARGET = 70.0;
  const float HYSTERESIS      = 5.0;
  const unsigned long READ_INTERVAL_MS = 2000;
  unsigned long lastRead = 0;
  bool humidityWantsMist = true;
#endif

bool waterOk = false;
bool mistOn = false;
unsigned long waterChangedAt = 0;
bool lastRawWater = false;

bool readWaterRaw() {
  return digitalRead(WATER_PIN) == WATER_PRESENT_LEVEL;
}

void setMist(bool on) {
  if (on == mistOn) return;
  mistOn = on;
  digitalWrite(MIST_PIN, on ? MIST_ON_LEVEL : !MIST_ON_LEVEL);
  digitalWrite(LED_PIN, on ? HIGH : LOW);
  Serial.println(on ? F(">> CO NUOC: cap nguon, bat phun suong")
                    : F(">> Ngat nguon phun suong"));
}

// Loc nhieu song nuoc bang debounce bat/tat
void updateWater() {
  unsigned long now = millis();
  bool raw = readWaterRaw();

  if (raw != lastRawWater) {
    lastRawWater = raw;
    waterChangedAt = now;
  }

  unsigned long needed = raw ? WATER_ON_DELAY_MS : WATER_OFF_DELAY_MS;
  if (raw != waterOk && (now - waterChangedAt >= needed)) {
    waterOk = raw;
    Serial.println(waterOk ? F("Phat hien co nuoc") : F("Het nuoc!"));
  }
}

void setup() {
  Serial.begin(115200);

  pinMode(WATER_PIN, INPUT_PULLUP);
  pinMode(MIST_PIN, OUTPUT);
  pinMode(LED_PIN, OUTPUT);
  digitalWrite(MIST_PIN, !MIST_ON_LEVEL);

#if USE_HUMIDITY_CONTROL
  dht.begin();
#endif

  lastRawWater = readWaterRaw();
  waterChangedAt = millis();
  Serial.println(F("San sang. Cho phat hien nuoc..."));
}

void loop() {
  updateWater();

#if USE_HUMIDITY_CONTROL
  if (millis() - lastRead >= READ_INTERVAL_MS) {
    lastRead = millis();
    float h = dht.readHumidity();
    if (!isnan(h)) {
      if (h < HUMIDITY_TARGET - HYSTERESIS) humidityWantsMist = true;
      else if (h > HUMIDITY_TARGET + HYSTERESIS) humidityWantsMist = false;
      Serial.print(F("Do am: ")); Serial.print(h, 1); Serial.println(F(" %"));
    }
  }
  bool shouldRun = waterOk && humidityWantsMist;
#else
  bool shouldRun = waterOk;
#endif

  setMist(shouldRun);
}
