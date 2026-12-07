/*
 * Firmware đo tâm giác hút, tạo từ New folder/robotchess_new/robotchess_new.ino.
 * Arduino Uno + CNC Shield V3; giữ nguyên pin, L1/L2, steps và nhịp 1000 us.
 * Mặc định Python dùng phase released: đã nhả quân, Z ở dưới, relay HIGH.
 * Chỉ measure_continue đúng id mới nâng Z và HOME. Không tự hết thời gian giữ.
 * Z chưa có công tắc HOME: phải ở vị trí nâng trước khi bật/reset Arduino.
 * Không có dừng khẩn cấp qua serial trong vòng phát xung; dùng nút cứng khi cần.
 * Đây là sketch riêng cho đo, không nhận lệnh move/capture của chương trình chơi cờ.
 */
#include <stdlib.h>
#include <string.h>
#include <Arduino.h>
#include <math.h>
#include <Wire.h>
#include <LiquidCrystal_I2C.h>

// ====== Tham so tay may ======
float L1 = 290.0;
float L2 = 180.0;

// ====== LCD I2C 1602 ======
#define LCD_ADDRESS 0x27
#define LCD_COLS 16
#define LCD_ROWS 2
LiquidCrystal_I2C lcd(LCD_ADDRESS, LCD_COLS, LCD_ROWS);

// ====== TỌA ĐỘ KHAY ĂN QUÂN (Đã đồng bộ hệ trục với Python) ======
// Đã thay đổi theo yêu cầu mới
float graveX = 170.0; 
float graveY = 315.0; 

// ====== GÓC VÀ TỌA ĐỘ HOME (Đã đồng bộ hệ trục với Python) ======
// Vị trí gập hoàn toàn vật lý: Tay thẳng trục X, gập ngược L2 lại.
float initialTheta1 = 0.0;     // (Sửa lại cho đúng vật lý)
float initialTheta2 = 180.0;   // (Sửa lại cho đúng vật lý)

float initialX = 110.0;        // L1(290) - L2(180) = 110mm
float initialY = 0.0;          

// ====== CNC Shield V3 ======
#define X_STEP_PIN 4
#define X_DIR_PIN 7
#define Y_STEP_PIN 2
#define Y_DIR_PIN 5
#define Z_STEP_PIN 3
#define Z_DIR_PIN 6
#define ENABLE_PIN 8
#define RELAY_PIN 12
#define LIMIT_X 9
#define LIMIT_Y 10

// ====== Step motor ======
const float stepsPerDegree_Z = 8.89;
const float stepsPerDegree_Theta1 = 11.11;
const float stepsPerDegree_Theta2 = 8.89;

float currentTheta1 = initialTheta1;
float currentTheta2 = initialTheta2;

// ====== LCD helpers ======
void lcdPrintMessage(const String &payload) {
  String line1 = payload;
  String line2 = "";

  int sep = payload.indexOf('|');
  if (sep >= 0) {
    line1 = payload.substring(0, sep);
    line2 = payload.substring(sep + 1);
  }

  line1.trim();
  line2.trim();

  if (line1.length() > LCD_COLS) {
    line1 = line1.substring(0, LCD_COLS);
  }
  if (line2.length() > LCD_COLS) {
    line2 = line2.substring(0, LCD_COLS);
  }

  lcd.clear();
  lcd.setCursor(0, 0);
  lcd.print(line1);
  lcd.setCursor(0, 1);
  lcd.print(line2);
}

// ====== Quay motor ======
void rotateMotor(int stepPin, int dirPin, float angle, float stepsPerDegree) {
  long steps = lround(fabs(angle) * stepsPerDegree);
  bool direction = (angle > 0) ? HIGH : LOW;

  digitalWrite(dirPin, direction);
  delay(10);

  for (long i = 0; i < steps; i++) {
    digitalWrite(stepPin, HIGH);
    delayMicroseconds(1000);
    digitalWrite(stepPin, LOW);
    delayMicroseconds(1000);
  }
}
  
// ====== ĐỘNG HỌC NGƯỢC ======
bool inverseKinematics(float inputX, float inputY, float &theta1, float &theta2) {
  // --- ĐÃ ĐỒNG BỘ: Sử dụng trực tiếp tọa độ của VSCODE ---
  float x = inputX;
  float y = inputY;
  // -----------------------------------------------------------

  float d = sqrt(x*x + y*y);

  if (d < abs(L1 - L2) || d > (L1 + L2)) {
    Serial.println("Loi: Toa do nam ngoai vung hoat dong!");
    return false;
  }

  float cos_theta2 = (d*d - L1*L1 - L2*L2) / (2.0 * L1 * L2);
  // Giới hạn giá trị cos để tránh lỗi tập xác định (NaN) của sqrt
  cos_theta2 = constrain(cos_theta2, -1.0, 1.0);
  float sin_theta2 = sqrt(1.0 - cos_theta2 * cos_theta2);

  theta2 = atan2(sin_theta2, cos_theta2) * 180.0 / PI;

  float alpha = atan2(y, x) * 180.0 / PI;
  float beta = atan2(L2 * sin(theta2 * PI / 180.0),
                     L1 + L2 * cos(theta2 * PI / 180.0)) * 180.0 / PI;

  theta1 = alpha - beta;

  return true;
}

void pick() {
  rotateMotor(Z_STEP_PIN, Z_DIR_PIN, -50, stepsPerDegree_Z);
  delay(500);
  rotateMotor(Z_STEP_PIN, Z_DIR_PIN, 50, stepsPerDegree_Z);
}

void place() {
  rotateMotor(Z_STEP_PIN, Z_DIR_PIN, -50, stepsPerDegree_Z);
  delay(500);
  digitalWrite(RELAY_PIN, HIGH);
  delay(500);
  rotateMotor(Z_STEP_PIN, Z_DIR_PIN, 50, stepsPerDegree_Z);
  digitalWrite(RELAY_PIN, LOW);
}

// ====== THÊM HÀM MỚI: Nhả quân không cần hạ trục Z ======
void placeWithoutZ() {
  delay(500); // Dừng một chút cho tay máy ổn định
  digitalWrite(RELAY_PIN, HIGH); // Nhả quân cờ (tắt nam châm/bơm)
  delay(500);                    // Đợi quân cờ rơi xuống khay
  digitalWrite(RELAY_PIN, LOW);  // Khôi phục trạng thái Relay
}

// ====== Di chuyen toi diem ======
void moveToXY(float x, float y) {
  float theta1, theta2;

  if (!inverseKinematics(x, y, theta1, theta2)) return;

  float deltaTheta1 = theta1 - currentTheta1;
  float deltaTheta2 = theta2 - currentTheta2;

  // Điểm bình thường: Chân 4,7 (X) quay trước, 2,5 (Y) quay sau
  rotateMotor(X_STEP_PIN, X_DIR_PIN, deltaTheta1, stepsPerDegree_Theta1);
  delay(500);

  rotateMotor(Y_STEP_PIN, Y_DIR_PIN, deltaTheta2, stepsPerDegree_Theta2);
  delay(500);

  currentTheta1 = theta1;
  currentTheta2 = theta2;
}

// ====== Di chuyen ve HOME ======
// Giữ chiều HOME và tốc độ 800 us của bản New folder.
// Thêm timeout để công tắc hỏng không gây chạy vô hạn.
bool homeAxis(int stepPin, int dirPin, int limitPin, bool direction) {
  digitalWrite(dirPin, direction);
  unsigned long started = millis();
  while (digitalRead(limitPin) == HIGH) {
    if (millis() - started > 30000UL) return false;
    digitalWrite(stepPin, HIGH);
    delayMicroseconds(800);
    digitalWrite(stepPin, LOW);
    delayMicroseconds(800);
  }
  return true;
}

bool goHome() {
  if (!homeAxis(Y_STEP_PIN, Y_DIR_PIN, LIMIT_Y, HIGH)) return false;
  if (!homeAxis(X_STEP_PIN, X_DIR_PIN, LIMIT_X, LOW)) return false;
  currentTheta1 = initialTheta1;
  currentTheta2 = initialTheta2;
  return true;
}

void movePiece(float x1, float y1, float x2, float y2) {
  Serial.println("=== MOVE ===");

  moveToXY(x1, y1);
  pick();

  moveToXY(x2, y2);
  place();

  // Gọi hàm goHome thay vì moveToXY
  goHome();
}

void capturePiece(float enemyX, float enemyY, float myX, float myY) {
  Serial.println("=== CAPTURE ===");

  // 1. Gắp quân địch
  moveToXY(enemyX, enemyY);
  pick();

  // 2. Mang ra ngoài và NHẢ TRÊN KHÔNG (Không hạ Z)
  moveToXY(graveX, graveY);
  placeWithoutZ(); 

  // 3. Lấy quân mình
  moveToXY(myX, myY);
  pick();

  // 4. Đặt vào vị trí vừa ăn (CHÍNH LÀ enemyX, enemyY)
  moveToXY(enemyX, enemyY);
  place();

  // 5. Về home bằng hàm goHome
  goHome();
}


// ====== Setup ======
void setup() {
  Serial.begin(115200);

  pinMode(X_STEP_PIN, OUTPUT);
  pinMode(X_DIR_PIN, OUTPUT);
  pinMode(Y_STEP_PIN, OUTPUT);
  pinMode(Y_DIR_PIN, OUTPUT);
  pinMode(Z_STEP_PIN, OUTPUT);
  pinMode(Z_DIR_PIN, OUTPUT);
  pinMode(RELAY_PIN, OUTPUT);
  digitalWrite(RELAY_PIN, LOW);
  pinMode(LIMIT_X, INPUT_PULLUP);
  pinMode(LIMIT_Y, INPUT_PULLUP);
  pinMode(ENABLE_PIN, OUTPUT);
  digitalWrite(ENABLE_PIN, LOW);

  lcd.init();
  lcd.backlight();
  lcdPrintMessage("Robot ready");

  Serial.println(F("MEASURE_BOOT V1"));
  lcdPrintMessage("Measure ready|Home XY first");
}


/* Giao thức tách riêng khỏi move/capture để không thể chụp sau khi đã về Home.
 * measure_ping -> MEASURE_V1 UNHOMED|IDLE|PAUSED:<id>|FAULT
 * measure_home id -> MEASURE_DONE id
 * measure id x1 y1 x2 y2 travel|lowered|released -> MEASURE_READY id
 * measure_capture id sx sy ex ey tx ty released -> MEASURE_READY id
 * measure_continue id -> MEASURE_DONE id
 */
bool measurementHomed = false;
bool measurementHeld = false;
bool measurementFault = false;
byte measurementPhase = 0; // 0=travel, 1=lowered, 2=released
char measurementId[16] = "";
char inputLine[100];
byte inputLength = 0;
bool inputOverflow = false;

void reply(const __FlashStringHelper *kind, const char *id) {
  Serial.print(kind);
  Serial.print(' ');
  Serial.println(id);
}

void errorReply(const char *id, const __FlashStringHelper *reason) {
  Serial.print(F("MEASURE_ERROR "));
  Serial.print(id);
  Serial.print(' ');
  Serial.println(reason);
}

bool validId(const char *value) {
  if (!value || !value[0] || strlen(value) >= sizeof(measurementId)) return false;
  for (byte i = 0; value[i]; ++i) {
    if (value[i] < '0' || value[i] > '9') return false;
  }
  return true;
}

bool parseNumber(const char *value, float &number) {
  if (!value || !value[0]) return false;
  char *end = NULL;
  number = strtod(value, &end);
  return end != value && *end == '\0' && isfinite(number);
}

void finishHome(const char *id) {
  measurementHomed = false;
  if (!goHome()) {
    measurementFault = true;
    errorReply(id, F("HOME_TIMEOUT"));
    lcdPrintMessage("Home timeout|Check switches");
    return;
  }
  measurementHomed = true;
  reply(F("MEASURE_DONE"), id);
  lcdPrintMessage("Measure done|Robot at home");
}

void handleMeasurement(char *line) {
  char *token[10];
  byte count = 0;
  char *cursor = strtok(line, " \r\t");
  while (cursor && count < 10) {
    token[count++] = cursor;
    cursor = strtok(NULL, " \r\t");
  }
  if (!count) return;
  if (count == 1 && strcmp(token[0], "measure_ping") == 0) {
    Serial.print(F("MEASURE_V1 "));
    if (measurementFault) Serial.println(F("FAULT"));
    else if (measurementHeld) {
      Serial.print(F("PAUSED:"));
      Serial.println(measurementId);
    } else Serial.println(measurementHomed ? F("IDLE") : F("UNHOMED"));
    Serial.println(F("MEASURE_CAPS capture"));
    return;
  }
  const char *id = count > 1 && validId(token[1]) ? token[1] : "0";
  if (count < 2 || !validId(token[1]) || cursor) {
    errorReply(id, F("INVALID_COMMAND"));
    return;
  }
  if (measurementFault) {
    errorReply(id, F("FAULT_CHECK_HARDWARE"));
    return;
  }
  if (strcmp(token[0], "measure_continue") == 0 && count == 2) {
    if (!measurementHeld || strcmp(id, measurementId) != 0) {
      errorReply(id, F("NOT_PAUSED_OR_WRONG_ID"));
      return;
    }
    // Sau nhả: relay giữ HIGH, Z giữ thấp tới đúng lệnh này.
    if (measurementPhase == 0) {
      place();
    } else {
      if (measurementPhase == 1) {
        digitalWrite(RELAY_PIN, HIGH);
        delay(500);
      }
      rotateMotor(Z_STEP_PIN, Z_DIR_PIN, 50, stepsPerDegree_Z);
      digitalWrite(RELAY_PIN, LOW);
    }
    measurementHeld = false;
    finishHome(id);
    return;
  }
  if (measurementHeld) {
    errorReply(id, F("PAUSED_USE_CONTINUE"));
    return;
  }
  if (strcmp(token[0], "measure_home") == 0 && count == 2) {
    // Không Home Z. Người vận hành kiểm tra Z đang nâng trước khi nhấn H.
    finishHome(id);
    return;
  }
  bool isCapture = strcmp(token[0], "measure_capture") == 0;
  if ((isCapture && count != 9) ||
      (!isCapture && (strcmp(token[0], "measure") != 0 || count != 7))) {
    errorReply(id, F("UNKNOWN_COMMAND"));
    return;
  }
  if (!measurementHomed) {
    errorReply(id, F("HOME_REQUIRED"));
    return;
  }
  float x1, y1, x2, y2, enemyX = 0, enemyY = 0, t1, t2;
  byte targetIndex = isCapture ? 6 : 4;
  byte phaseIndex = isCapture ? 8 : 6;
  if (!parseNumber(token[2], x1) || !parseNumber(token[3], y1) ||
      !parseNumber(token[targetIndex], x2) || !parseNumber(token[targetIndex + 1], y2) ||
      (isCapture && (!parseNumber(token[4], enemyX) || !parseNumber(token[5], enemyY)))) {
    errorReply(id, F("INVALID_COORDINATES"));
    return;
  }
  byte phase;
  if (strcmp(token[phaseIndex], "travel") == 0) phase = 0;
  else if (strcmp(token[phaseIndex], "lowered") == 0) phase = 1;
  else if (strcmp(token[phaseIndex], "released") == 0) phase = 2;
  else {
    errorReply(id, F("INVALID_PHASE"));
    return;
  }
  // Kiểm tra tất cả điểm, kể cả tâm quân bị ăn và khay, trước khi phát xung.
  if (!inverseKinematics(x1, y1, t1, t2) || !inverseKinematics(x2, y2, t1, t2) ||
      (isCapture && (!inverseKinematics(enemyX, enemyY, t1, t2) ||
                     !inverseKinematics(graveX, graveY, t1, t2)))) {
    errorReply(id, F("OUT_OF_WORKSPACE"));
    return;
  }
  strcpy(measurementId, id);
  measurementPhase = phase;
  reply(F("MEASURE_ACCEPTED"), measurementId);
  lcdPrintMessage("Moving to target");
  if (isCapture) {
    moveToXY(enemyX, enemyY);
    pick();
    moveToXY(graveX, graveY);
    placeWithoutZ();
  }
  moveToXY(x1, y1);
  pick();
  moveToXY(x2, y2);
  if (phase >= 1) {
    rotateMotor(Z_STEP_PIN, Z_DIR_PIN, -50, stepsPerDegree_Z);
    delay(500);
  }
  if (phase == 2) {
    digitalWrite(RELAY_PIN, HIGH);
    delay(500);
  }
  measurementHeld = true;
  lcdPrintMessage("Paused for photo|Wait continue");
  reply(F("MEASURE_READY"), measurementId);
  // loop tiếp tục đọc serial; không place(), không goHome(), không thay relay.
}

void loop() {
  while (Serial.available()) {
    char ch = Serial.read();
    if (ch == '\n') {
      inputLine[inputLength] = '\0';
      if (inputOverflow) errorReply("0", F("LINE_TOO_LONG"));
      else handleMeasurement(inputLine);
      inputLength = 0;
      inputOverflow = false;
    } else if (ch != '\r') {
      if (inputLength < sizeof(inputLine) - 1) inputLine[inputLength++] = ch;
      else inputOverflow = true;
    }
  }
}
