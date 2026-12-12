#include <Arduino.h>
#include <Adafruit_NeoPixel.h>
#include <DHT.h>

// ========================================
// Crystal Ball Project
// Arduino Uno - HOME Mode
// ========================================

// ========================================
// 1. INPUT PINS
// ========================================

// Switches
const int SWITCH_FORTUNE_PIN = 2;
const int SWITCH_LIE_PIN = 9;
const int SWITCH_ADVICE_PIN = 10;
const int SWITCH_HOME_PIN = A2;

// Temperature & Humidity Sensor
const int DHT_PIN = 8;
#define DHT_TYPE DHT22

// Light Sensor
const int LIGHT_SENSOR_PIN = A0;

// Other sensors (future use)
const int TRIG_PIN = 4;
const int ECHO_PIN = 7;
const int POTENTIOMETER_PIN = A1;

// ========================================
// 2. OUTPUT PINS
// ========================================

// NeoPixel WS2812B GRBW
const int NEOPIXEL_PIN = A4;
const int NUM_PIXELS = 16;

// Servo Motor
const int SERVO_PIN = 11;

// DC Motor Driver TB6612FNG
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

Adafruit_NeoPixel pixels(
    NUM_PIXELS,
    NEOPIXEL_PIN,
    NEO_GRBW + NEO_KHZ800
);

// ========================================
// 4. HOME MODE SETTINGS
// ========================================

// Sensor measurement intervals
const unsigned long DHT_INTERVAL = 2000;
const unsigned long LIGHT_INTERVAL = 200;
const unsigned long SEND_INTERVAL = 1000;

// NeoPixel breathing interval
const unsigned long BREATH_INTERVAL = 30;
const unsigned long BREATH_PERIOD = 4000;

// Purple color
const int PURPLE_RED = 120;
const int PURPLE_BLUE = 255;

// Breathing brightness range
const int MIN_BRIGHTNESS = 15;
const int MAX_BRIGHTNESS = 180;

// ========================================
// 5. SENSOR DATA
// ========================================

float temperature = NAN;
float humidity = NAN;

int lightValue = 0;

bool dhtValid = false;

// ========================================
// 6. TIMER VARIABLES
// ========================================

unsigned long lastDHTTime = 0;
unsigned long lastLightTime = 0;
unsigned long lastSendTime = 0;
unsigned long lastBreathTime = 0;

// Mode and debounced switch state. All interaction is polled; no ISR is used.
enum BallMode { POWER_OFF_MODE, HOME_MODE, FORTUNE_SPINNING, FORTUNE_RESULT, LIE_MODE, ADVICE_MODE };
BallMode ballMode = POWER_OFF_MODE;
bool lastFortuneReading = HIGH;
bool lastHomeReading = HIGH;
bool lastLieReading = HIGH;
bool lastAdviceReading = HIGH;
bool stableFortuneState = HIGH;
bool stableHomeState = HIGH;
bool stableLieState = HIGH;
bool stableAdviceState = HIGH;
unsigned long lastFortuneChange = 0;
unsigned long lastHomeChange = 0;
unsigned long homePressStarted = 0;
bool homeHoldTracking = false;
bool homeLongPressHandled = false;
unsigned long lastLieChange = 0;
unsigned long lastAdviceChange = 0;
unsigned long lastSpinStep = 0;
unsigned long lastBuzzerStep = 0;
uint8_t spinPosition = 0;
uint8_t spinStepCount = 0;
uint8_t buzzerStep = 0;
char serialCommandBuffer[24];
uint8_t serialCommandLength = 0;
const unsigned long SWITCH_DEBOUNCE_MS = 35;
const unsigned long HOME_TOGGLE_HOLD_MS = 2000;
const unsigned long SPIN_STEP_MS = 75;

const int MOTOR_SPEED = 190;

// ========================================
// 7. NEO PIXEL BREATHING EFFECT
// ========================================

void updateBreathingEffect() {

    // HOME and unfinished modes breathe; Fortune owns the pixels while spinning/resulting.
    if (ballMode == POWER_OFF_MODE || ballMode == FORTUNE_SPINNING || ballMode == FORTUNE_RESULT) return;

    unsigned long currentTime = millis();

    if (currentTime - lastBreathTime < BREATH_INTERVAL) {
        return;
    }

    lastBreathTime = currentTime;

    // Calculate breathing phase
    unsigned long phase = currentTime % BREATH_PERIOD;
    unsigned long halfPeriod = BREATH_PERIOD / 2;

    int brightness;

    if (phase < halfPeriod) {

        brightness = MIN_BRIGHTNESS +
            (MAX_BRIGHTNESS - MIN_BRIGHTNESS)
            * phase / halfPeriod;

    } else {

        brightness = MIN_BRIGHTNESS +
            (MAX_BRIGHTNESS - MIN_BRIGHTNESS)
            * (BREATH_PERIOD - phase) / halfPeriod;
    }

    // Apply purple color to all pixels
    int red = PURPLE_RED * brightness / 255;
    int blue = PURPLE_BLUE * brightness / 255;

    for (int i = 0; i < NUM_PIXELS; i++) {

        pixels.setPixelColor(
            i,
            pixels.Color(red, 0, blue, 0)
        );
    }

    pixels.show();
}

void setAllPixels(uint8_t red, uint8_t green, uint8_t blue) {
    for (int i = 0; i < NUM_PIXELS; i++) pixels.setPixelColor(i, pixels.Color(red, green, blue, 0));
    pixels.show();
}

void stopMotor() {
    analogWrite(MOTOR_PWMA_PIN, 0);
    digitalWrite(MOTOR_STBY_PIN, LOW);
}

void startMotor() {
    digitalWrite(MOTOR_STBY_PIN, HIGH);
    digitalWrite(MOTOR_AIN1_PIN, HIGH);
    digitalWrite(MOTOR_AIN2_PIN, LOW);
    analogWrite(MOTOR_PWMA_PIN, MOTOR_SPEED);
}

void startFortune() {
    if (ballMode == POWER_OFF_MODE || ballMode == FORTUNE_SPINNING) return;
    stopMotor();
    noTone(BUZZER_PIN);
    ballMode = FORTUNE_SPINNING;
    spinPosition = 0;
    spinStepCount = 0;
    lastSpinStep = millis();
    pixels.clear();
    pixels.setPixelColor(spinPosition, pixels.Color(180, 70, 255, 0));
    pixels.show();
    startMotor();
    Serial.println("FORTUNE,START");
}

void activateHome() {
    ballMode = HOME_MODE;
    lastBreathTime = millis() - BREATH_INTERVAL;
    stopMotor();
    noTone(BUZZER_PIN);
    pixels.clear();
    pixels.show();
    Serial.println("MODE,HOME");
}

void powerOff() {
    ballMode = POWER_OFF_MODE;
    stopMotor();
    noTone(BUZZER_PIN);
    pixels.clear();
    pixels.show();
    Serial.println("MODE,OFF");
}

void returnHome() {
    if (ballMode == POWER_OFF_MODE) return;
    bool changed = ballMode != HOME_MODE;
    ballMode = HOME_MODE;
    stopMotor();
    noTone(BUZZER_PIN);
    pixels.clear();
    pixels.show();
    if (changed) Serial.println("MODE,HOME");
}

void selectPlaceholderMode(BallMode mode, const char *name) {
    if (ballMode == POWER_OFF_MODE || ballMode == mode) return;
    ballMode = mode;
    stopMotor();
    noTone(BUZZER_PIN);
    pixels.clear();
    pixels.show();
    Serial.print("MODE,");
    Serial.println(name);
}

void finishFortune() {
    ballMode = FORTUNE_RESULT;
    stopMotor();
    setAllPixels(PURPLE_RED, 0, PURPLE_BLUE);
    buzzerStep = 0;
    lastBuzzerStep = millis();
    tone(BUZZER_PIN, 784, 105);
    Serial.println("FORTUNE,DONE");
}

void updateFortune() {
    if (ballMode != FORTUNE_SPINNING) return;
    unsigned long now = millis();
    if (now - lastSpinStep < SPIN_STEP_MS) return;
    lastSpinStep = now;
    spinStepCount++;
    if (spinStepCount >= NUM_PIXELS * 2) {
        finishFortune();
        return;
    }
    pixels.clear();
    spinPosition = spinStepCount % NUM_PIXELS;
    pixels.setPixelColor(spinPosition, pixels.Color(180, 70, 255, 0));
    pixels.show();
}

void updateBuzzer() {
    // Three rising chime notes with a longer, rounded final note: "pyo-ro-rong".
    static const unsigned int notes[] = {784, 1047, 1568};
    static const unsigned int durations[] = {105, 145, 320};
    static const unsigned int gaps[] = {38, 28, 0};
    const uint8_t noteCount = sizeof(notes) / sizeof(notes[0]);
    if (ballMode != FORTUNE_RESULT || buzzerStep >= noteCount) return;
    unsigned long now = millis();
    if (now - lastBuzzerStep < durations[buzzerStep] + gaps[buzzerStep]) return;
    buzzerStep++;
    if (buzzerStep < noteCount) {
        lastBuzzerStep = now;
        tone(BUZZER_PIN, notes[buzzerStep], durations[buzzerStep]);
    } else {
        noTone(BUZZER_PIN);
    }
}

void handleSerialCommands() {
    while (Serial.available()) {
        char incoming = static_cast<char>(Serial.read());
        if (incoming == '\n' || incoming == '\r') {
            if (serialCommandLength == 0) continue;
            serialCommandBuffer[serialCommandLength] = '\0';
            if (strcmp(serialCommandBuffer, "CMD,FORTUNE") == 0) startFortune();
            else if (strcmp(serialCommandBuffer, "CMD,HOME") == 0) returnHome();
            else if (strcmp(serialCommandBuffer, "CMD,LIE") == 0) selectPlaceholderMode(LIE_MODE, "LIE");
            else if (strcmp(serialCommandBuffer, "CMD,ADVICE") == 0) selectPlaceholderMode(ADVICE_MODE, "ADVICE");
            else if (strcmp(serialCommandBuffer, "CMD,STATE") == 0) {
                if (ballMode == POWER_OFF_MODE) Serial.println("STATE,OFF");
                else if (ballMode == HOME_MODE) Serial.println("STATE,HOME");
                else if (ballMode == FORTUNE_SPINNING) Serial.println("STATE,FORTUNE,SPINNING");
                else if (ballMode == FORTUNE_RESULT) Serial.println("STATE,FORTUNE,RESULT");
                else if (ballMode == LIE_MODE) Serial.println("STATE,LIE");
                else Serial.println("STATE,ADVICE");
            }
            serialCommandLength = 0;
        } else if (serialCommandLength < sizeof(serialCommandBuffer) - 1) {
            serialCommandBuffer[serialCommandLength++] = incoming;
        } else {
            serialCommandLength = 0;
        }
    }
}

void updateSwitches() {
    unsigned long now = millis();
    bool reading = digitalRead(SWITCH_FORTUNE_PIN);
    if (reading != lastFortuneReading) { lastFortuneChange = now; lastFortuneReading = reading; }
    if (now - lastFortuneChange >= SWITCH_DEBOUNCE_MS && reading != stableFortuneState) {
        stableFortuneState = reading;
        if (stableFortuneState == LOW) startFortune();
    }

    reading = digitalRead(SWITCH_LIE_PIN);
    if (reading != lastLieReading) { lastLieChange = now; lastLieReading = reading; }
    if (now - lastLieChange >= SWITCH_DEBOUNCE_MS && reading != stableLieState) {
        stableLieState = reading;
        if (stableLieState == LOW) selectPlaceholderMode(LIE_MODE, "LIE");
    }

    reading = digitalRead(SWITCH_ADVICE_PIN);
    if (reading != lastAdviceReading) { lastAdviceChange = now; lastAdviceReading = reading; }
    if (now - lastAdviceChange >= SWITCH_DEBOUNCE_MS && reading != stableAdviceState) {
        stableAdviceState = reading;
        if (stableAdviceState == LOW) selectPlaceholderMode(ADVICE_MODE, "ADVICE");
    }

    reading = digitalRead(SWITCH_HOME_PIN);
    if (reading != lastHomeReading) { lastHomeChange = now; lastHomeReading = reading; }
    if (now - lastHomeChange >= SWITCH_DEBOUNCE_MS && reading != stableHomeState) {
        stableHomeState = reading;
        if (stableHomeState == LOW) {
            homePressStarted = now;
            homeHoldTracking = true;
            homeLongPressHandled = false;
            if (ballMode != POWER_OFF_MODE) returnHome();
        } else {
            homeHoldTracking = false;
            homeLongPressHandled = false;
        }
    }
    if (stableHomeState == LOW && homeHoldTracking && !homeLongPressHandled &&
        now - homePressStarted >= HOME_TOGGLE_HOLD_MS) {
        homeLongPressHandled = true;
        if (ballMode == POWER_OFF_MODE) activateHome();
        else powerOff();
    }
}

// ========================================
// 8. READ DHT22
// ========================================

void readDHTSensor() {

    unsigned long currentTime = millis();

    if (currentTime - lastDHTTime < DHT_INTERVAL) {
        return;
    }

    lastDHTTime = currentTime;

    float newTemperature = dht.readTemperature();
    float newHumidity = dht.readHumidity();

    if (isnan(newTemperature) || isnan(newHumidity)) {

        dhtValid = false;

        Serial.println("ERROR,DHT");

        return;
    }

    temperature = newTemperature;
    humidity = newHumidity;

    dhtValid = true;
}

// ========================================
// 9. READ LIGHT SENSOR
// ========================================

void readLightSensor() {

    unsigned long currentTime = millis();

    if (currentTime - lastLightTime < LIGHT_INTERVAL) {
        return;
    }

    lastLightTime = currentTime;

    lightValue = analogRead(LIGHT_SENSOR_PIN);
}

// ========================================
// 10. SEND DATA TO PC
// ========================================

void sendSensorData() {

    unsigned long currentTime = millis();

    if (currentTime - lastSendTime < SEND_INTERVAL) {
        return;
    }

    lastSendTime = currentTime;

    if (!dhtValid) {
        return;
    }

    // Data format:
    // HOME,temperature,humidity,light

    Serial.print("HOME,");

    Serial.print(temperature, 1);
    Serial.print(",");

    Serial.print(humidity, 1);
    Serial.print(",");

    Serial.println(lightValue);
}

// ========================================
// 11. SETUP
// ========================================

void setup() {

    // UART communication with PC
    Serial.begin(9600);

    pinMode(SWITCH_FORTUNE_PIN, INPUT_PULLUP);
    pinMode(SWITCH_HOME_PIN, INPUT_PULLUP);
    pinMode(SWITCH_LIE_PIN, INPUT_PULLUP);
    pinMode(SWITCH_ADVICE_PIN, INPUT_PULLUP);
    pinMode(MOTOR_PWMA_PIN, OUTPUT);
    pinMode(MOTOR_AIN1_PIN, OUTPUT);
    pinMode(MOTOR_AIN2_PIN, OUTPUT);
    pinMode(MOTOR_STBY_PIN, OUTPUT);
    pinMode(BUZZER_PIN, OUTPUT);
    stopMotor();

    // Initialize DHT22
    dht.begin();

    // Initialize light sensor
    lightValue = analogRead(LIGHT_SENSOR_PIN);

    // Initialize NeoPixel
    pixels.begin();
    pixels.clear();
    pixels.show();

    // NeoPixel remains off until HOME is held to activate the device.
    Serial.println("READY,OFF");

    lastDHTTime = millis();
    lastLightTime = millis();
    lastSendTime = millis();
    lastBreathTime = millis();
    lastFortuneReading = stableFortuneState = digitalRead(SWITCH_FORTUNE_PIN);
    lastHomeReading = stableHomeState = digitalRead(SWITCH_HOME_PIN);
    if (stableHomeState == LOW) {
        homePressStarted = millis();
        homeHoldTracking = true;
    }
    lastLieReading = stableLieState = digitalRead(SWITCH_LIE_PIN);
    lastAdviceReading = stableAdviceState = digitalRead(SWITCH_ADVICE_PIN);
}

// ========================================
// 12. LOOP
// ========================================

void loop() {

    handleSerialCommands();
    updateSwitches();
    updateFortune();
    updateBuzzer();

    // 1. Purple breathing effect
    updateBreathingEffect();

    // 2. Read temperature and humidity
    readDHTSensor();

    // 3. Read light sensor
    readLightSensor();

    // 4. Send sensor data to PC
    if (ballMode == HOME_MODE) sendSensorData();
}
