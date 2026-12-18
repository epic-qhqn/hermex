/*
  hermex_alice_esp32c3.ino - ESP32-C3 Super Mini (Alice)
  Board: ESP32C3 Dev Module | USB CDC On Boot: Enabled | Lib: ESP32Servo
  Phan cung chot:
    - Servo MG996R: GPIO4 (qua tro R2A 220 Ohm) -> timer rieng 50Hz, xoay mem 5 deg / 18ms
    - Laser SYD1230 qua NPN 2SC1815: GPIO3 (tro kich R3 1k + keo xuong R4 10k)
      -> LEDC timer rieng 2500 Hz (8-bit: 0..255) de LDR min anh sang, khong giat ADC
  Giao thuc Serial (115200):
    - "<goc>\n" (0..180)  -> quay muot -> "OK:<goc>"
    - "LON\n"             -> bat Laser 255 -> "LASER:255"
    - "LOFF\n"            -> tat Laser 0   -> "LASER:0"
    - "L:<0..255>\n"      -> PWM Laser     -> "LASER:<pwm>"
*/

#include <ESP32Servo.h>

const int SERVO_PIN = 4;   // GPIO4 tranh chan strapping
const int LASER_PIN = 3;   // GPIO3 kich cuc B cua 2SC1815 qua R3 1k (co R4 10k keo GND)

const int MIN_ANGLE = 0;
const int MAX_ANGLE = 180;
const int SERVO_STEP_DEG = 5;
const unsigned long SERVO_STEP_DELAY_MS = 18;

const int LASER_PWM_FREQ = 2500;
const int LASER_PWM_RES = 8;
const int LASER_LEDC_CHANNEL = 4;  // Tach rieng kenh/timer voi ESP32Servo (thuong dung channel 0..)

Servo myServo;
String inputBuffer = "";
int currentAngle = 0;
int currentLaserPwm = 255;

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

void setLaserPwm(int pwm) {
  currentLaserPwm = constrain(pwm, 0, 255);
#if defined(ESP_ARDUINO_VERSION_MAJOR) && ESP_ARDUINO_VERSION_MAJOR >= 3
  ledcWrite(LASER_PIN, currentLaserPwm);
#else
  ledcWrite(LASER_LEDC_CHANNEL, currentLaserPwm);
#endif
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

void handleCommand(String line) {
  line.trim();
  if (line.length() == 0) return;

  if (line.equalsIgnoreCase("LON")) {
    setLaserPwm(255);
    Serial.print("LASER:");
    Serial.println(currentLaserPwm);
    return;
  }
  if (line.equalsIgnoreCase("LOFF")) {
    setLaserPwm(0);
    Serial.print("LASER:");
    Serial.println(currentLaserPwm);
    return;
  }
  if (line.startsWith("L:") || line.startsWith("l:")) {
    String valPart = line.substring(2);
    valPart.trim();
    if (!isNumericString(valPart) || valPart.length() > 4) {
      Serial.print("ERR:INVALID_LASER:");
      Serial.println(valPart);
      return;
    }
    int pwm = valPart.toInt();
    if (pwm < 0 || pwm > 255) {
      Serial.print("ERR:INVALID_LASER:");
      Serial.println(pwm);
      return;
    }
    setLaserPwm(pwm);
    Serial.print("LASER:");
    Serial.println(currentLaserPwm);
    return;
  }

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

  // Giu Laser tat trong khi khoi dong nguon
  pinMode(LASER_PIN, OUTPUT);
  digitalWrite(LASER_PIN, LOW);

#if defined(ESP_ARDUINO_VERSION_MAJOR) && ESP_ARDUINO_VERSION_MAJOR >= 3
  ledcAttach(LASER_PIN, LASER_PWM_FREQ, LASER_PWM_RES);
#else
  ledcSetup(LASER_LEDC_CHANNEL, LASER_PWM_FREQ, LASER_PWM_RES);
  ledcAttachPin(LASER_PIN, LASER_LEDC_CHANNEL);
#endif

  ESP32PWM::allocateTimer(0);
  myServo.setPeriodHertz(50);
  myServo.attach(SERVO_PIN);
  myServo.write(0);
  currentAngle = 0;
  delay(300);

  // Mac dinh bat Laser 255 sau khi on dinh de tuong thich cac kich ban do cu
  setLaserPwm(255);
  inputBuffer.reserve(32);
}

void loop() {
  readSerialCommands();
}
