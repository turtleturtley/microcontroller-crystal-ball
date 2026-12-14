"""Crystal Ball desktop UI. Arduino messages are read-only HOME CSV lines."""

from __future__ import annotations

import json
import random
import sys
from queue import Empty, Queue
from datetime import datetime
from pathlib import Path

import serial
from serial.tools import list_ports
from PySide6.QtCore import QThread, QTimer, Signal, Qt
from PySide6.QtGui import QColor, QFont, QLinearGradient, QPainter, QRadialGradient
from PySide6.QtWidgets import (
    QApplication, QComboBox, QFrame, QHBoxLayout, QLabel, QMainWindow,
    QMessageBox, QPushButton, QSizePolicy, QVBoxLayout, QWidget,
)

from protocol import DeviceEvent, parse_device_event, parse_home_line


DAY_THRESHOLD = 300  # Arduino GL5528 raw ADC reading: 0..1023
BAUD_RATES = (9600, 19200, 38400, 57600, 115200)
FORTUNE_FILE = Path(__file__).with_name("fortunes.json")
with FORTUNE_FILE.open(encoding="utf-8") as fortune_file:
    LOCAL_FORTUNES = tuple(json.load(fortune_file))
ADVICE_FILE = Path(__file__).with_name("advice.json")
with ADVICE_FILE.open(encoding="utf-8") as advice_file:
    LOCAL_ADVICE = tuple(json.load(advice_file))


class SerialReader(QThread):
    line_received = Signal(str)
    connection_lost = Signal(str)

    def __init__(self, port: str, baud: int):
        super().__init__()
        self.port_name = port
        self.baud = baud
        self._stop_requested = False
        self._serial: serial.Serial | None = None
        self._commands: Queue[str] = Queue()

    def send_command(self, command: str):
        self._commands.put(command)

    def run(self):
        try:
            # HOME firmware uses ordinary text UART. Adjust baud to match main.cpp.
            self._serial = serial.Serial(self.port_name, self.baud, timeout=0.25)
            self._serial.reset_input_buffer()
            self._commands.put("CMD,STATE")
            while not self._stop_requested:
                try:
                    command = self._commands.get_nowait()
                except Empty:
                    command = ""
                if command:
                    self._serial.write((command + "\n").encode("ascii"))
                raw = self._serial.readline()
                if raw:
                    self.line_received.emit(raw.decode("utf-8", errors="replace").strip())
        except Exception as exc:
            if not self._stop_requested:
                self.connection_lost.emit(str(exc))
        finally:
            if self._serial and self._serial.is_open:
                self._serial.close()

    def stop(self):
        self._stop_requested = True
        self.wait(1200)


class SensorCard(QFrame):
    def __init__(self, title: str, unit: str, key: str):
        super().__init__()
        self.setObjectName("sensorCard")
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 18)
        top = QHBoxLayout()
        title_label = QLabel(title.upper())
        title_label.setObjectName("cardTitle")
        self.status_dot = QLabel("●")
        self.status_dot.setObjectName("dot_" + key)
        top.addWidget(title_label)
        top.addStretch()
        top.addWidget(self.status_dot)
        self.value_label = QLabel("—")
        self.value_label.setObjectName("cardValue")
        unit_label = QLabel(unit)
        unit_label.setObjectName("cardUnit")
        layout.addLayout(top)
        layout.addSpacing(16)
        row = QHBoxLayout()
        row.addWidget(self.value_label)
        row.addWidget(unit_label, 0)
        row.addStretch()
        layout.addLayout(row)

    def set_value(self, value: str):
        self.value_label.setText(value)


class SceneBackground(QWidget):
    """Paint a soft sky, stars, and clouds behind the live controls."""

    def __init__(self):
        super().__init__()
        self.is_day = False
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, False)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent, True)

    def set_day_theme(self, is_day: bool):
        self.is_day = is_day
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        sky = QLinearGradient(0, 0, 0, h)
        if self.is_day:
            sky.setColorAt(0, QColor("#397ee5"))
            sky.setColorAt(0.58, QColor("#72b8ff"))
            sky.setColorAt(1, QColor("#c0e9ff"))
            star_color = QColor(255, 255, 255, 180)
        else:
            sky.setColorAt(0, QColor("#101431"))
            sky.setColorAt(0.55, QColor("#242052"))
            sky.setColorAt(1, QColor("#40366f"))
            star_color = QColor(231, 220, 255, 205)
        painter.fillRect(self.rect(), sky)

        # Fine four-point glints replace the round background speckles.
        painter.setPen(QColor(star_color))
        for x, y, size in ((.08,.16,4),(.18,.30,2),(.29,.09,4),(.41,.23,2),(.59,.12,4),(.74,.27,2),(.86,.13,4),(.94,.34,2),(.13,.55,2),(.81,.52,2)):
            sx, sy = int(w*x), int(h*y)
            painter.drawLine(sx - size, sy, sx + size, sy)
            painter.drawLine(sx, sy - size * 2, sx, sy + size * 2)

        # A smooth low horizon gives the sky depth without circular cloud shapes.
        haze = QLinearGradient(0, h * .72, 0, h)
        tint = QColor("#d7efff" if self.is_day else "#a995dc")
        haze.setColorAt(0, QColor(tint.red(), tint.green(), tint.blue(), 0))
        haze.setColorAt(1, QColor(tint.red(), tint.green(), tint.blue(), 34 if self.is_day else 22))
        painter.fillRect(0, int(h * .72), w, int(h * .28), haze)


class CrystalBall(QWidget):
    """Decorative orb whose glow follows the current light theme."""

    def __init__(self):
        super().__init__()
        self.is_day = False
        self.setMinimumSize(420, 420)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def set_day_theme(self, is_day: bool):
        self.is_day = is_day
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        side = min(self.width(), self.height(), 520)
        orb = side * 0.78
        cx, cy = self.width() / 2, self.height() / 2
        radius = orb / 2
        glow = QColor("#71d8ff" if self.is_day else "#a783ff")

        # Soft atmospheric halo behind the glass sphere.
        halo = QRadialGradient(cx, cy, radius * 1.8)
        halo.setColorAt(0.0, QColor(glow.red(), glow.green(), glow.blue(), 82))
        halo.setColorAt(0.55, QColor(glow.red(), glow.green(), glow.blue(), 28))
        halo.setColorAt(1.0, QColor(glow.red(), glow.green(), glow.blue(), 0))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(halo)
        painter.drawEllipse(int(cx - radius * 1.8), int(cy - radius * 1.8), int(radius * 3.6), int(radius * 3.6))

        sphere = QRadialGradient(cx - radius * 0.32, cy - radius * 0.4, radius * 1.65)
        if self.is_day:
            sphere.setColorAt(0.0, QColor("#effcff"))
            sphere.setColorAt(0.22, QColor("#a7eaff"))
            sphere.setColorAt(0.58, QColor("#459fce"))
            sphere.setColorAt(1.0, QColor("#153b72"))
            rim = QColor("#a5eaff")
        else:
            sphere.setColorAt(0.0, QColor("#f4e9ff"))
            sphere.setColorAt(0.2, QColor("#b996f4"))
            sphere.setColorAt(0.57, QColor("#594692"))
            sphere.setColorAt(1.0, QColor("#171932"))
            rim = QColor("#c2a5ff")
        painter.setBrush(sphere)
        painter.setPen(QColor(rim.red(), rim.green(), rim.blue(), 190))
        # A dark, polished pedestal peeks out beneath the sphere.
        base_y = cy + radius * 0.76
        base = QLinearGradient(0, base_y, 0, base_y + radius * 0.54)
        base.setColorAt(0, QColor("#302858" if not self.is_day else "#344a8c"))
        base.setColorAt(0.42, QColor("#191831" if not self.is_day else "#263969"))
        base.setColorAt(1, QColor("#111326" if not self.is_day else "#1d315b"))
        painter.setPen(QColor(rim.red(), rim.green(), rim.blue(), 210))
        painter.setBrush(base)
        painter.drawRoundedRect(int(cx - radius * .77), int(base_y), int(radius * 1.54), int(radius * .42), int(radius * .12), int(radius * .12))
        painter.setBrush(QColor(rim.red(), rim.green(), rim.blue(), 150))
        painter.drawEllipse(int(cx - radius * .77), int(base_y - radius * .06), int(radius * 1.54), int(radius * .18))

        painter.setPen(QColor(rim.red(), rim.green(), rim.blue(), 190))
        painter.drawEllipse(int(cx - radius), int(cy - radius), int(orb), int(orb))

        # Glass reflections add depth while keeping the orb entirely self-contained.
        painter.setPen(Qt.PenStyle.NoPen)
        reflection = QRadialGradient(cx - radius * 0.38, cy - radius * 0.48, radius * 0.55)
        reflection.setColorAt(0.0, QColor(255, 255, 255, 145))
        reflection.setColorAt(1.0, QColor(255, 255, 255, 0))
        painter.setBrush(reflection)
        painter.drawEllipse(int(cx - radius * 0.82), int(cy - radius * 0.86), int(radius * 1.05), int(radius * 0.72))

        painter.setBrush(QColor(255, 255, 255, 190))
        painter.drawEllipse(int(cx - radius * 0.53), int(cy - radius * 0.60), max(4, int(radius * 0.09)), max(4, int(radius * 0.09)))
        painter.setBrush(QColor(255, 255, 255, 95))
        painter.drawEllipse(int(cx + radius * 0.48), int(cy + radius * 0.42), max(3, int(radius * 0.045)), max(3, int(radius * 0.045)))


class ModeButton(QPushButton):
    def __init__(self, symbol: str, label: str):
        super().__init__("")
        self.symbol = symbol
        self.label = label
        self.setAccessibleName(label)

    def paintEvent(self, event):
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QColor("white"))
        symbol_font = QFont(self.font())
        symbol_font.setPointSize(28)
        painter.setFont(symbol_font)
        painter.drawText(self.rect().adjusted(8, 8, -8, -34), Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop, self.symbol)
        label_font = QFont(self.font())
        label_font.setPointSize(16)
        label_font.setBold(True)
        painter.setFont(label_font)
        painter.drawText(self.rect().adjusted(8, 0, -8, -15), Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignBottom, self.label)


class CrystalBallWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Crystal Ball")
        self.setMinimumSize(860, 760)
        self.reader: SerialReader | None = None
        self.last_reading = None
        self.mode_buttons: list[QPushButton] = []
        self._fortune_result: str | None = None
        self._advice_result: str | None = None
        self._lie_diagnostics = ""
        self._build_ui()
        self._refresh_ports()
        self._clock = QTimer(self)
        self._clock.timeout.connect(self._update_clock)
        self._clock.start(1000)
        self._update_clock()
        self._apply_theme(False)

    def _build_ui(self):
        root = SceneBackground()
        root.setObjectName("root")
        self.scene_background = root
        self.setCentralWidget(root)
        page = QVBoxLayout(root)
        page.setContentsMargins(40, 28, 40, 30)
        page.setSpacing(10)

        header = QHBoxLayout()
        header.setSpacing(24)
        sensor_group = QHBoxLayout()
        sensor_group.setSpacing(12)
        self.temp_card = SensorCard("온도", "°C", "temp")
        self.humidity_card = SensorCard("습도", "%", "humidity")
        self.temp_card.setMinimumWidth(150)
        self.humidity_card.setMinimumWidth(150)
        sensor_group.addWidget(self.temp_card)
        sensor_group.addWidget(self.humidity_card)
        header.addLayout(sensor_group, 0)
        header.addStretch(1)
        clock_group = QVBoxLayout()
        clock_group.setSpacing(6)
        clock_group.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        clock_caption = QLabel("LOCAL TIME")
        clock_caption.setObjectName("clockCaption")
        self.clock_label = QLabel("--:--:--")
        self.clock_label.setObjectName("clock")
        clock_group.addWidget(clock_caption, 0, Qt.AlignmentFlag.AlignRight)
        clock_group.addWidget(self.clock_label, 0, Qt.AlignmentFlag.AlignRight)
        header.addLayout(clock_group, 0)
        page.addLayout(header)

        connect_row = QHBoxLayout()
        self.port_box = QComboBox()
        self.port_box.setMinimumWidth(150)
        self.refresh_button = QPushButton("새로고침")
        self.refresh_button.clicked.connect(self._refresh_ports)
        self.baud_box = QComboBox()
        self.baud_box.addItems(map(str, BAUD_RATES))
        self.baud_box.setCurrentText("9600")
        self.connect_button = QPushButton("연결하기")
        self.connect_button.setObjectName("connectButton")
        self.connect_button.clicked.connect(self._toggle_connection)
        self.connection_label = QLabel("연결되지 않음")
        self.connection_label.setObjectName("connectionLabel")
        connect_row.addWidget(QLabel("시리얼 포트"))
        connect_row.addWidget(self.port_box)
        connect_row.addWidget(self.refresh_button)
        connect_row.addSpacing(8)
        connect_row.addWidget(QLabel("속도"))
        connect_row.addWidget(self.baud_box)
        connect_row.addWidget(self.connect_button)
        connect_row.addStretch()
        connect_row.addWidget(self.connection_label)
        self.environment_label = QLabel("빛 센서 데이터를 기다리는 중")
        self.environment_label.setObjectName("environment")
        self.light_card = SensorCard("조도", "ADC", "light")
        self.light_card.setMaximumWidth(135)
        self.light_card.setMinimumWidth(130)
        connect_row.addWidget(self.light_card)

        page.addStretch(1)
        self.crystal_ball = CrystalBall()
        page.addWidget(self.crystal_ball, 1, Qt.AlignmentFlag.AlignCenter)
        page.addWidget(self.environment_label, 0, Qt.AlignmentFlag.AlignHCenter)
        self.fortune_panel = QLabel("")
        self.fortune_panel.setObjectName("fortunePanel")
        self.fortune_panel.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.fortune_panel.setWordWrap(True)
        self.fortune_panel.hide()
        page.addWidget(self.fortune_panel)
        page.addStretch(1)

        mode_heading = QHBoxLayout()
        heading = QLabel("무엇을 도와드릴까요?")
        heading.setObjectName("sectionTitle")
        mode_heading.addStretch()
        mode_heading.addWidget(heading)
        mode_heading.addStretch()
        page.addLayout(mode_heading)

        mode_row = QHBoxLayout()
        mode_row.setSpacing(12)
        for label, mode, symbol in (
            ("운세", "운세", "✦"),
            ("거짓말탐지기", "거짓말탐지기", "◉"),
            ("해결사", "해결사", "☾"),
        ):
            button = ModeButton(symbol, label)
            button.setObjectName("modeButton")
            button.setMinimumHeight(96)
            button.clicked.connect(lambda checked=False, m=mode: self._select_mode(m))
            mode_row.addWidget(button)
            self.mode_buttons.append(button)
        page.addLayout(mode_row)
        page.addLayout(connect_row)

        self.message_label = QLabel("아두이노 연결 후 HOME 센서값이 여기에 표시됩니다.")
        self.message_label.setObjectName("message")
        page.addWidget(self.message_label)
        page.addStretch()
        footer = QLabel("CRYSTAL BALL  ·  HOME SENSOR LINK")
        footer.setObjectName("footer")
        page.addWidget(footer)

    def _refresh_ports(self):
        current = self.port_box.currentData()
        self.port_box.clear()
        for port in list_ports.comports():
            label = f"{port.device}  —  {port.description}"
            self.port_box.addItem(label, port.device)
        if current:
            idx = self.port_box.findData(current)
            if idx >= 0:
                self.port_box.setCurrentIndex(idx)
        if self.port_box.count() == 0:
            self.port_box.addItem("포트를 찾을 수 없습니다", "")

    def _toggle_connection(self):
        if self.reader and self.reader.isRunning():
            self.reader.stop()
            self.reader = None
            self.connect_button.setText("연결하기")
            self.connection_label.setText("연결되지 않음")
            return
        port = self.port_box.currentData()
        if not port:
            QMessageBox.information(self, "포트 확인", "아두이노를 연결하고 새로고침을 눌러 주세요.")
            return
        self.reader = SerialReader(port, int(self.baud_box.currentText()))
        self.reader.line_received.connect(self._handle_line)
        self.reader.connection_lost.connect(self._connection_lost)
        self.reader.start()
        self.connect_button.setText("연결 끊기")
        self.connection_label.setText(f"연결 중 · {port}")

    def _handle_line(self, line: str):
        fields = [field.strip() for field in line.strip().split(",")]
        if len(fields) == 7 and fields[:2] == ["LIE", "DATA"]:
            try:
                delta_temp, delta_humidity = map(float, fields[4:6])
                sample_count = int(fields[6])
                self._lie_diagnostics = (
                    f"측정 변화량: 온도 {delta_temp:.1f}°C, 습도 {delta_humidity:.1f}%RH "
                    f"(새 측정 {sample_count}회)"
                )
            except ValueError:
                self._lie_diagnostics = "측정 변화량을 읽지 못했어요."
            return
        event = parse_device_event(line)
        if event is DeviceEvent.HOME:
            self._show_home()
        elif event is DeviceEvent.FORTUNE_SPINNING:
            self._show_fortune_spinning()
        elif event in (DeviceEvent.FORTUNE_DONE, DeviceEvent.FORTUNE_RESULT):
            self._show_fortune_result()
        elif event is DeviceEvent.LIE:
            self._show_lie_ready()
        elif event is DeviceEvent.LIE_MEASURING:
            self._show_lie_measuring()
        elif event is DeviceEvent.LIE_TRUTH:
            self._show_lie_result(is_liar=False)
        elif event is DeviceEvent.LIE_LIAR:
            self._show_lie_result(is_liar=True)
        elif event is DeviceEvent.LIE_SENSOR_ERROR:
            self._show_lie_sensor_error()
        elif event is DeviceEvent.ADVICE:
            self._show_advice_ready()
        elif event is DeviceEvent.ADVICE_SPINNING:
            self._show_advice_spinning()
        elif event in (DeviceEvent.ADVICE_DONE, DeviceEvent.ADVICE_RESULT):
            self._show_advice_result()
        reading = parse_home_line(line)
        if reading is None:
            return
        self.last_reading = reading
        self.temp_card.set_value(f"{reading.temperature:.1f}")
        self.humidity_card.set_value(f"{reading.humidity:.1f}")
        self.light_card.set_value(f"{reading.light:g}")
        is_day = reading.light >= DAY_THRESHOLD
        self._apply_theme(is_day)
        self.environment_label.setText(
            f"{'☀  낮 모드' if is_day else '☾  밤 모드'}   ·   조도 {reading.light:g} / 기준 {DAY_THRESHOLD}"
        )
        self.connection_label.setText("센서 데이터 수신 중")
        self.message_label.setText("센서값이 실시간으로 업데이트되고 있습니다.")

    def _apply_theme(self, is_day: bool):
        self.crystal_ball.set_day_theme(is_day)
        self.scene_background.set_day_theme(is_day)
        if is_day:
            self.setStyleSheet(_DAY_STYLE)
        else:
            self.setStyleSheet(_NIGHT_STYLE)

    def _select_mode(self, mode: str):
        if mode == "운세":
            if not self.reader or not self.reader.isRunning():
                self.message_label.setText("운세를 시작하려면 먼저 아두이노에 연결해 주세요.")
                return
            self.reader.send_command("CMD,FORTUNE")
            self.message_label.setText("수정구가 운세를 살펴보는 중입니다…")
            return
        if mode == "거짓말탐지기":
            command = "CMD,LIE"
        elif mode in ("해결사", "결정사"):
            command = "CMD,ADVICE"
            mode = "결정사"
        else:
            self.message_label.setText(f"{mode} 모드 선택됨 · 콘텐츠는 다음 단계에서 연결할 수 있어요.")
            return
        if not self.reader or not self.reader.isRunning():
            self.message_label.setText("모드를 바꾸려면 먼저 아두이노에 연결해 주세요.")
            return
        self.reader.send_command(command)
        self.message_label.setText(f"{mode} 모드로 전환 중입니다…")

    def _show_other_mode(self, mode: str):
        self._fortune_result = None
        self._advice_result = None
        self.fortune_panel.clear()
        self.fortune_panel.hide()
        self.message_label.setText(f"{mode} 모드 선택됨 · 콘텐츠는 다음 단계에서 연결할 수 있어요.")

    def _show_lie_ready(self):
        self._fortune_result = None
        self._lie_diagnostics = ""
        self.fortune_panel.clear()
        self.fortune_panel.hide()
        self.message_label.setText("온습도 센서에 손을 올려주세요. 질문한 뒤 탐지 스위치를 한 번 더 누르세요.")

    def _show_lie_measuring(self):
        self.fortune_panel.clear()
        self.fortune_panel.hide()
        self.message_label.setText("손을 센서에 올린 채 기다려 주세요… 4초 동안 온습도 변화를 측정합니다.")

    def _show_lie_result(self, is_liar: bool):
        result = "거짓으로 나왔어요 · 온습도 변화가 기준보다 컸어요. 애앵~" if is_liar else "진실로 나왔어요 · 온습도 변화가 작았어요. 띨롱!"
        if self._lie_diagnostics:
            result += f"\n{self._lie_diagnostics}"
        self.message_label.setText(result)

    def _show_lie_sensor_error(self):
        self.fortune_panel.clear()
        self.fortune_panel.hide()
        self.message_label.setText("온습도 센서값을 읽지 못했어요. 센서를 확인하고 다시 눌러 주세요.")

    def _show_fortune_spinning(self):
        self._fortune_result = None
        self._advice_result = None
        self.fortune_panel.clear()
        self.fortune_panel.hide()
        self.message_label.setText("운세를 확인하고 있어요… 결과가 나올 때까지 잠시 기다려 주세요.")

    def _show_fortune_result(self):
        if self._fortune_result is None:
            self._fortune_result = random.choice(LOCAL_FORTUNES)
        self.fortune_panel.setText(f"오늘의 운세\n{self._fortune_result}\n\n※ 미리 준비된 문구 중 무작위로 고른 로컬 운세입니다.")
        self.fortune_panel.show()
        self.message_label.setText("운세 결과가 도착했습니다 ✨")

    def _show_home(self):
        self._fortune_result = None
        self._advice_result = None
        self.fortune_panel.clear()
        self.fortune_panel.hide()
        self.message_label.setText("HOME 모드로 돌아왔습니다.")

    def _show_advice_ready(self):
        self._fortune_result = None
        self._advice_result = None
        self.fortune_panel.clear()
        self.fortune_panel.hide()
        self.message_label.setText("고민을 말해보세요. 준비가 되면 해결사 버튼을 한 번 더 눌러주세요.")

    def _show_advice_spinning(self):
        self._advice_result = None
        self.fortune_panel.clear()
        self.fortune_panel.hide()
        self.message_label.setText("고민을 함께 살펴보고 있어요… 잠시만 기다려 주세요.")

    def _show_advice_result(self):
        if self._advice_result is None:
            self._advice_result = random.choice(LOCAL_ADVICE)
        self.fortune_panel.setText(
            f"해결사 제안\n{self._advice_result}\n\n※ 미리 준비한 조언 중 하나를 무작위로 고른 결과입니다."
        )
        self.fortune_panel.show()
        self.message_label.setText("오늘의 제안이 도착했습니다 ✨")

    def _update_clock(self):
        self.clock_label.setText(datetime.now().strftime("%H:%M:%S"))

    def _connection_lost(self, message: str):
        self.connection_label.setText("연결 오류")
        self.message_label.setText(f"포트 연결을 확인해 주세요: {message}")
        self.connect_button.setText("연결하기")

    def closeEvent(self, event):
        if self.reader and self.reader.isRunning():
            self.reader.stop()
        super().closeEvent(event)


_COMMON = """
QWidget { font-family: 'Avenir Next', 'Segoe UI', sans-serif; font-size: 14px; }
QLabel { color: #ffffff; }
QLabel#eyebrow { font-size: 10px; font-weight: 700; letter-spacing: 2px; }
QLabel#appTitle { font-size: 34px; font-weight: 700; }
QLabel#clockCaption { font-size: 10px; font-weight: 700; letter-spacing: 2px; }
QLabel#clock { font-size: 21px; font-weight: 600; }
QLabel#cardTitle, QLabel#muted, QLabel#connectionLabel { font-size: 12px; }
QLabel#cardValue { font-size: 35px; font-weight: 650; }
QLabel#cardUnit { font-size: 14px; padding-bottom: 5px; }
QLabel#sectionTitle { font-size: 19px; font-weight: 650; }
QLabel#environment { font-size: 13px; font-weight: 600; padding: 4px 2px; }
QLabel#message { padding: 10px 14px; border-radius: 12px; }
QLabel#fortunePanel { padding: 18px 24px; border-radius: 18px; font-size: 18px; font-weight: 650; }
QLabel#footer { font-size: 10px; letter-spacing: 1.6px; }
QFrame#sensorCard { border-radius: 18px; }
QComboBox, QPushButton { border-radius: 10px; padding: 7px 10px; }
QComboBox { min-height: 18px; }
QPushButton { font-weight: 600; }
QPushButton#modeButton { font-size: 15px; }
QPushButton#connectButton { font-weight: 700; }
QComboBox::drop-down { border: 0; width: 22px; }
"""

_NIGHT_STYLE = _COMMON + """
QWidget#root { background: transparent; color: #ffffff; }
QLabel#eyebrow, QLabel#muted, QLabel#cardTitle, QLabel#cardUnit,
QLabel#connectionLabel, QLabel#footer, QLabel#clockCaption { color: rgba(255,255,255,205); }
QLabel#cardTitle, QLabel#cardUnit { color: rgba(255,255,255,215); }
QFrame#sensorCard { background: rgba(30, 32, 78, 95); border: 1px solid rgba(231,222,255,190); }
QLabel#cardValue { color: #ffffff; }
QLabel#clock { color: #ffffff; }
QLabel#message { background: rgba(28, 27, 69, 100); color: #ffffff; border: 1px solid rgba(235,224,255,125); }
QLabel#fortunePanel { background: rgba(99, 65, 153, 210); color: #ffffff; border: 1px solid rgba(232,215,255,230); }
QLabel#environment { color: #ffffff; }
QPushButton { background: rgba(255,255,255,30); color: #ffffff; border: 1px solid rgba(255,255,255,185); }
QPushButton:hover { background: rgba(220,205,255,85); border: 2px solid #ffffff; }
QPushButton#modeButton { border-radius: 30px; font-size: 19px; font-weight: 650; padding: 14px; background: rgba(244,241,255,52); }
QPushButton#connectButton { background: rgba(90,73,157,195); border: 1px solid rgba(255,255,255,195); color: white; }
QComboBox { background: rgba(28,31,75,130); color: #ffffff; border: 1px solid rgba(255,255,255,165); }
QComboBox QAbstractItemView { background: #292b62; color: #ffffff; selection-background-color: #7860bb; }
QLabel#dot_temp { color: #f4b17b; } QLabel#dot_humidity { color: #87c8ec; } QLabel#dot_light { color: #f4d57c; }
"""

_DAY_STYLE = _COMMON + """
QWidget#root { background: transparent; color: #ffffff; }
QLabel#eyebrow, QLabel#muted, QLabel#cardTitle, QLabel#cardUnit,
QLabel#connectionLabel, QLabel#footer, QLabel#clockCaption { color: rgba(255,255,255,225); }
QLabel#cardTitle, QLabel#cardUnit { color: rgba(255,255,255,240); }
QFrame#sensorCard { background: rgba(255,255,255,60); border: 1px solid rgba(255,255,255,220); }
QLabel#cardValue, QLabel#clock, QLabel#environment { color: #ffffff; }
QLabel#message { background: rgba(255,255,255,62); color: #ffffff; border: 1px solid rgba(255,255,255,200); }
QLabel#fortunePanel { background: rgba(103, 69, 162, 220); color: #ffffff; border: 1px solid rgba(255,255,255,230); }
QPushButton { background: rgba(255,255,255,55); color: #ffffff; border: 1px solid rgba(255,255,255,220); }
QPushButton:hover { background: rgba(255,255,255,105); border: 2px solid #ffffff; }
QPushButton#modeButton { border-radius: 30px; font-size: 19px; font-weight: 650; padding: 14px; background: rgba(255,255,255,80); }
QPushButton#connectButton { background: rgba(44,104,177,190); border: 1px solid rgba(255,255,255,210); color: white; }
QComboBox { background: rgba(45,112,197,165); color: #ffffff; border: 1px solid rgba(255,255,255,205); }
QComboBox QAbstractItemView { background: #397ee5; color: #ffffff; selection-background-color: #cbeaf4; }
QLabel#dot_temp { color: #e89455; } QLabel#dot_humidity { color: #4ca9d2; } QLabel#dot_light { color: #dab13f; }
"""


def main():
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    window = CrystalBallWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
