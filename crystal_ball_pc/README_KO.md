# Crystal Ball PC UI

아두이노가 보내는 `HOME,온도,습도,조도` 한 줄을 읽어 센서값과 현재 시각을 표시하는 PC 앱입니다. 조도값에 따라 낮/밤 테마가 바뀌며, Fortune / Lie Detector / Advice 버튼은 화면용 자리표시자로 동작합니다. Arduino의 기존 코드와 PlatformIO 설정은 수정할 필요가 없습니다.

## 실행 방법 (macOS)

1. Arduino IDE 또는 PlatformIO의 시리얼 모니터를 닫습니다. 같은 포트는 두 프로그램에서 동시에 사용할 수 없습니다.
2. 터미널에서 이 폴더로 이동합니다.
3. 아래 명령으로 필요한 패키지를 한 번 설치합니다.

   ```bash
   python3 -m pip install -r requirements.txt
   ```

4. 앱을 실행합니다.

   ```bash
   python3 app.py
   ```

5. 아두이노를 USB로 연결하고 앱에서 포트를 선택한 뒤 **연결하기**를 누릅니다.

## 연결 설정

- 기본 속도는 `9600 baud`입니다. Arduino `main.cpp`의 `Serial.begin(...)` 값과 같아야 합니다. 다르면 앱의 속도 목록에서 같은 값을 고르세요.
- 앱은 `HOME,20.1,60.8,119` 형식의 텍스트 한 줄을 읽습니다. 시리얼 모니터에서 보이는 시간 접두부가 있어도 인식합니다.
- 낮/밤 기준은 조도 ADC `300`입니다. 더 높은 값은 낮, 낮은 값은 밤으로 표시합니다. 센서 설치 환경에 맞춰 `app.py` 맨 위 `DAY_THRESHOLD`를 바꿀 수 있습니다.
- Arduino가 값을 보내지 않거나 형식이 다르면 화면은 대기 상태로 남습니다. 실제 보드 연결은 이 작업 공간에 없던 Arduino 프로젝트 파일을 확인한 뒤에 할 수 있습니다.

## 파일 구성

- `app.py`: 데스크톱 화면, 시리얼 포트 연결, 시계
- `protocol.py`: HOME CSV 줄 파서
- `requirements.txt`: 필요한 Python 패키지
