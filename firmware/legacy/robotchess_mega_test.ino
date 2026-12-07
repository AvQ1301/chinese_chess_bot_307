#include <Arduino.h>
#include <math.h>

// ====== Tham số tay máy ======
float L1 = 290.0;
float L2 = 180.0;

// ====== TỌA ĐỘ KHAY ĂN QUÂN ======
float graveX = 170.0; 
float graveY = 315.0;

// ====== GÓC VÀ TỌA ĐỘ HOME ======
float initialTheta1 = 0.0;     
float initialTheta2 = 180.0;   
float initialX = 110.0;        
float initialY = 0.0;          

// ====== KHAI BÁO CHÂN MEGA / RAMPS 1.6 ======
#define X_STEP_PIN         54
#define X_DIR_PIN          55
#define X_ENABLE_PIN       38

#define Y_STEP_PIN         60
#define Y_DIR_PIN          61
#define Y_ENABLE_PIN       56

#define Z_STEP_PIN         46
#define Z_DIR_PIN          48
#define Z_ENABLE_PIN       62

#define RELAY_PIN          11
#define LIMIT_X            3
#define LIMIT_Y            18

// ====== HẰNG SỐ BƯỚC ======
const float stepsPerDegree_Z = 284.44;
const float stepsPerDegree_Theta1 = 355.55;
const float stepsPerDegree_Theta2 = 284.44;

float currentTheta1 = initialTheta1;
float currentTheta2 = initialTheta2;

// ====== Quay motor ======
void rotateMotor(int stepPin, int dirPin, float angle, float stepsPerDegree) {
  int steps = round(abs(angle) * stepsPerDegree);
  bool direction = (angle > 0) ? HIGH : LOW;
  digitalWrite(dirPin, direction);
  delay(10);
  for (int i = 0; i < steps; i++) {
    digitalWrite(stepPin, HIGH);
    delayMicroseconds(25); 
    digitalWrite(stepPin, LOW);
    delayMicroseconds(25);
  }
}

// ====== HÀM DI CHUYỂN RIÊNG CHO TRỤC Z ======
void rotateZ(float angle) {
  int steps = round(abs(angle) * stepsPerDegree_Z);
  bool direction = (angle > 0) ? HIGH : LOW;
  digitalWrite(Z_DIR_PIN, direction);
  delay(10);
  for (int i = 0; i < steps; i++) {
    digitalWrite(Z_STEP_PIN, HIGH);
    delayMicroseconds(18); 
    digitalWrite(Z_STEP_PIN, LOW);
    delayMicroseconds(18);
  }
}

// ====== ĐỘNG HỌC NGƯỢC ======
bool inverseKinematics(float inputX, float inputY, float &theta1, float &theta2) {
  float x = inputX;
  float y = inputY;
  float d = sqrt(x*x + y*y);
  if (d < abs(L1 - L2) || d > (L1 + L2)) {
    Serial.println("Loi: Toa do nam ngoai vung lam viec!");
    return false;
  }
  float cos_theta2 = (d*d - L1*L1 - L2*L2) / (2.0 * L1 * L2);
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
  rotateZ(-50);
  delay(300); 
  rotateZ(50);
}

void place() {
  rotateZ(-50);
  delay(300);
  digitalWrite(RELAY_PIN, HIGH); 
  delay(1500); 
  rotateZ(50);
  digitalWrite(RELAY_PIN, LOW);
}

void placeWithoutZ() {
  delay(300);
  digitalWrite(RELAY_PIN, HIGH); 
  delay(1500);                   
  digitalWrite(RELAY_PIN, LOW);  
}

void moveToXY(float x, float y) {
  float theta1, theta2;
  if (!inverseKinematics(x, y, theta1, theta2)) return;
  float deltaTheta1 = theta1 - currentTheta1;
  float deltaTheta2 = theta2 - currentTheta2;
  
  if (deltaTheta2 > 0) { 
      rotateMotor(Y_STEP_PIN, Y_DIR_PIN, deltaTheta2, stepsPerDegree_Theta2);
      delay(100); 
      rotateMotor(X_STEP_PIN, X_DIR_PIN, deltaTheta1, stepsPerDegree_Theta1);
  } else { 
      rotateMotor(X_STEP_PIN, X_DIR_PIN, deltaTheta1, stepsPerDegree_Theta1);
      delay(100); 
      rotateMotor(Y_STEP_PIN, Y_DIR_PIN, deltaTheta2, stepsPerDegree_Theta2);
  }
  currentTheta1 = theta1;
  currentTheta2 = theta2;
}

// ====== LOGIC VỀ HOME ======
void goHome() {
  Serial.println("=== BAT DAU VE HOME ===");
  
  // 1. HOME TRỤC Y
  digitalWrite(Y_DIR_PIN, HIGH); 
  while (digitalRead(LIMIT_Y) == HIGH) { 
    digitalWrite(Y_STEP_PIN, HIGH);
    delayMicroseconds(80);   
    digitalWrite(Y_STEP_PIN, LOW);
    delayMicroseconds(80); 
  }
  Serial.println("-> Da cham cong tac Y");

  digitalWrite(Y_DIR_PIN, LOW);
  for (int i = 0; i < 200; i++) {
    digitalWrite(Y_STEP_PIN, HIGH);
    delayMicroseconds(200);  
    digitalWrite(Y_STEP_PIN, LOW);
    delayMicroseconds(200);
  }

  digitalWrite(Y_DIR_PIN, HIGH);
  while (digitalRead(LIMIT_Y) == HIGH) {
    digitalWrite(Y_STEP_PIN, HIGH);
    delayMicroseconds(400);  
    digitalWrite(Y_STEP_PIN, LOW);
    delayMicroseconds(400);
  }

  // 2. HOME TRỤC X
  digitalWrite(X_DIR_PIN, LOW);
  while (digitalRead(LIMIT_X) == HIGH) { 
    digitalWrite(X_STEP_PIN, HIGH);
    delayMicroseconds(80);   
    digitalWrite(X_STEP_PIN, LOW);
    delayMicroseconds(80);  
  }
  Serial.println("-> Da cham cong tac X");

  digitalWrite(X_DIR_PIN, HIGH);
  for (int i = 0; i < 200; i++) {
    digitalWrite(X_STEP_PIN, HIGH);
    delayMicroseconds(200);  
    digitalWrite(X_STEP_PIN, LOW);
    delayMicroseconds(200);
  }

  digitalWrite(X_DIR_PIN, LOW);
  while (digitalRead(LIMIT_X) == HIGH) { 
    digitalWrite(X_STEP_PIN, HIGH);
    delayMicroseconds(400);  
    digitalWrite(X_STEP_PIN, LOW);
    delayMicroseconds(400);
  }

  currentTheta1 = initialTheta1;
  currentTheta2 = initialTheta2;
  moveToXY(initialX, initialY);
  Serial.println("=== TAT CA DA VE HOME ===");
}

void movePiece(float x1, float y1, float x2, float y2) {
  moveToXY(x1, y1);
  pick();
  moveToXY(x2, y2);
  place();
  goHome(); 
}

void capturePiece(float enemyX, float enemyY, float myX, float myY) {
  moveToXY(enemyX, enemyY);
  pick();
  moveToXY(graveX, graveY);
  placeWithoutZ(); 
  moveToXY(myX, myY);
  pick();
  moveToXY(enemyX, enemyY);
  place();
  goHome();
}

void setup() {
  Serial.begin(9600);
  pinMode(X_STEP_PIN, OUTPUT);
  pinMode(X_DIR_PIN, OUTPUT);
  pinMode(X_ENABLE_PIN, OUTPUT);
  digitalWrite(X_ENABLE_PIN, LOW); 
  
  pinMode(Y_STEP_PIN, OUTPUT);
  pinMode(Y_DIR_PIN, OUTPUT);
  pinMode(Y_ENABLE_PIN, OUTPUT);
  digitalWrite(Y_ENABLE_PIN, LOW); 
  
  pinMode(Z_STEP_PIN, OUTPUT);
  pinMode(Z_DIR_PIN, OUTPUT);
  pinMode(Z_ENABLE_PIN, OUTPUT);
  digitalWrite(Z_ENABLE_PIN, LOW); 
  
  pinMode(RELAY_PIN, OUTPUT);
  digitalWrite(RELAY_PIN, LOW);
  
  pinMode(LIMIT_X, INPUT_PULLUP);
  pinMode(LIMIT_Y, INPUT_PULLUP);
  
  Serial.println("He thong san sang! Nhap lenh move / capture / check");
}

void loop() {
  if (Serial.available()) {
    String cmd = Serial.readStringUntil('\n');
    cmd.trim();
    String cmdLower = cmd;
    cmdLower.toLowerCase();

    if (cmdLower == "check") {
      // ĐỌC VÀ IN TRẠNG THÁI CÔNG TẮC
      int stateX = digitalRead(LIMIT_X);
      int stateY = digitalRead(LIMIT_Y);
      
      Serial.println("==========================");
      Serial.println("   TRANG THAI CONG TAC    ");
      Serial.println("==========================");
      
      Serial.print("LIMIT X (Chân 3) : ");
      Serial.println(stateX == HIGH ? "HIGH (Chua cham)" : "LOW (Da cham/Bi de)");
      
      Serial.print("LIMIT Y (Chân 14): ");
      Serial.println(stateY == HIGH ? "HIGH (Chua cham)" : "LOW (Da cham/Bi de)");
      Serial.println("==========================");
    }
    else if (cmdLower.startsWith("move")) {
      int s1 = cmdLower.indexOf(' ');
      int s2 = cmdLower.indexOf(' ', s1 + 1);
      int s3 = cmdLower.indexOf(' ', s2 + 1);
      int s4 = cmdLower.indexOf(' ', s3 + 1);

      Serial.print("Parse move: s1="); Serial.print(s1);
      Serial.print(" s2="); Serial.print(s2);
      Serial.print(" s3="); Serial.print(s3);
      Serial.print(" s4="); Serial.println(s4);

      if (s1 != -1 && s2 != -1 && s3 != -1 && s4 != -1) {
        float x1 = cmd.substring(s1 + 1, s2).toFloat();
        float y1 = cmd.substring(s2 + 1, s3).toFloat();
        float x2 = cmd.substring(s3 + 1, s4).toFloat();
        float y2 = cmd.substring(s4 + 1).toFloat();
        Serial.print("x1="); Serial.print(x1);
        Serial.print(" y1="); Serial.print(y1);
        Serial.print(" x2="); Serial.print(x2);
        Serial.print(" y2="); Serial.println(y2);
        movePiece(x1, y1, x2, y2);
      } else {
        Serial.println("LOI: Lenh move thieu tham so!");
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
      }
    }
  }
}