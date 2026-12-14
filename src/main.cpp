#include <Arduino.h>
#include <Adafruit_NeoPixel.h>
#include <DHT.h>
#include <avr/interrupt.h>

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
const unsigned int SERVO_HOME_PULSE_TICKS = 1200; // 약 4~5° (기본)
const unsigned int LIE_SERVO_PULSE_TICKS  = 3156; // 약 92° (거짓말 탐지)
const unsigned int SERVO_FRAME_TICKS = 40000; // 20 ms at Timer1's 0.5 us tick.
const unsigned long SERVO_MOVE_TIME_MS = 2000;
const bool SERVO_RELEASE_AFTER_MOVE = true;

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
volatile bool lieServoPulseHigh = false;
volatile unsigned int lieServoPulseTicks = SERVO_HOME_PULSE_TICKS;
volatile uint32_t lieServoLastLowAtMicros = 0;
bool lieServoMoveActive = false;
bool lieServoMoveTowardLie = false;
bool lieServoAtLiePosition = false;
unsigned long lieServoMoveStartedAt = 0;

// ========================================
// 6. TIMER VARIABLES
// ========================================

unsigned long lastDHTTime = 0;
unsigned long lastLightTime = 0;
unsigned long lastSendTime = 0;
unsigned long lastBreathTime = 0;

// Mode and debounced switch state. All interaction is polled; no ISR is used.
enum BallMode { POWER_OFF_MODE, HOME_MODE, FORTUNE_SPINNING, FORTUNE_RESULT, LIE_MODE, LIE_RESULT_TRUTH, LIE_RESULT_LIAR, ADVICE_MODE, ADVICE_SPINNING, ADVICE_RESULT };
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
bool lieTestActive = false;
float lieBaselineTemperature = NAN;
float lieBaselineHumidity = NAN;
float lieMaxTemperatureDelta = 0;
float lieMaxHumidityDelta = 0;
uint8_t lieSampleCount = 0;
uint8_t liePixelPosition = 0;
uint8_t lieDrumBeatIndex = 0;
unsigned long lieTestStarted = 0;
unsigned long lieLastDHTTimeSeen = 0;
unsigned long lieLastPixelStep = 0;
unsigned long lieNextDrumBeat = 0;
char serialCommandBuffer[24];
uint8_t serialCommandLength = 0;
const unsigned long SWITCH_DEBOUNCE_MS = 35;
const unsigned long HOME_TOGGLE_HOLD_MS = 2000;
const unsigned long SPIN_STEP_MS = 75;
const unsigned long LIE_TEST_DURATION_MS = 4000;
const unsigned long LIE_PIXEL_STEP_MS = 75;
const unsigned long LIE_DRUM_BEAT_MS = 125;
const float LIE_TEMP_DELTA_THRESHOLD = 0.2f;
const float LIE_HUMIDITY_DELTA_THRESHOLD = 1.0f;

const int MOTOR_SPEED = 190;
const uint8_t MIN_PERSON_AWAY_BRIGHTNESS = 8;
const float PERSON_DETECTION_DISTANCE_CM = 100.0f;
const unsigned long ULTRASONIC_INTERVAL_MS = 150;
const unsigned long ULTRASONIC_TIMEOUT_US = 18000UL;
uint8_t potentiometerBrightness = 255;
uint8_t neoPixelBrightness = MIN_PERSON_AWAY_BRIGHTNESS;
bool personNearby = false;
unsigned long lastUltrasonicRead = 0;
unsigned long lastPotentiometerRead = 0;
const unsigned long POTENTIOMETER_INTERVAL_MS = 50;

void beginPixelFrame() {
    // Normalize the previous frame before drawing fresh, unscaled color values.
    pixels.setBrightness(255);
}

void showPixelFrame() {
    // Keep NeoPixel's interrupt blackout inside the servo's LOW pulse interval.
    uint8_t oldSREG = SREG;
    cli();
    bool servoRunning = (TIMSK1 & _BV(OCIE1A)) != 0;
    bool pulseHigh = lieServoPulseHigh;
    uint32_t lowEdgeAt = lieServoLastLowAtMicros;
    SREG = oldSREG;

    if (servoRunning) {
        if (pulseHigh) {
            while (lieServoPulseHigh) {}
            oldSREG = SREG;
            cli();
            lowEdgeAt = lieServoLastLowAtMicros;
            SREG = oldSREG;
        }
        while ((uint32_t)(micros() - lowEdgeAt) < 1000UL) {}
    }

    pixels.setBrightness(neoPixelBrightness);
    pixels.show();
}

void updateUltrasonicPresence() {
    unsigned long now = millis();
    if (now - lastUltrasonicRead < ULTRASONIC_INTERVAL_MS) return;
    lastUltrasonicRead = now;

    digitalWrite(TRIG_PIN, LOW);
    delayMicroseconds(2);
    digitalWrite(TRIG_PIN, HIGH);
    delayMicroseconds(10);
    digitalWrite(TRIG_PIN, LOW);

    unsigned long echoDuration = pulseIn(ECHO_PIN, HIGH, ULTRASONIC_TIMEOUT_US);
    bool detected = echoDuration > 0 && (echoDuration / 58.0f) <= PERSON_DETECTION_DISTANCE_CM;
    personNearby = detected;
}

void updatePixelBrightness() {
    unsigned long now = millis();
    if (now - lastPotentiometerRead >= POTENTIOMETER_INTERVAL_MS) {
        lastPotentiometerRead = now;
        potentiometerBrightness = map(analogRead(POTENTIOMETER_PIN), 0, 1023, 8, 255);
    }

    uint8_t targetBrightness = personNearby ? potentiometerBrightness : MIN_PERSON_AWAY_BRIGHTNESS;
    if (targetBrightness == neoPixelBrightness) return;
    neoPixelBrightness = targetBrightness;
    // Rescale the current frame immediately when distance or the knob setting changes.
    showPixelFrame();
}

// ========================================
// 7. NEO PIXEL BREATHING EFFECT
// ========================================

void updateBreathingEffect() {

    // Lie results and all animated effects own the pixels while active.
    if (ballMode == POWER_OFF_MODE || ballMode == FORTUNE_SPINNING || ballMode == FORTUNE_RESULT ||
        ballMode == ADVICE_SPINNING || ballMode == ADVICE_RESULT ||
        ballMode == LIE_RESULT_TRUTH || ballMode == LIE_RESULT_LIAR || lieTestActive) return;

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

    // HOME breathes purple, Lie mode yellow, and Advice mode sky blue.
    int baseRed = ballMode == LIE_MODE ? 255 : (ballMode == ADVICE_MODE ? 0 : PURPLE_RED);
    int baseGreen = ballMode == LIE_MODE ? 170 : (ballMode == ADVICE_MODE ? 190 : 0);
    int baseBlue = ballMode == LIE_MODE ? 0 : (ballMode == ADVICE_MODE ? 255 : PURPLE_BLUE);
    int red = baseRed * brightness / 255;
    int green = baseGreen * brightness / 255;
    int blue = baseBlue * brightness / 255;

    beginPixelFrame();
    for (int i = 0; i < NUM_PIXELS; i++) {

        pixels.setPixelColor(
            i,
            pixels.Color(red, green, blue, 0)
        );
    }

    showPixelFrame();
}

void setAllPixels(uint8_t red, uint8_t green, uint8_t blue) {
    beginPixelFrame();
    for (int i = 0; i < NUM_PIXELS; i++) pixels.setPixelColor(i, pixels.Color(red, green, blue, 0));
    showPixelFrame();
}

void stopMotor() {
    analogWrite(MOTOR_PWMA_PIN, 0);
    digitalWrite(MOTOR_STBY_PIN, LOW);
}

// Timer1 gives the servo stable 50 Hz pulses without blocking sensor or mode handling.
void startLieServoSignal(unsigned int pulseTicks) {
    uint8_t oldSREG = SREG;
    cli();
    lieServoPulseTicks = pulseTicks;
    lieServoLastLowAtMicros = 0;
    pinMode(SERVO_PIN, OUTPUT);
    digitalWrite(SERVO_PIN, HIGH);
    lieServoPulseHigh = true;
    TCCR1A = 0;
    TCCR1B = 0;
    TCNT1 = 0;
    OCR1A = pulseTicks;
    TIFR1 = _BV(OCF1A);
    TIMSK1 |= _BV(OCIE1A);
    TCCR1B = _BV(CS11); // Timer1 prescaler 8.
    SREG = oldSREG;
}

void stopLieServoSignal() {
    uint8_t oldSREG = SREG;
    cli();
    TIMSK1 &= ~_BV(OCIE1A);
    TCCR1B = 0;
    lieServoPulseHigh = false;
    pinMode(SERVO_PIN, OUTPUT);
    digitalWrite(SERVO_PIN, LOW); // Keep the servo signal quiet instead of letting D11 float.
    SREG = oldSREG;
}

void setLieServoEnabled(bool enabled) {
    if (enabled) {
        lieServoMoveActive = true;
        lieServoMoveTowardLie = true;
        lieServoAtLiePosition = false;
        lieServoMoveStartedAt = millis();
        startLieServoSignal(LIE_SERVO_PULSE_TICKS);
    } else {
        // Always re-command HOME so manual horn movement or a reboot cannot
        // leave the servo physically at the lie position while software thinks it is home.
        lieServoMoveActive = true;
        lieServoMoveTowardLie = false;
        lieServoAtLiePosition = false;
        lieServoMoveStartedAt = millis();
        startLieServoSignal(SERVO_HOME_PULSE_TICKS);
    }
}

ISR(TIMER1_COMPA_vect) {
    if (lieServoPulseHigh) {
        digitalWrite(SERVO_PIN, LOW);
        lieServoPulseHigh = false;
        lieServoLastLowAtMicros = micros();
        OCR1A += SERVO_FRAME_TICKS - lieServoPulseTicks;
    } else {
        digitalWrite(SERVO_PIN, HIGH);
        lieServoPulseHigh = true;
        OCR1A += lieServoPulseTicks;
    }
}

void updateLieServoOneShot() {
    if (lieServoMoveActive && millis() - lieServoMoveStartedAt >= SERVO_MOVE_TIME_MS) {
        lieServoAtLiePosition = lieServoMoveTowardLie;
        lieServoMoveActive = false;
        if (SERVO_RELEASE_AFTER_MOVE) stopLieServoSignal();
    }
}

void silenceBuzzer() {
    noTone(BUZZER_PIN);
    // Hi-Z prevents an inverted/active-low buzzer module from chirping at idle.
    pinMode(BUZZER_PIN, INPUT);
}

void playBuzzerTone(unsigned int frequency, unsigned long durationMs) {
    pinMode(BUZZER_PIN, OUTPUT);
    tone(BUZZER_PIN, frequency, durationMs);
}

void startMotor() {
    digitalWrite(MOTOR_STBY_PIN, HIGH);
    digitalWrite(MOTOR_AIN1_PIN, HIGH);
    digitalWrite(MOTOR_AIN2_PIN, LOW);
    analogWrite(MOTOR_PWMA_PIN, MOTOR_SPEED);
}

void startFortune() {
    if (ballMode == POWER_OFF_MODE || ballMode == FORTUNE_SPINNING) return;
    setLieServoEnabled(false);
    lieTestActive = false;
    stopMotor();
    silenceBuzzer();
    ballMode = FORTUNE_SPINNING;
    spinPosition = 0;
    spinStepCount = 0;
    lastSpinStep = millis();
    beginPixelFrame();
    pixels.clear();
    pixels.setPixelColor(spinPosition, pixels.Color(180, 70, 255, 0));
    showPixelFrame();
    startMotor();
    Serial.println("FORTUNE,START");
}

void selectPlaceholderMode(BallMode mode, const char *name);

void startAdvice() {
    if (ballMode != ADVICE_MODE) return;
    setLieServoEnabled(false);
    lieTestActive = false;
    stopMotor();
    silenceBuzzer();
    ballMode = ADVICE_SPINNING;
    spinPosition = 0;
    spinStepCount = 0;
    lastSpinStep = millis();
    beginPixelFrame();
    pixels.clear();
    pixels.setPixelColor(spinPosition, pixels.Color(0, 190, 255, 0));
    showPixelFrame();
    startMotor();
    Serial.println("ADVICE,START");
}

void selectAdviceMode() {
    if (ballMode == POWER_OFF_MODE) {
        Serial.println("MODE,OFF");
        return;
    }
    if (ballMode == ADVICE_MODE) {
        startAdvice();
        return;
    }
    if (ballMode == ADVICE_RESULT) {
        selectPlaceholderMode(ADVICE_MODE, "ADVICE");
        return;
    }
    selectPlaceholderMode(ADVICE_MODE, "ADVICE");
}

void activateHome() {
    setLieServoEnabled(false);
    lieTestActive = false;
    ballMode = HOME_MODE;
    lastBreathTime = millis() - BREATH_INTERVAL;
    stopMotor();
    silenceBuzzer();
    beginPixelFrame();
    pixels.clear();
    showPixelFrame();
    Serial.println("MODE,HOME");
}

void powerOff() {
    setLieServoEnabled(false);
    lieTestActive = false;
    ballMode = POWER_OFF_MODE;
    stopMotor();
    silenceBuzzer();
    beginPixelFrame();
    pixels.clear();
    showPixelFrame();
    Serial.println("MODE,OFF");
}

void returnHome() {
    if (ballMode == POWER_OFF_MODE) return;
    setLieServoEnabled(false);
    lieTestActive = false;
    bool changed = ballMode != HOME_MODE;
    ballMode = HOME_MODE;
    stopMotor();
    silenceBuzzer();
    beginPixelFrame();
    pixels.clear();
    showPixelFrame();
    if (changed) Serial.println("MODE,HOME");
}

void selectPlaceholderMode(BallMode mode, const char *name) {
    if (ballMode == POWER_OFF_MODE || ballMode == mode) return;
    lieTestActive = false;
    setLieServoEnabled(mode == LIE_MODE);
    ballMode = mode;
    stopMotor();
    silenceBuzzer();
    beginPixelFrame();
    pixels.clear();
    showPixelFrame();
    Serial.print("MODE,");
    Serial.println(name);
}

void startLieTest() {
    if (ballMode != LIE_MODE || lieTestActive) return;
    if (!dhtValid) {
        Serial.println("LIE,ERROR,SENSOR");
        return;
    }
    // The hand is already on the sensor: use the reading at this second press.
    lieBaselineTemperature = temperature;
    lieBaselineHumidity = humidity;
    lieMaxTemperatureDelta = 0;
    lieMaxHumidityDelta = 0;
    lieSampleCount = 0;
    lieLastDHTTimeSeen = lastDHTTime;
    lieTestStarted = millis();
    lieNextDrumBeat = lieTestStarted;
    lieLastPixelStep = lieTestStarted;
    liePixelPosition = 0;
    lieDrumBeatIndex = 0;
    lieTestActive = true;
    silenceBuzzer();
    startMotor();
    Serial.println("LIE,MEASURING");
}

void finishLieTest() {
    lieTestActive = false;
    stopMotor();
    silenceBuzzer();
    if (lieSampleCount == 0) {
        ballMode = LIE_MODE;
        Serial.println("LIE,ERROR,SENSOR");
        return;
    }
    bool isLiar = lieMaxTemperatureDelta >= LIE_TEMP_DELTA_THRESHOLD ||
                  lieMaxHumidityDelta >= LIE_HUMIDITY_DELTA_THRESHOLD;
    ballMode = isLiar ? LIE_RESULT_LIAR : LIE_RESULT_TRUTH;
    Serial.print("LIE,DATA,");
    Serial.print(lieBaselineTemperature, 1); Serial.print(',');
    Serial.print(lieBaselineHumidity, 1); Serial.print(',');
    Serial.print(lieMaxTemperatureDelta, 1); Serial.print(',');
    Serial.print(lieMaxHumidityDelta, 1); Serial.print(',');
    Serial.println(lieSampleCount);
    buzzerStep = 0;
    lastBuzzerStep = millis();
    if (isLiar) {
        setAllPixels(255, 0, 0);
        playBuzzerTone(1100, 90);
        Serial.println("LIE,RESULT,LIAR");
    } else {
        setAllPixels(0, 255, 0);
        playBuzzerTone(1319, 110);
        Serial.println("LIE,RESULT,TRUTH");
    }
}

void updateLieTest() {
    if (!lieTestActive) return;
    unsigned long now = millis();

    if (lastDHTTime != lieLastDHTTimeSeen) {
        lieLastDHTTimeSeen = lastDHTTime;
        if (dhtValid) {
            float temperatureDelta = temperature - lieBaselineTemperature;
            float humidityDelta = humidity - lieBaselineHumidity;
            if (temperatureDelta < 0) temperatureDelta = -temperatureDelta;
            if (humidityDelta < 0) humidityDelta = -humidityDelta;
            if (temperatureDelta > lieMaxTemperatureDelta) lieMaxTemperatureDelta = temperatureDelta;
            if (humidityDelta > lieMaxHumidityDelta) lieMaxHumidityDelta = humidityDelta;
            lieSampleCount++;
        }
    }

    if (now >= lieNextDrumBeat) {
        playBuzzerTone((lieDrumBeatIndex % 2) ? 260 : 220, 80);
        lieDrumBeatIndex++;
        lieNextDrumBeat += LIE_DRUM_BEAT_MS;
    }

    if (now - lieTestStarted >= LIE_TEST_DURATION_MS) finishLieTest();
}

void updateLieAnimation() {
    if (!lieTestActive || ballMode != LIE_MODE) return;
    unsigned long now = millis();
    if (now - lieLastPixelStep < LIE_PIXEL_STEP_MS) return;
    lieLastPixelStep = now;
    beginPixelFrame();
    pixels.clear();
    liePixelPosition = (liePixelPosition + 1) % NUM_PIXELS;
    pixels.setPixelColor(liePixelPosition, pixels.Color(255, 170, 0, 0));
    showPixelFrame();
}

void finishFortune() {
    ballMode = FORTUNE_RESULT;
    stopMotor();
    setAllPixels(PURPLE_RED, 0, PURPLE_BLUE);
    buzzerStep = 0;
    lastBuzzerStep = millis();
    playBuzzerTone(784, 105);
    Serial.println("FORTUNE,DONE");
}

void finishAdvice() {
    ballMode = ADVICE_RESULT;
    stopMotor();
    setAllPixels(0, 190, 255);
    buzzerStep = 0;
    lastBuzzerStep = millis();
    playBuzzerTone(659, 110);
    Serial.println("ADVICE,DONE");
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
    beginPixelFrame();
    pixels.clear();
    spinPosition = spinStepCount % NUM_PIXELS;
    pixels.setPixelColor(spinPosition, pixels.Color(180, 70, 255, 0));
    showPixelFrame();
}

void updateAdvice() {
    if (ballMode != ADVICE_SPINNING) return;
    unsigned long now = millis();
    if (now - lastSpinStep < SPIN_STEP_MS) return;
    lastSpinStep = now;
    spinStepCount++;
    if (spinStepCount >= NUM_PIXELS * 2) {
        finishAdvice();
        return;
    }
    beginPixelFrame();
    pixels.clear();
    spinPosition = spinStepCount % NUM_PIXELS;
    pixels.setPixelColor(spinPosition, pixels.Color(0, 190, 255, 0));
    showPixelFrame();
}

void updateBuzzer() {
    static const unsigned int fortuneNotes[] = {784, 1047, 1568};
    static const unsigned int fortuneDurations[] = {105, 145, 320};
    static const unsigned int fortuneGaps[] = {38, 28, 0};
    static const unsigned int truthNotes[] = {1319, 1760};
    static const unsigned int truthDurations[] = {110, 300};
    static const unsigned int truthGaps[] = {30, 0};
    // Gentle rising C-major arpeggio for the advice result.
    static const unsigned int adviceNotes[] = {659, 784, 1047};
    static const unsigned int adviceDurations[] = {110, 130, 260};
    static const unsigned int adviceGaps[] = {45, 40, 0};
    // A short stepped-down then rising siren: "애앵~".
    static const unsigned int liarNotes[] = {1100, 1000, 900, 800, 700, 650, 700, 800, 900};
    static const unsigned int liarDurations[] = {90, 90, 90, 100, 120, 180, 140, 140, 240};
    static const unsigned int liarGaps[] = {0, 0, 0, 0, 0, 0, 0, 0, 0};
    const unsigned int *notes = NULL;
    const unsigned int *durations = NULL;
    const unsigned int *gaps = NULL;
    uint8_t noteCount = 0;

    if (ballMode == FORTUNE_RESULT) {
        notes = fortuneNotes; durations = fortuneDurations; gaps = fortuneGaps; noteCount = 3;
    } else if (ballMode == LIE_RESULT_TRUTH) {
        notes = truthNotes; durations = truthDurations; gaps = truthGaps; noteCount = 2;
    } else if (ballMode == LIE_RESULT_LIAR) {
        notes = liarNotes; durations = liarDurations; gaps = liarGaps; noteCount = 9;
    } else if (ballMode == ADVICE_RESULT) {
        notes = adviceNotes; durations = adviceDurations; gaps = adviceGaps; noteCount = 3;
    } else {
        return;
    }

    if (buzzerStep >= noteCount) return;
    unsigned long now = millis();
    if (now - lastBuzzerStep < durations[buzzerStep] + gaps[buzzerStep]) return;
    buzzerStep++;
    if (buzzerStep < noteCount) {
        lastBuzzerStep = now;
        playBuzzerTone(notes[buzzerStep], durations[buzzerStep]);
    } else {
        silenceBuzzer();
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
            else if (strcmp(serialCommandBuffer, "CMD,LIE") == 0) {
                if (ballMode == LIE_MODE) startLieTest();
                else selectPlaceholderMode(LIE_MODE, "LIE");
            }
            else if (strcmp(serialCommandBuffer, "CMD,ADVICE") == 0) selectAdviceMode();
            else if (strcmp(serialCommandBuffer, "CMD,STATE") == 0) {
                if (ballMode == POWER_OFF_MODE) Serial.println("STATE,OFF");
                else if (ballMode == HOME_MODE) Serial.println("STATE,HOME");
                else if (ballMode == FORTUNE_SPINNING) Serial.println("STATE,FORTUNE,SPINNING");
                else if (ballMode == FORTUNE_RESULT) Serial.println("STATE,FORTUNE,RESULT");
                else if (ballMode == LIE_MODE && lieTestActive) Serial.println("STATE,LIE,MEASURING");
                else if (ballMode == LIE_MODE) Serial.println("STATE,LIE");
                else if (ballMode == LIE_RESULT_TRUTH) Serial.println("STATE,LIE,TRUTH");
                else if (ballMode == LIE_RESULT_LIAR) Serial.println("STATE,LIE,LIAR");
                else if (ballMode == ADVICE_SPINNING) Serial.println("STATE,ADVICE,SPINNING");
                else if (ballMode == ADVICE_RESULT) Serial.println("STATE,ADVICE,RESULT");
                else if (ballMode == ADVICE_MODE) Serial.println("STATE,ADVICE");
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
        if (stableLieState == LOW) {
            if (ballMode == LIE_MODE) startLieTest();
            else selectPlaceholderMode(LIE_MODE, "LIE");
        }
    }

    reading = digitalRead(SWITCH_ADVICE_PIN);
    if (reading != lastAdviceReading) { lastAdviceChange = now; lastAdviceReading = reading; }
    if (now - lastAdviceChange >= SWITCH_DEBOUNCE_MS && reading != stableAdviceState) {
        stableAdviceState = reading;
        if (stableAdviceState == LOW) selectAdviceMode();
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
    pinMode(TRIG_PIN, OUTPUT);
    pinMode(ECHO_PIN, INPUT);
    pinMode(POTENTIOMETER_PIN, INPUT);
    digitalWrite(TRIG_PIN, LOW);
    silenceBuzzer();
    stopMotor();

    // Initialize DHT22
    dht.begin();

    // Initialize light sensor
    lightValue = analogRead(LIGHT_SENSOR_PIN);

    // Initialize NeoPixel
    pixels.begin();
    potentiometerBrightness = map(analogRead(POTENTIOMETER_PIN), 0, 1023, 8, 255);
    pixels.setBrightness(neoPixelBrightness);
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
    updateLieServoOneShot();
    updateFortune();
    updateAdvice();
    updateBuzzer();

    // Only the intended Fortune/Lie cues may sound; all waiting modes stay silent.
    bool buzzerEffectActive = ballMode == FORTUNE_RESULT || ballMode == ADVICE_RESULT || lieTestActive ||
                              ballMode == LIE_RESULT_TRUTH || ballMode == LIE_RESULT_LIAR;
    if (!buzzerEffectActive) silenceBuzzer();

    // 1. Purple breathing effect
    updateBreathingEffect();

    // 2. Read temperature and humidity, then update the four-second lie test.
    readDHTSensor();
    updateLieTest();
    updateLieAnimation();

    // The HC-SR04 gates the A1 brightness setting in every active mode.
    updateUltrasonicPresence();
    updatePixelBrightness();

    // 3. Read light sensor
    readLightSensor();

    // 4. Send sensor data to PC
    if (ballMode == HOME_MODE) sendSensorData();
}
