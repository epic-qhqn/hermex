/*
  hermex_alice_esp32c3.ino - ESP32-C3 Super Mini (Alice)
  Board: ESP32C3 Dev Module | USB CDC On Boot: Enabled | Lib: ESP32Servo
  Giao thuc Serial (115200): "<goc>\n" (0..180) -> quay muot -> "OK:<goc>"
*/

#include <ESP32Servo.h>

const int SERVO_PIN = 4;  // GPIO4 tranh cac chan strapping (GPIO2/8/9)
const int MIN_ANGLE = 0;
const int MAX_ANGLE = 180;
const int SERVO_STEP_DEG = 2;
const unsigned long SERVO_STEP_DELAY_MS = 12;

Servo myServo;
String inputBuffer = "";
int currentAngle = 0;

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

void moveServoSmooth(int targetAngle) {
  targetAngle = constrain(targetAngle, MIN_ANGLE, MAX_ANGLE);
  int step = (targetAngle > currentAngle) ? SERVO_STEP_DEG : -SERVO_STEP_DEG;
  while (currentAngle != targetAngle) {
    if (abs(targetAngle - currentAngle) < SERVO_STEP_DEG) {
      currentAngle = targetAngle;
    } else {
      currentAngle += step;
    }
    myServo.write(currentAngle);
    delay(SERVO_STEP_DELAY_MS);
  }
}

void handleCommand(String line) {
  line.trim();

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

  int angle = line.toInt();

  if (isValidAngle(angle)) {
    moveServoSmooth(angle);
    Serial.print("OK:");
    Serial.println(angle);
  } else {
    Serial.print("ERR:INVALID_ANGLE:");
    Serial.println(angle);
  }
}

void readSerialCommands() {
  while (Serial.available() > 0) {
    char c = Serial.read();

    if (c == '\n') {
      if (inputBuffer.length() > 0) {
        handleCommand(inputBuffer);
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
  myServo.attach(SERVO_PIN);
  myServo.write(0);
  currentAngle = 0;
  delay(300);
  inputBuffer.reserve(32);
}

void loop() {
  readSerialCommands();
}
