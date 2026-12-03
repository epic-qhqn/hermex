/*
  hermex_bob_esp32c3.ino - ESP32-C3 Super Mini (Bob)
  Board: ESP32C3 Dev Module | USB CDC On Boot: Enabled | Lib: ESP32Servo
  Servo: GPIO4 | LDR (chia ap 10k): GPIO1 (ADC1_CH1)
  Lenh Serial (115200): "<goc>\n" (delay 200ms), "<goc>,<wait_ms>\n", "R\n" -> "LDR:<val>"
*/

#include <ESP32Servo.h>

const int SERVO_PIN = 4;  // GPIO4 va GPIO1 deu khong phai chan strapping
const int LDR_PIN = 1;

const unsigned long SETTLE_DELAY_MS = 200;
const unsigned long MAX_WAIT_MS = 5000;

const int MIN_ANGLE = 0;
const int MAX_ANGLE = 180;

Servo myServo;
String inputBuffer = "";

bool isValidAngle(int angle) {
  return (angle >= MIN_ANGLE && angle <= MAX_ANGLE);
}

// Kiem tra chuoi so truoc toInt() vi String::toInt() tra ve 0 khi loi
bool isNumericString(const String &s) {
  if (s.length() == 0) return false;
  for (unsigned int i = 0; i < s.length(); i++) {
    if (!isDigit(s.charAt(i))) return false;
  }
  return true;
}

void handleAngleCommand(String line) {
  line.trim();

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
  if (waitMs > 0) {
    delay(waitMs);
  }

  int ldrValue = analogRead(LDR_PIN);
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
  myServo.attach(SERVO_PIN);
  myServo.write(0);
  inputBuffer.reserve(32);
}

void loop() {
  readSerialCommands();
}
