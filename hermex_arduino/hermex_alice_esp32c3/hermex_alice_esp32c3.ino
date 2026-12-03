/*
  hermex_alice_esp32c3.ino - ESP32-C3 Super Mini (Alice)
  Board: ESP32C3 Dev Module | USB CDC On Boot: Enabled | Lib: ESP32Servo
  Giao thuc Serial (115200): "<goc>\n" (0..180) -> "OK:<goc>"
*/

#include <ESP32Servo.h>

const int SERVO_PIN = 4;  // GPIO4 tranh cac chan strapping (GPIO2/8/9)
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
    myServo.write(angle);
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
  inputBuffer.reserve(32);
}

void loop() {
  readSerialCommands();
}
