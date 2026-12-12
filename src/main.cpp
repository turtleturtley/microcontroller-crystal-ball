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

// ========================================
// 7. NEO PIXEL BREATHING EFFECT
// ========================================

void updateBreathingEffect() {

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

    // Initialize DHT22
    dht.begin();

    // Initialize light sensor
    lightValue = analogRead(LIGHT_SENSOR_PIN);

    // Initialize NeoPixel
    pixels.begin();
    pixels.clear();
    pixels.show();

    // Enter HOME mode
    Serial.println("READY,HOME");

    lastDHTTime = millis();
    lastLightTime = millis();
    lastSendTime = millis();
    lastBreathTime = millis();
}

// ========================================
// 12. LOOP
// ========================================

void loop() {

    // 1. Purple breathing effect
    updateBreathingEffect();

    // 2. Read temperature and humidity
    readDHTSensor();

    // 3. Read light sensor
    readLightSensor();

    // 4. Send sensor data to PC
    sendSensorData();
}
