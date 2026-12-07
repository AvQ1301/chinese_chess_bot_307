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
const float zPickupAngle = 50.0; // Existing travel from idle height to the piece.
const float zLiftAngle = 65.0;   // Lift after pickup; angle units, not millimeters.
const float stepsPerDegree_Theta1 = 11.11;
const float stepsPerDegree_Theta2 = 8.89;

const unsigned int stepDelayMicros_Z = 850;
const unsigned int stepDelayMicros_Theta1 = 1200;
const unsigned int stepDelayMicros_Theta2 = 1000;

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
void rotateMotor(int stepPin, int dirPin, float angle, float stepsPerDegree, unsigned int stepDelayMicros) {
  int steps = round(abs(angle) * stepsPerDegree);
  bool direction = (angle > 0) ? HIGH : LOW;

  digitalWrite(dirPin, direction);
  delay(10);

  for (int i = 0; i < steps; i++) {
    digitalWrite(stepPin, HIGH);
    delayMicroseconds(stepDelayMicros);
    digitalWrite(stepPin, LOW);
    delayMicroseconds(stepDelayMicros);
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

void pick(float lowerAngle) {
  rotateMotor(Z_STEP_PIN, Z_DIR_PIN, -lowerAngle, stepsPerDegree_Z, stepDelayMicros_Z);
  delay(500);
  rotateMotor(Z_STEP_PIN, Z_DIR_PIN, zLiftAngle, stepsPerDegree_Z, stepDelayMicros_Z);
}

void place() {
  rotateMotor(Z_STEP_PIN, Z_DIR_PIN, -zLiftAngle, stepsPerDegree_Z, stepDelayMicros_Z);
  delay(500);
  digitalWrite(RELAY_PIN, HIGH);
  delay(500);
  rotateMotor(Z_STEP_PIN, Z_DIR_PIN, zPickupAngle, stepsPerDegree_Z, stepDelayMicros_Z);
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
  rotateMotor(X_STEP_PIN, X_DIR_PIN, deltaTheta1, stepsPerDegree_Theta1, stepDelayMicros_Theta1);
  delay(500);

  rotateMotor(Y_STEP_PIN, Y_DIR_PIN, deltaTheta2, stepsPerDegree_Theta2, stepDelayMicros_Theta2);
  delay(500);

  currentTheta1 = theta1;
  currentTheta2 = theta2;
}

// ====== Di chuyen ve HOME ======
void goHome() {
  Serial.println("=== HOMING XY ===");

// ===== HOME Y =====
  digitalWrite(Y_DIR_PIN, HIGH); // chỉnh nếu ngược

  while (digitalRead(LIMIT_Y) == HIGH) {
    digitalWrite(Y_STEP_PIN, HIGH);
    delayMicroseconds(1000);
    digitalWrite(Y_STEP_PIN, LOW);
    delayMicroseconds(1000);
  }
  // // lùi ra
  // digitalWrite(Y_DIR_PIN, LOW);
  // for (int i = 0; i < 200; i++) {
  //   digitalWrite(Y_STEP_PIN, HIGH);
  //   delayMicroseconds(1000);
  //   digitalWrite(Y_STEP_PIN, LOW);
  //   delayMicroseconds(1000);
  // }

  // delay(200);

  // // tiến lại chậm
  // digitalWrite(Y_DIR_PIN, HIGH);
  // while (digitalRead(LIMIT_Y) == HIGH) {
  //   digitalWrite(Y_STEP_PIN, HIGH);
  //   delayMicroseconds(1000);
  //   digitalWrite(Y_STEP_PIN, LOW);
  //   delayMicroseconds(1000);
  // }

  Serial.println("Y done");

  // ===== HOME X =====
  digitalWrite(X_DIR_PIN, LOW); // chỉnh nếu ngược

  while (digitalRead(LIMIT_X) == HIGH) {
    digitalWrite(X_STEP_PIN, HIGH);
    delayMicroseconds(1200);
    digitalWrite(X_STEP_PIN, LOW);
    delayMicroseconds(1200);
  }
  // lùi ra
  // digitalWrite(X_DIR_PIN, HIGH);
  // for (int i = 0; i < 200; i++) {
  //   digitalWrite(X_STEP_PIN, HIGH);
  //   delayMicroseconds(2000);
  //   digitalWrite(X_STEP_PIN, LOW);
  //   delayMicroseconds(2000);
  // }

  // delay(200);

  // // tiến lại chậm
  // digitalWrite(X_DIR_PIN, LOW);
  // while (digitalRead(LIMIT_X) == HIGH) {
  //   digitalWrite(X_STEP_PIN, HIGH);
  //   delayMicroseconds(1200);
  //   digitalWrite(X_STEP_PIN, LOW);
  //   delayMicroseconds(1200);
  // }

  Serial.println("X done");

  

  // ===== RESET GÓC =====
  currentTheta1 = initialTheta1;
  currentTheta2 = initialTheta2;

  Serial.println("Homing XY xong!");
}

void movePiece(float x1, float y1, float x2, float y2) {
  Serial.println("=== MOVE ===");
  moveToXY(x1, y1);
  pick(zPickupAngle);
  delay(500);
  moveToXY(x2, y2);
  place();
  delay(500);

  // Gọi hàm goHome thay vì moveToXY
  goHome();
}

void capturePiece(float enemyX, float enemyY, float myX, float myY) {
  Serial.println("=== CAPTURE ===");

  // 1. Gắp quân địch
  moveToXY(enemyX, enemyY);
  pick(zPickupAngle);

  // 2. Mang ra ngoài và NHẢ TRÊN KHÔNG (Không hạ Z)
  moveToXY(graveX, graveY);
  placeWithoutZ(); 
  delay(500);

  // 3. Lấy quân mình
  delayMicroseconds(2000);
  moveToXY(myX, myY);
  delay(500);
  // Z is still at travel height after the bin release.
  pick(zLiftAngle);
  delay(500);

  // 4. Đặt vào vị trí vừa ăn (CHÍNH LÀ enemyX, enemyY)
  delayMicroseconds(2000);
  moveToXY(enemyX, enemyY);
  delay(500);
  place();
  delay(500);

  // 5. Về home bằng hàm goHome
  goHome();
}


// ====== Setup ======
void setup() {
  Serial.begin(9600);

  pinMode(X_STEP_PIN, OUTPUT);
  pinMode(X_DIR_PIN, OUTPUT);
  pinMode(Y_STEP_PIN, OUTPUT);
  pinMode(Y_DIR_PIN, OUTPUT);
  pinMode(Z_STEP_PIN, OUTPUT);
  pinMode(Z_DIR_PIN, OUTPUT);
  pinMode(RELAY_PIN, OUTPUT);
  pinMode(LIMIT_X, INPUT_PULLUP);
  pinMode(LIMIT_Y, INPUT_PULLUP);
  pinMode(ENABLE_PIN, OUTPUT);
  digitalWrite(ENABLE_PIN, LOW);

  lcd.init();
  lcd.backlight();
  lcdPrintMessage("Robot ready");

  Serial.println("Da nap xong code! Nhap: coord x y");
}

// ====== Loop ======
void loop() {
  if (Serial.available()) {
    String cmd = Serial.readStringUntil('\n');
    cmd.trim();
    String cmdLower = cmd;
    cmdLower.toLowerCase();

    if (cmdLower.startsWith("lcd")) {
      int s1 = cmd.indexOf(' ');
      String payload = (s1 >= 0) ? cmd.substring(s1 + 1) : "";
      lcdPrintMessage(payload);
      Serial.println("LCD OK");
    }
    else if (cmdLower.startsWith("move")) {
      int s1 = cmdLower.indexOf(' ');
      int s2 = cmdLower.indexOf(' ', s1 + 1);
      int s3 = cmdLower.indexOf(' ', s2 + 1);
      int s4 = cmdLower.indexOf(' ', s3 + 1);

      if (s1 != -1 && s2 != -1 && s3 != -1 && s4 != -1) {
        float x1 = cmd.substring(s1 + 1, s2).toFloat();
        float y1 = cmd.substring(s2 + 1, s3).toFloat();
        float x2 = cmd.substring(s3 + 1, s4).toFloat();
        float y2 = cmd.substring(s4 + 1).toFloat();

        movePiece(x1, y1, x2, y2);
      } else {
        Serial.println("Loi: Lenh move can 4 toa do (VD: move 200 0 300 0)");
      }
    } 
    else if (cmdLower.startsWith("capture")) {
      int s1 = cmdLower.indexOf(' ');
      int s2 = cmdLower.indexOf(' ', s1 + 1);
      int s3 = cmdLower.indexOf(' ', s2 + 1);
      int s4 = cmdLower.indexOf(' ', s3 + 1);

      if (s1 != -1 && s2 != -1 && s3 != -1 && s4 != -1) {
        float ex = cmd.substring(s1 + 1, s2).toFloat();
        float ey = cmd.substring(s2 + 1, s3).toFloat();
        float mx = cmd.substring(s3 + 1, s4).toFloat();
        float my = cmd.substring(s4 + 1).toFloat();

        capturePiece(ex, ey, mx, my);
      } else {
        Serial.println("Loi: Lenh capture can 4 toa do!");
      }
    }
    else {
      Serial.println("Lenh khong hop le!");
    }
  }
}
