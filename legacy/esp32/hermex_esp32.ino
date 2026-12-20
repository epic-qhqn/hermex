/*
  hermex_esp32.ino - Sketch ESP32 DevKit ban cu (dung giao thuc SERVO:<goc>)
*/

#include <ESP32Servo.h>

const int SERVO_PIN = 18;
const int LDR_PIN = 34;

const unsigned long LDR_SEND_INTERVAL_MS = 200;

const int VALID_ANGLES[] = {0, 45, 90, 135};
const int VALID_ANGLES_COUNT = 4;

Servo myServo;
String inputBuffer = "";
unsigned long lastLdrSendTime = 0;

bool isValidAngle(int angle) {
  for (int i = 0; i < VALID_ANGLES_COUNT; i++) {
    if (VALID_ANGLES[i] == angle) {
      return true;
    }
  }
  return false;
}

void handleCommand(String line) {
  line.trim();

  if (line.startsWith("SERVO:")) {
    String valuePart = line.substring(6);
    int angle = valuePart.toInt();

    if (isValidAngle(angle)) {
      myServo.write(angle);
      Serial.print("ACK:SERVO:");
      Serial.println(angle);
    } else {
      Serial.print("ERR:INVALID_ANGLE:");
      Serial.println(valuePart);
    }
  } else {
    Serial.print("ERR:UNKNOWN_CMD:");
    Serial.println(line);
  }
}

void readSerialCommands() {
  while (Serial.available() > 0) {
    char c = Serial.read();

    if (c == '\n') {
      if (inputBuffer.length() > 0) {
        handleCommand(inputBuffer);
        inputBuffer = "";
      }
    } else if (c != '\r') {
      inputBuffer += c;
      if (inputBuffer.length() > 64) {
        inputBuffer = "";
      }
    }
  }
}

void sendLdrReadingIfDue() {
  unsigned long now = millis();
  if (now - lastLdrSendTime >= LDR_SEND_INTERVAL_MS) {
    int ldrValue = analogRead(LDR_PIN);
    Serial.print("LDR:");
    Serial.println(ldrValue);
    lastLdrSendTime = now;
  }
}

void setup() {
  Serial.begin(115200);
  myServo.attach(SERVO_PIN);
  myServo.write(0);
  inputBuffer.reserve(64);
}

void loop() {
  readSerialCommands();
  sendLdrReadingIfDue();
}
