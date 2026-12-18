/*
  hermex_bob_esp32c3.ino - ESP32-C3 Super Mini (Bob)
  Board: ESP32C3 Dev Module | USB CDC On Boot: Enabled | Lib: ESP32Servo
  Phan cung chot:
    - Nguon Servo: Adapter 5V 1A + cum tu dem 2000uF (2x1000uF) -> BAT BUOC xoay mem 5 deg / 18ms
    - Servo MG996R: GPIO4 (qua tro R2B 220 Ohm)
    - Module LDR LM393 (3V3 + tu 104): AO -> GPIO1 (ADC1_CH1)
  Lenh Serial (115200): "<goc>\n" (delay 300ms), "<goc>,<wait_ms>\n", "R\n" -> "LDR:<val>"
*/

#include <ESP32Servo.h>

const int SERVO_PIN = 4;  // GPIO4 va GPIO1 deu khong phai chan strapping
const int LDR_PIN = 1;

const unsigned long SETTLE_DELAY_MS = 300;
const unsigned long MAX_WAIT_MS = 5000;

const int MIN_ANGLE = 0;
const int MAX_ANGLE = 180;
const int SERVO_STEP_DEG = 5;
const unsigned long SERVO_STEP_DELAY_MS = 18;

const int LDR_BURST_SAMPLES = 16;
const int LDR_TRIM_EDGE = 3;

Servo myServo;
String inputBuffer = "";
int currentAngle = 0;

bool isValidAngle(int angle) {
  return (angle >= MIN_ANGLE && angle <= MAX_ANGLE);
}

bool isNumericString(const String &s) {
  if (s.length() == 0) return false;
  for (unsigned int i = 0; i < s.length(); i++) {
    if (!isDigit(s.charAt(i))) return false;
  }
  return true;
}

void moveServoSmooth(int targetAngle) {
  targetAngle = constrain(targetAngle, MIN_ANGLE, MAX_ANGLE);
  int step = (targetAngle > currentAngle) ? SERVO_STEP_DEG : -SERVO_STEP_DEG;
  while (currentAngle != targetAngle) {
    if (abs(targetAngle - currentAngle) <= SERVO_STEP_DEG) {
      currentAngle = targetAngle;
    } else {
      currentAngle += step;
    }
    myServo.write(currentAngle);
    delay(SERVO_STEP_DELAY_MS);
  }
}

// Doc 16 mau ADC nhanh, bo 3 mau dau/cuoi de giam nhieu khi dai sang hep
int readLdrSmoothed() {
  int buf[LDR_BURST_SAMPLES];
  for (int i = 0; i < LDR_BURST_SAMPLES; i++) {
    buf[i] = analogRead(LDR_PIN);
    delayMicroseconds(250);
  }
  for (int i = 1; i < LDR_BURST_SAMPLES; i++) {
    int key = buf[i];
    int j = i - 1;
    while (j >= 0 && buf[j] > key) {
      buf[j + 1] = buf[j];
      j--;
    }
    buf[j + 1] = key;
  }
  long sum = 0;
  int count = LDR_BURST_SAMPLES - 2 * LDR_TRIM_EDGE;
  for (int i = LDR_TRIM_EDGE; i < LDR_BURST_SAMPLES - LDR_TRIM_EDGE; i++) {
    sum += buf[i];
  }
  return (int)((sum + count / 2) / count);
}

void handleAngleCommand(String line) {
  line.trim();

  if (line.equalsIgnoreCase("R")) {
    int ldrValue = readLdrSmoothed();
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

  moveServoSmooth(angle);
  if (waitMs > 0) {
    delay(waitMs);
  }

  int ldrValue = readLdrSmoothed();
  Serial.print("LDR:");
  Serial.println(ldrValue);
}

void readSerialCommands() {
  while (Serial.available() > 0) {
    char c = Serial.read();
    if (c == '\n') {
      if (inputBuffer.length() > 0) {
        handleAngleCommand(inputBuffer);
      }
      inputBuffer = "";
    } else if (c != '\r') {
      inputBuffer += c;
      if (inputBuffer.length() > 32) {
        inputBuffer = "";
      }
    }
  }
}

void setup() {
  Serial.begin(115200);
  analogReadResolution(12);
  ESP32PWM::allocateTimer(0);
  myServo.setPeriodHertz(50);
  myServo.attach(SERVO_PIN);
  myServo.write(0);
  currentAngle = 0;
  delay(300);
  inputBuffer.reserve(32);
}

void loop() {
  readSerialCommands();
}
