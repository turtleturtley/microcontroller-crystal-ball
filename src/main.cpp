
#include <Arduino.h>
#include <avr/interrupt.h>
#include <Adafruit_NeoPixel.h>
#include <DHT.h>

// ========================================
// Crystal Ball Project
// Arduino Uno - Component Test
// ========================================

// ========================================
// 1. INPUT
// ========================================

// Switches
const int SWITCH_FORTUNE_PIN = 2;
const int SWITCH_LIE_PIN = 9;
const int SWITCH_ADVICE_PIN = 10;
const int SWITCH_HOME_PIN = A2;

// Temperature & Humidity Sensor
const int DHT_PIN = 8;
#define DHT_TYPE DHT22

// Ultrasonic Sensor
const int TRIG_PIN = 4;
const int ECHO_PIN = 7;

// Light Sensor
const int LIGHT_SENSOR_PIN = A0;

// Potentiometer
const int POTENTIOMETER_PIN = A1;

// ========================================
// 2. OUTPUT
// ========================================

// NeoPixel (WS2812B GRBW)
const int NEOPIXEL_PIN = A4;
const int NUM_PIXELS = 16;

// Servo Motor
const int SERVO_PIN = 11;

// DC Motor Driver (TB6612FNG)
const int MOTOR_PWMA_PIN = 5;
const int MOTOR_AIN1_PIN = 3;
const int MOTOR_AIN2_PIN = 6;
const int MOTOR_STBY_PIN = 12;

// Buzzer
const int BUZZER_PIN = A3;

// ========================================
// 3. OBJECTS
// ========================================

DHT dht(DHT_PIN, DHT_TYPE);

Adafruit_NeoPixel pixels(NUM_PIXELS, NEOPIXEL_PIN, NEO_GRBW + NEO_KHZ800);

// ========================================
// 4. SERVO MOTOR - TIMER1
// ========================================

// 500us = 0 degree
// 2400us = 180 degree

const unsigned int PULSE_MIN = 500;
const unsigned int PULSE_MAX = 2400;

volatile unsigned int pulse_ticks = PULSE_MIN * 2;

// Timer1 Compare Match A
ISR(TIMER1_COMPA_vect) {

  // Servo pulse START
  PORTB |= (1 << PORTB3);

  // Set pulse END time
  OCR1B = pulse_ticks;
}

// Timer1 Compare Match B
ISR(TIMER1_COMPB_vect) {

  // Servo pulse END
  PORTB &= ~(1 << PORTB3);
}

// Initialize Servo Timer
void servo_begin() {

  // D11 = PB3 output
  DDRB |= (1 << DDB3);

  PORTB &= ~(1 << PORTB3);

  noInterrupts();

  TCCR1A = 0;

  // CTC mode, prescaler 8
  // Timer frequency = 2MHz
  TCCR1B = (1 << WGM12) | (1 << CS11);

  TCNT1 = 0;

  // 20ms period
  OCR1A = 39999;

  OCR1B = pulse_ticks;

  // Clear interrupt flags
  TIFR1 = (1 << OCF1A) | (1 << OCF1B);

  // Enable Compare A and B interrupts
  TIMSK1 = (1 << OCIE1A) | (1 << OCIE1B);

  interrupts();
}

// Set Servo Angle
void servo_write(int angle) {

  angle = constrain(angle, 0, 180);

  unsigned int us = PULSE_MIN + (long)angle * (PULSE_MAX - PULSE_MIN) / 180;

  noInterrupts();

  pulse_ticks = us * 2;

  interrupts();
}

// Stop Servo Timer
void servo_stop() {

  noInterrupts();

  TIMSK1 = 0;
  TCCR1A = 0;
  TCCR1B = 0;

  interrupts();

  PORTB &= ~(1 << PORTB3);
}

// ========================================
// 5. INPUT TEST FUNCTIONS
// ========================================

// Switch Test
void testSwitches() {

  Serial.print("Fortune: ");
  Serial.print(digitalRead(SWITCH_FORTUNE_PIN) == LOW ? "PRESSED" : "RELEASED");

  Serial.print(" | Lie: ");
  Serial.print(digitalRead(SWITCH_LIE_PIN) == LOW ? "PRESSED" : "RELEASED");

  Serial.print(" | Advice: ");
  Serial.print(digitalRead(SWITCH_ADVICE_PIN) == LOW ? "PRESSED" : "RELEASED");

  Serial.print(" | Home: ");
  Serial.println(digitalRead(SWITCH_HOME_PIN) == LOW ? "PRESSED" : "RELEASED");
}

// Light Sensor & Potentiometer Test
void testAnalog() {

  int lightValue = analogRead(LIGHT_SENSOR_PIN);

  int potValue = analogRead(POTENTIOMETER_PIN);

  Serial.print("Light Sensor: ");
  Serial.print(lightValue);

  Serial.print(" | Potentiometer: ");
  Serial.println(potValue);
}

// Temperature & Humidity Test
void testDHT() {

  float temperature = dht.readTemperature();

  float humidity = dht.readHumidity();

  if (isnan(temperature) || isnan(humidity)) {

    Serial.println("DHT reading failed!");

    return;
  }

  Serial.print("Temperature: ");
  Serial.print(temperature);

  Serial.print(" C | Humidity: ");
  Serial.print(humidity);

  Serial.println(" %");
}

// Ultrasonic Sensor Test
void testUltrasonic() {

  digitalWrite(TRIG_PIN, LOW);
  delayMicroseconds(2);

  digitalWrite(TRIG_PIN, HIGH);
  delayMicroseconds(10);

  digitalWrite(TRIG_PIN, LOW);

  long duration = pulseIn(ECHO_PIN, HIGH, 30000);

  if (duration == 0) {

    Serial.println("No echo detected");

    return;
  }

  float distance = duration * 0.0343 / 2;

  Serial.print("Distance: ");
  Serial.print(distance);

  Serial.println(" cm");
}

// ========================================
// 6. OUTPUT TEST FUNCTIONS
// ========================================

// NeoPixel Test
void testNeoPixel() {

  pixels.clear();

  pixels.setPixelColor(0, pixels.Color(255, 0, 0, 0));
  pixels.show();
  delay(700);

  pixels.clear();

  pixels.setPixelColor(0, pixels.Color(0, 255, 0, 0));
  pixels.show();
  delay(700);

  pixels.clear();

  pixels.setPixelColor(0, pixels.Color(0, 0, 255, 0));
  pixels.show();
  delay(700);

  pixels.clear();

  pixels.setPixelColor(0, pixels.Color(0, 0, 0, 255));
  pixels.show();
  delay(700);

  pixels.clear();
  pixels.show();

  Serial.println("NeoPixel test finished");
}

// Buzzer Test
void testBuzzer() {

  tone(BUZZER_PIN, 1000);

  delay(300);

  noTone(BUZZER_PIN);

  Serial.println("Buzzer test finished");
}

// Servo Motor Test
void testServo() {

  Serial.println("Servo test started");

  servo_begin();

  servo_write(0);
  delay(700);

  servo_write(90);
  delay(700);

  servo_write(180);
  delay(700);

  servo_write(90);
  delay(700);

  servo_stop();

  Serial.println("Servo test finished");
}

// ========================================
// 7. DC MOTOR TEST
// ========================================

void stopMotor() {

  analogWrite(MOTOR_PWMA_PIN, 0);

  digitalWrite(MOTOR_AIN1_PIN, LOW);

  digitalWrite(MOTOR_AIN2_PIN, LOW);

  digitalWrite(MOTOR_STBY_PIN, LOW);
}

void testMotor() {

  Serial.println("Motor forward");

  digitalWrite(MOTOR_STBY_PIN, HIGH);

  digitalWrite(MOTOR_AIN1_PIN, HIGH);

  digitalWrite(MOTOR_AIN2_PIN, LOW);

  analogWrite(MOTOR_PWMA_PIN, 150);

  delay(1500);

  stopMotor();

  delay(1000);

  Serial.println("Motor reverse");

  digitalWrite(MOTOR_STBY_PIN, HIGH);

  digitalWrite(MOTOR_AIN1_PIN, LOW);

  digitalWrite(MOTOR_AIN2_PIN, HIGH);

  analogWrite(MOTOR_PWMA_PIN, 150);

  delay(1500);

  stopMotor();

  Serial.println("Motor test finished");
}

// ========================================
// 8. INPUT TEST MODE
// ========================================

char activeTest = 0;

unsigned long lastTestTime = 0;

// ========================================
// 9. SETUP
// ========================================

void setup() {

  Serial.begin(9600);

  // Switches
  pinMode(SWITCH_FORTUNE_PIN, INPUT_PULLUP);

  pinMode(SWITCH_LIE_PIN, INPUT_PULLUP);

  pinMode(SWITCH_ADVICE_PIN, INPUT_PULLUP);

  pinMode(SWITCH_HOME_PIN, INPUT_PULLUP);

  // Ultrasonic Sensor
  pinMode(TRIG_PIN, OUTPUT);

  pinMode(ECHO_PIN, INPUT);

  // Buzzer
  pinMode(BUZZER_PIN, OUTPUT);

  // DC Motor Driver
  pinMode(MOTOR_PWMA_PIN, OUTPUT);

  pinMode(MOTOR_AIN1_PIN, OUTPUT);

  pinMode(MOTOR_AIN2_PIN, OUTPUT);

  pinMode(MOTOR_STBY_PIN, OUTPUT);

  stopMotor();

  // Temperature & Humidity Sensor
  dht.begin();

  // NeoPixel
  pixels.begin();

  pixels.clear();

  pixels.show();

  Serial.println();
  Serial.println("===== COMPONENT TEST =====");

  Serial.println("s : Switch test");

  Serial.println("a : Analog sensor test");

  Serial.println("d : Temperature/Humidity test");

  Serial.println("u : Ultrasonic test");

  Serial.println("n : NeoPixel test");

  Serial.println("b : Buzzer test");

  Serial.println("v : Servo test");

  Serial.println("m : DC motor test");

  Serial.println("x : Stop test");
}

// ========================================
// 10. LOOP
// ========================================

void loop() {

  // Receive Serial Command
  if (Serial.available()) {

    char command = Serial.read();

    switch (command) {

    case 's':
    case 'a':
    case 'd':
    case 'u':

      activeTest = command;

      lastTestTime = 0;

      Serial.println("Input test started");

      break;

    case 'n':

      activeTest = 0;

      testNeoPixel();

      break;

    case 'b':

      activeTest = 0;

      testBuzzer();

      break;

    case 'v':

      activeTest = 0;

      stopMotor();

      testServo();

      break;

    case 'm':

      activeTest = 0;

      stopMotor();

      testMotor();

      break;

    case 'x':

      activeTest = 0;

      stopMotor();

      pixels.clear();

      pixels.show();

      noTone(BUZZER_PIN);

      servo_stop();

      Serial.println("All tests stopped");

      break;
    }
  }

  // Continuous Input Tests
  unsigned long currentTime = millis();

  unsigned long interval = 200;

  if (activeTest == 'd') {
    interval = 2000;
  }

  if (activeTest == 'u') {
    interval = 300;
  }

  if (activeTest == 's') {
    interval = 100;
  }

  if (activeTest != 0 && currentTime - lastTestTime >= interval) {

    lastTestTime = currentTime;

    switch (activeTest) {

    case 's':
      testSwitches();
      break;

    case 'a':
      testAnalog();
      break;

    case 'd':
      testDHT();
      break;

    case 'u':
      testUltrasonic();
      break;
    }
  }
}
