# 🔮 Crystal Ball - Arduino Interactive System

## 1. 프로젝트 소개

**Crystal Ball**은 Arduino UNO와 다양한 센서 및 출력 장치를 활용하여 구현한 인터랙티브 수정구 시스템입니다.

사용자의 입력과 주변 환경을 감지하고, 운세·거짓말 탐지·해결사 기능을 제공합니다. Arduino와 PC 프로그램은 USB Serial(UART) 통신으로 연결되며, PC GUI를 통해 센서 데이터와 기능별 결과를 시각적으로 확인할 수 있습니다.

## 2. 주요 기능

### 2.1 HOME
- 전원 ON 시 기본 HOME 모드 진입
- DHT22를 이용한 실시간 온도 및 습도 측정
- GL5528을 이용한 주변 밝기 측정
- 조도에 따라 PC UI 배경을 주간 및 야간 테마로 변경
- NeoPixel 보라색 Breathing Effect

### 2.2 오늘의 운세
- PC UI 또는 물리 스위치로 실행
- NeoPixel 회전 애니메이션
- DC 모터를 이용한 수정구 내부 장식 회전
- 운세 결과 표시 및 부저 효과음

### 2.3 거짓말 탐지
- DHT22를 이용한 측정 과정 진행
- 온도 및 습도 변화량을 기준으로 결과 판정
- 참(True): 초록색, 거짓(Liar): 빨간색 NeoPixel 표시
- 서보모터를 이용한 센서 덮개 제어
- 측정 결과에 따른 부저 효과음

### 2.4 해결사
- PC UI 또는 물리 스위치로 실행
- NeoPixel 파란색 애니메이션
- DC 모터 및 부저를 이용한 동작 효과
- 해결 및 조언 결과 표시

### 2.5 환경 감지 및 조명 제어
- HC-SR04 초음파 센서를 이용한 사용자 접근 감지
- B10K 가변저항을 이용한 NeoPixel 밝기 조절
- 사용자 감지 여부에 따른 NeoPixel 밝기 제어

## 3. 하드웨어 구성

| 부품 | Arduino 연결 핀 |
|---|---|
| 운세 스위치 | D2 |
| 거짓말 탐지 스위치 | D9 |
| 해결사 스위치 | D10 |
| HOME 스위치 | A2 |
| DHT22 | D8 |
| HC-SR04 TRIG | D4 |
| HC-SR04 ECHO | D7 |
| GL5528 | A0 |
| B10K 가변저항 | A1 |
| NeoPixel GRBW | A4 |
| 서보모터 | D11 |
| TB6612FNG PWMA | D5 |
| TB6612FNG AIN1 | D3 |
| TB6612FNG AIN2 | D6 |
| TB6612FNG STBY | D12 |
| 수동 부저 | A3 |
| DC 모터 | TB6612FNG AO1 / AO2 |

### 전원 구성
- Arduino UNO: PC USB 전원
- NeoPixel 및 서보모터: 외부 5V 전원
- DC 모터: 모터 드라이버를 통한 외부 모터 전원 공급
- NeoPixel 전원 안정화를 위한 470µF 커패시터 사용
- Arduino와 외부 전원 및 구동 장치의 GND 공통 연결

## 4. 소프트웨어 구성

### 개발 환경
- Arduino UNO
- PlatformIO
- C++ / Arduino Framework
- Python 3
- PySide6
- PySerial

### 프로젝트 구조

```text
mc2026/
├── platformio.ini
├── src/
│   └── main.cpp
├── include/
├── crystal_ball_pc/
│   ├── advice.json
│   ├── app.py
│   ├── fortunes.json
│   ├── protocol.py
│   └── requirements.txt
├── README.md
└── .gitignore
```

## 5. Arduino 펌웨어 업로드

1. Arduino UNO를 PC에 USB로 연결합니다.
2. Visual Studio Code에서 프로젝트 폴더를 엽니다.
3. PlatformIO 확장 프로그램을 실행합니다.
4. `src/main.cpp` 및 `platformio.ini`를 확인합니다.
5. PlatformIO의 Upload 기능을 실행하여 펌웨어를 업로드합니다.

## 6. PC 프로그램 실행

### 6.1 라이브러리 설치

터미널에서 PC 프로그램 폴더로 이동합니다.

```bash
cd crystal_ball_pc
```

필요한 Python 라이브러리를 설치합니다.

```bash
pip install -r requirements.txt
```

### 6.2 프로그램 실행

```bash
python app.py
```

Arduino UNO가 USB로 연결되어 있는지 확인하고, PC 프로그램에서 Arduino에 해당하는 Serial Port를 선택합니다.

연결이 정상적으로 이루어지면 센서 데이터가 수신되고 PC UI가 작동합니다.

## 7. UART 통신 프로토콜

### 통신 설정

| 항목 | 설정 |
|---|---|
| 통신 방식 | UART Serial |
| Baud Rate | 9600 bps |
| Data Bits | 8 |
| Parity | None |
| Stop Bits | 1 |
| 데이터 형식 | ASCII |
| 패킷 구분 | 쉼표(,) |
| 메시지 종료 | CR/LF |

### PC → Arduino 명령

| 명령 | 기능 |
|---|---|
| `CMD,FORTUNE` | 운세 실행 |
| `CMD,LIE` | 거짓말 탐지 모드 |
| `CMD,ADVICE` | 해결사 모드 |
| `CMD,HOME` | HOME 복귀 |
| `CMD,STATE` | 현재 상태 요청 |

### Arduino → PC 응답

| 응답 | 기능 |
|---|---|
| `READY,OFF` | Arduino 초기화 완료 |
| `HOME,temp,humidity,light` | 센서 데이터 전송 |
| `MODE,HOME` | HOME 모드 진입 |
| `FORTUNE,START` | 운세 실행 시작 |
| `FORTUNE,DONE` | 운세 실행 완료 |
| `LIE,MEASURING` | 거짓말 탐지 측정 시작 |
| `LIE,RESULT,TRUTH` | 참 판정 |
| `LIE,RESULT,LIAR` | 거짓 판정 |
| `ADVICE,START` | 해결사 실행 시작 |
| `ADVICE,DONE` | 해결사 실행 완료 |
| `ERROR,DHT` | DHT 센서 오류 |

## 8. 사용 방법

1. Arduino UNO와 외부 전원을 연결합니다.
2. Arduino 펌웨어를 업로드합니다.
3. PC에서 Python 프로그램을 실행합니다.
4. 설정에서 Serial Port를 선택하여 Arduino와 연결합니다.
5. HOME 화면에서 온도, 습도를 확인합니다.
6. 운세, 거짓말 탐지, 해결사 버튼을 눌러 각 기능을 실행합니다.
7. HOME 버튼을 짧게 눌러 기본 화면으로 돌아갑니다.
8. HOME 버튼을 길게 눌러 전원을 ON/OFF 합니다.

## 9. 문제 해결

| 문제 | 해결 방법 |
|---|---|
| PC와 Arduino 연결 실패 | USB 연결 및 Serial Port 확인 |
| 센서 데이터 미표시 | 센서 전원 및 배선 확인 |
| NeoPixel 오작동 | 외부 5V 전원과 공통 GND 확인 |
| DC 모터 미작동 | TB6612FNG 전원 및 STBY 연결 확인 |
| 서보모터 미작동 | 외부 전원과 신호선 연결 확인 |
| Python 모듈 오류 | `pip install -r requirements.txt` 재실행 |

## 10. 개발 정보

- 프로젝트명: Crystal Ball
- MCU: Arduino UNO
- PC Interface: Python / PySide6
- Communication: UART Serial
- Development Environment: PlatformIO / Visual Studio Code

