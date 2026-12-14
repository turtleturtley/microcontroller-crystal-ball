"""Crystal Ball desktop UI. Arduino messages are read-only HOME CSV lines."""

from __future__ import annotations

import json
import math
import random
import sys
from queue import Empty, Queue
from datetime import datetime
from pathlib import Path

import serial
from serial.tools import list_ports
from PySide6.QtCore import QPointF, QThread, QTimer, Signal, Qt
from PySide6.QtGui import (
    QColor, QFont, QLinearGradient, QPainter, QPen, QPixmap, QPolygonF, QRadialGradient,
)
from PySide6.QtWidgets import (
    QApplication, QComboBox, QDialog, QFrame, QHBoxLayout, QLabel, QMainWindow,
    QMessageBox, QPushButton, QSizePolicy, QStackedWidget, QVBoxLayout, QWidget,
)

from protocol import DeviceEvent, parse_device_event, parse_home_line


DAY_THRESHOLD = 300  # Arduino GL5528 raw ADC reading: 0..1023
BAUD_RATES = (9600, 19200, 38400, 57600, 115200)
FORTUNE_FILE = Path(__file__).with_name("fortunes.json")
with FORTUNE_FILE.open(encoding="utf-8") as fortune_file:
    LOCAL_FORTUNES = tuple(json.load(fortune_file))
ADVICE_FILE = Path(__file__).with_name("advice.json")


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
    """Slowly drifting deep-space background with a soft nebula and star field."""

    def __init__(self):
        super().__init__()
        self.is_day = False
        self._phase = 0.0
        self._random = random.Random(2718)
        self._stars = [
            (self._random.random(), self._random.random(), self._random.choice((1.0, 1.2, 1.5, 2.0)),
             self._random.uniform(0.4, 1.0), self._random.uniform(0.0, math.tau))
            for _ in range(135)
        ]
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, False)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent, True)
        self._animation = QTimer(self)
        self._animation.setInterval(40)
        self._animation.timeout.connect(self._advance_background)
        self._animation.start()

    def _advance_background(self):
        self._phase = (self._phase + 0.045) % math.tau
        self.update()

    def set_day_theme(self, is_day: bool):
        self.is_day = is_day
        self.update()

    def _paint_nebula(self, painter, width, height, x_ratio, y_ratio, radius_ratio, color, phase_offset):
        drift_x = math.sin(self._phase * 0.55 + phase_offset) * width * 0.018
        drift_y = math.cos(self._phase * 0.42 + phase_offset) * height * 0.018
        center_x = width * x_ratio + drift_x
        center_y = height * y_ratio + drift_y
        radius = max(width, height) * radius_ratio
        glow = QRadialGradient(center_x, center_y, radius)
        for stop, alpha in ((0.0, 62), (0.34, 34), (0.72, 10), (1.0, 0)):
            tint = QColor(color)
            tint.setAlpha(alpha)
            glow.setColorAt(stop, tint)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(glow)
        painter.drawEllipse(int(center_x - radius), int(center_y - radius), int(radius * 2), int(radius * 2))

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        width, height = self.width(), self.height()

        sky = QLinearGradient(0, 0, width * 0.25, height)
        sky.setColorAt(0.0, QColor("#030817"))
        sky.setColorAt(0.48, QColor("#0a1230"))
        sky.setColorAt(1.0, QColor("#171a43"))
        painter.fillRect(self.rect(), sky)

        self._paint_nebula(painter, width, height, 0.28, 0.31, 0.43, "#315fe8", 0.0)
        self._paint_nebula(painter, width, height, 0.76, 0.47, 0.38, "#824dd2", 2.0)
        self._paint_nebula(painter, width, height, 0.54, 0.82, 0.31, "#2d94da", 4.2)

        for x_ratio, y_ratio, radius, depth, offset in self._stars:
            drift_x = math.sin(self._phase * 0.62 + offset) * 10 * depth
            drift_y = math.cos(self._phase * 0.48 + offset) * 7 * depth
            x = int(x_ratio * width + drift_x)
            y = int(y_ratio * height + drift_y)
            twinkle = 0.5 + 0.5 * math.sin(self._phase * 2.1 + offset)
            alpha = int(82 + 120 * twinkle)
            color = QColor(191, 220, 255, alpha)
            painter.setPen(QPen(color, max(1, round(radius))))
            painter.drawPoint(x, y)
            if radius > 1.7:
                painter.setPen(QPen(QColor(150, 198, 255, int(alpha * 0.42)), 1))
                glint = 3 + radius
                painter.drawLine(x - int(glint), y, x + int(glint), y)
                painter.drawLine(x, y - int(glint), x, y + int(glint))

        # Faint orbital arcs add depth near the bottom, like a celestial floor.
        orbit_alpha = int(22 + 12 * (0.5 + 0.5 * math.sin(self._phase * 0.6)))
        painter.setPen(QPen(QColor(108, 177, 244, orbit_alpha), 1))
        for index, inset in enumerate((0.06, 0.15, 0.25)):
            orbit_y = int(height * (0.71 + index * 0.035 + math.sin(self._phase * 0.18) * 0.006))
            painter.drawArc(int(width * inset), orbit_y, int(width * (1 - inset * 2)), int(height * 0.52), 0, 180 * 16)


class ModeCarousel(QWidget):
    """One-at-a-time looping mode selector. Arrows rotate; SELECT button confirms."""

    MODES = (("LIE DETECTOR", "lie"), ("TODAY'S FORTUNE", "fortune"), ("ADVICE", "advice"))

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumSize(300, 72)
        self.current_index = 1
        self._old_index = 1
        self._direction = 1
        self._progress = 1.0
        self._animation = QTimer(self)
        self._animation.setInterval(16)
        self._animation.timeout.connect(self._advance_slide)

    def current_mode(self) -> str:
        return self.MODES[self.current_index][1]

    def select_index(self, index: int):
        """Jump to an index (used when the menu opens)."""
        index = max(0, min(index, len(self.MODES) - 1))
        if index == self.current_index:
            return
        self._old_index = self.current_index
        self.current_index = index
        self._direction = 1 if index < self._old_index else -1
        self._progress = 0.0
        self._animation.start()
        self.update()

    def step(self, delta: int):
        """Rotate by one item. Wraps around at both ends."""
        count = len(self.MODES)
        self._old_index = self.current_index
        self.current_index = (self.current_index + delta) % count
        self._direction = -delta
        self._progress = 0.0
        self._animation.start()
        self.update()

    def _advance_slide(self):
        self._progress = min(1.0, self._progress + 0.12)
        if self._progress >= 1.0:
            self._animation.stop()
        self.update()

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            x = event.position().x()
            arrow_zone = max(44, self.width() * 0.16)
            if x < arrow_zone:
                self.step(-1)
            elif x > self.width() - arrow_zone:
                self.step(1)
        super().mousePressEvent(event)

    def _draw_mode(self, painter, index: int, center_x: float, opacity: float):
        painter.save()
        painter.setOpacity(opacity)
        font = QFont(self.font())
        font.setPointSize(17)
        font.setBold(True)
        painter.setFont(font)
        painter.setPen(QColor("#f3f7ff"))
        rect = self.rect().adjusted(48, 0, -48, 0)
        rect.moveLeft(int(center_x - rect.width() / 2))
        painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, self.MODES[index][0])
        painter.restore()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        panel = self.rect().adjusted(2, 2, -2, -2)
        painter.setPen(QPen(QColor(173, 207, 255, 205), 1.5))
        painter.setBrush(QColor(7, 14, 40, 218))
        painter.drawRoundedRect(panel, panel.height() / 2, panel.height() / 2)

        center_x = self.width() / 2
        if self._progress >= 1.0:
            self._draw_mode(painter, self.current_index, center_x, 1.0)
        else:
            progress = 1.0 - (1.0 - self._progress) ** 3
            travel = self.width() * 0.62
            self._draw_mode(painter, self._old_index, center_x + self._direction * travel * progress, 1.0 - progress)
            self._draw_mode(painter, self.current_index, center_x - self._direction * travel * (1.0 - progress), progress)

        painter.setPen(QColor(195, 220, 255, 220))
        arrow_font = QFont(self.font())
        arrow_font.setPointSize(18)
        painter.setFont(arrow_font)
        painter.drawText(12, 0, 28, self.height(), Qt.AlignmentFlag.AlignCenter, "‹")
        painter.drawText(self.width() - 40, 0, 28, self.height(), Qt.AlignmentFlag.AlignCenter, "›")


class CrystalBall(QWidget):
    """Crystal ball artwork with a sparkling glow and a result centered inside the glass."""
    def __init__(self):
        super().__init__()
        image_path = Path(__file__).resolve().parents[1] / "Subject 6.png"
        self.orb_image = QPixmap(str(image_path))
        self.setMinimumSize(500, 500)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self._glow_phase = 0.0
        self._glow_target = 0.0   # 1.0 while glowing, 0.0 when off
        self._glow_level = 0.0    # eased toward target, so glow fades in/out smoothly

        rng = random.Random(77)
        self._sparkles = []
        for _ in range(30):
            angle = rng.uniform(0, math.tau)
            dist = math.sqrt(rng.random()) * 1.08
            self._sparkles.append((
                math.cos(angle) * dist, math.sin(angle) * dist,
                rng.uniform(8, 20), rng.uniform(1.4, 3.0), rng.uniform(0, math.tau),
            ))

        self.result_label = QLabel("", self)
        self.result_label.setObjectName("orbResult")
        self.result_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.result_label.setWordWrap(True)
        self.result_label.hide()

        self._glow_timer = QTimer(self)
        self._glow_timer.setInterval(33)
        self._glow_timer.timeout.connect(self._advance_glow)

    def set_day_theme(self, is_day: bool):
        self.update()

    def set_glow_active(self, active: bool):
        self._glow_target = 1.0 if active else 0.0
        if active or self._glow_level > 0.0:
            if not self._glow_timer.isActive():
                self._glow_timer.start()
        self.update()

    def _advance_glow(self):
        self._glow_phase += 0.11
        if self._glow_level < self._glow_target:
            self._glow_level = min(self._glow_target, self._glow_level + 0.07)
        else:
            self._glow_level = max(self._glow_target, self._glow_level - 0.04)
        if self._glow_target == 0.0 and self._glow_level == 0.0:
            self._glow_timer.stop()
        self.update()

    def show_orb_result(self, text: str, glow: bool = True):
        self.result_label.setText(text)
        self.result_label.show()
        self.set_glow_active(glow)
        self._position_controls()
        self.result_label.raise_()

    def clear_orb_result(self):
        self.result_label.clear()
        self.result_label.hide()
        self.set_glow_active(False)

    def _image_layout(self):
        if self.orb_image.isNull():
            return self.orb_image, 0, 0
        max_width = min(int(self.width() * 0.82), 750)
        max_height = min(int(self.height() * 0.92), 780)
        image = self.orb_image.scaled(
            max_width, max_height,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        x = (self.width() - image.width()) // 2
        y = (self.height() - image.height()) // 2
        return image, x, y

    def _position_controls(self):
        image, x, y = self._image_layout()
        if image.isNull():
            return
        result_width = min(int(image.width() * 0.88), 540)
        result_height = max(120, int(image.height() * 0.30))
        result_x = x + (image.width() - result_width) // 2
        result_y = y + int(image.height() * 0.38) - result_height // 2
        self.result_label.setGeometry(result_x, result_y, result_width, result_height)
        if self.result_label.isVisible():
            self.result_label.raise_()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._position_controls()

    def _draw_sparkle(self, painter, sx: float, sy: float, size: float, alpha: int):
        # soft bloom behind the star
        bloom = QRadialGradient(sx, sy, size * 1.7)
        bloom.setColorAt(0.0, QColor(200, 225, 255, int(alpha * 0.55)))
        bloom.setColorAt(1.0, QColor(150, 180, 255, 0))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(bloom)
        painter.drawEllipse(QPointF(sx, sy), size * 1.7, size * 1.7)
        # 4-point star
        points = []
        for k in range(8):
            radius = size if k % 2 == 0 else size * 0.2
            angle = k * math.pi / 4 - math.pi / 2
            points.append(QPointF(sx + math.cos(angle) * radius, sy + math.sin(angle) * radius))
        painter.setBrush(QColor(255, 255, 255, alpha))
        painter.drawPolygon(QPolygonF(points))

    def paintEvent(self, event):
        if self.orb_image.isNull():
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        image, x, y = self._image_layout()
        center_x = x + image.width() / 2
        center_y = y + image.height() * 0.43
        level = self._glow_level
        pulse = 0.5 + 0.5 * math.sin(self._glow_phase * 1.3)
        if level > 0.0:
            radius = image.height() * (0.60 + 0.06 * pulse)
            halo = QRadialGradient(center_x, center_y, radius)
            strength = int(level * (90 + 110 * pulse))
            halo.setColorAt(0.0, QColor(170, 205, 255, strength))
            halo.setColorAt(0.45, QColor(120, 140, 255, int(strength * 0.5)))
            halo.setColorAt(1.0, QColor(96, 129, 255, 0))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(halo)
            painter.drawEllipse(int(center_x - radius), int(center_y - radius), int(radius * 2), int(radius * 2))
        painter.setOpacity(0.70)
        painter.drawPixmap(x, y, image)
        painter.setOpacity(1.0)

        if level > 0.0:
            rx = image.width() * 0.36
            ry = image.height() * 0.36
            for u, v, size, speed, offset in self._sparkles:
                twinkle = (0.5 + 0.5 * math.sin(self._glow_phase * speed + offset)) ** 3
                alpha = int(255 * twinkle * level)
                if alpha < 8:
                    continue
                self._draw_sparkle(
                    painter, center_x + u * rx, center_y + v * ry,
                    size * (0.4 + 0.6 * twinkle), alpha,
                )


class CrystalBallWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Crystal Ball")
        self.setMinimumSize(960, 780)
        self.resize(1280, 800)
        self.reader: SerialReader | None = None
        self.last_reading = None
        self._fortune_result: str | None = None
        self._advice_result: str | None = None
        self._ready_command = ""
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
        page.setContentsMargins(28, 14, 28, 12)
        page.setSpacing(4)

        header = QHBoxLayout()
        header.setSpacing(24)
        sensor_group = QHBoxLayout()
        sensor_group.setSpacing(18)

        def add_sensor_readout(title: str, unit: str, attribute: str):
            readout = QWidget()
            readout.setObjectName("sensorReadout")
            readout_layout = QVBoxLayout(readout)
            readout_layout.setContentsMargins(0, 0, 0, 0)
            readout_layout.setSpacing(2)
            title_label = QLabel(title)
            title_label.setObjectName("readoutTitle")
            value_row = QHBoxLayout()
            value_label = QLabel("—")
            value_label.setObjectName("readoutValue")
            setattr(self, attribute, value_label)
            unit_label = QLabel(unit)
            unit_label.setObjectName("readoutUnit")
            value_row.addWidget(value_label)
            value_row.addWidget(unit_label, 0, Qt.AlignmentFlag.AlignBottom)
            value_row.addStretch()
            readout_layout.addWidget(title_label)
            readout_layout.addLayout(value_row)
            sensor_group.addWidget(readout)

        add_sensor_readout("TEMPERATURE", "°C", "temp_value_label")
        add_sensor_readout("HUMIDITY", "%", "humidity_value_label")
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
        self.settings_button = QPushButton("⚙ SETTINGS")
        self.settings_button.setObjectName("settingsButton")
        self.settings_button.clicked.connect(self._open_settings)
        header.addWidget(self.settings_button, 0, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        page.addLayout(header)

        self.settings_dialog = QDialog(self)
        self.settings_dialog.setObjectName("settingsDialog")
        self.settings_dialog.setWindowTitle("Settings")
        self.settings_dialog.setMinimumWidth(420)
        settings_layout = QVBoxLayout(self.settings_dialog)
        settings_layout.setContentsMargins(24, 22, 24, 22)
        settings_layout.setSpacing(14)
        settings_title = QLabel("ARDUINO CONNECTION")
        settings_title.setObjectName("sectionTitle")
        settings_layout.addWidget(settings_title)
        settings_layout.addWidget(QLabel("SENSOR DATA"))
        self.light_card = SensorCard("LIGHT LEVEL", "ADC", "light")
        settings_layout.addWidget(self.light_card)

        port_row = QHBoxLayout()
        self.port_box = QComboBox()
        self.port_box.setMinimumWidth(230)
        self.refresh_button = QPushButton("REFRESH")
        self.refresh_button.clicked.connect(self._refresh_ports)
        port_row.addWidget(self.port_box, 1)
        port_row.addWidget(self.refresh_button)
        settings_layout.addWidget(QLabel("SERIAL PORT"))
        settings_layout.addLayout(port_row)

        baud_row = QHBoxLayout()
        self.baud_box = QComboBox()
        self.baud_box.addItems(map(str, BAUD_RATES))
        self.baud_box.setCurrentText("9600")
        baud_row.addWidget(QLabel("BAUD RATE"))
        baud_row.addStretch()
        baud_row.addWidget(self.baud_box)
        settings_layout.addLayout(baud_row)

        self.connect_button = QPushButton("CONNECT")
        self.connect_button.setObjectName("connectButton")
        self.connect_button.clicked.connect(self._toggle_connection)
        self.connection_label = QLabel("Not connected")
        self.connection_label.setObjectName("connectionLabel")
        settings_layout.addWidget(self.connect_button)
        settings_layout.addWidget(self.connection_label)
        close_settings_button = QPushButton("CLOSE")
        close_settings_button.clicked.connect(self.settings_dialog.close)
        settings_layout.addWidget(close_settings_button)

        self.environment_label = QLabel("")
        self.environment_label.setObjectName("environment")
        self.mode_label = QLabel("NIGHT MODE")
        self.mode_label.setObjectName("modeLabel")

        self.crystal_ball = CrystalBall()
        page.addWidget(self.crystal_ball, 1, Qt.AlignmentFlag.AlignCenter)

        self.action_stack = QStackedWidget()
        self.action_stack.setObjectName("actionStack")
        self.action_stack.setFixedSize(560, 96)

        # 1) START page
        self.start_page = QWidget()
        start_page_layout = QHBoxLayout(self.start_page)
        start_page_layout.setContentsMargins(0, 0, 0, 0)
        start_page_layout.addStretch(1)
        self.start_button = QPushButton("START")
        self.start_button.setObjectName("roundActionButton")
        self.start_button.setFixedSize(84, 84)
        self.start_button.clicked.connect(self._open_modes)
        start_page_layout.addWidget(self.start_button, 0, Qt.AlignmentFlag.AlignCenter)
        start_page_layout.addStretch(1)

        # 2) MENU page: looping carousel + SELECT button
        self.mode_page = QWidget()
        mode_page_layout = QVBoxLayout(self.mode_page)
        mode_page_layout.setContentsMargins(0, 0, 0, 0)
        mode_page_layout.setSpacing(10)
        self.mode_carousel = ModeCarousel()
        self.mode_carousel.setFixedSize(560, 84)
        self.select_button = QPushButton("SELECT")
        self.select_button.setObjectName("pillButton")
        self.select_button.setFixedSize(150, 40)
        self.select_button.clicked.connect(self._confirm_mode)
        mode_page_layout.addWidget(self.mode_carousel, 0, Qt.AlignmentFlag.AlignHCenter)
        mode_page_layout.addWidget(self.select_button, 0, Qt.AlignmentFlag.AlignHCenter)

        # 3) HOME page (shown after a result)
        self.home_page = QWidget()
        home_page_layout = QHBoxLayout(self.home_page)
        home_page_layout.setContentsMargins(0, 0, 0, 0)
        home_page_layout.addStretch(1)
        self.home_button = QPushButton("HOME")
        self.home_button.setObjectName("roundActionButton")
        self.home_button.setFixedSize(84, 84)
        self.home_button.clicked.connect(self._return_home)
        home_page_layout.addWidget(self.home_button, 0, Qt.AlignmentFlag.AlignCenter)
        home_page_layout.addStretch(1)

        # 4) READY page (lie detector START / advice 질문하기)
        self.ready_page = QWidget()
        ready_page_layout = QHBoxLayout(self.ready_page)
        ready_page_layout.setContentsMargins(0, 0, 0, 0)
        ready_page_layout.addStretch(1)
        self.ready_button = QPushButton("START")
        self.ready_button.setObjectName("roundActionButton")
        self.ready_button.setFixedSize(84, 84)
        self.ready_button.clicked.connect(self._on_ready_clicked)
        ready_page_layout.addWidget(self.ready_button, 0, Qt.AlignmentFlag.AlignCenter)
        ready_page_layout.addStretch(1)

        # 5) BLANK page (while the device is working)
        self.blank_page = QWidget()

        for widget in (self.start_page, self.mode_page, self.home_page, self.ready_page, self.blank_page):
            self.action_stack.addWidget(widget)
        page.addWidget(self.action_stack, 0, Qt.AlignmentFlag.AlignHCenter)
        page.addWidget(self.environment_label, 0, Qt.AlignmentFlag.AlignHCenter)
        self.fortune_panel = QLabel("")
        self.fortune_panel.setObjectName("fortunePanel")
        self.fortune_panel.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.fortune_panel.setWordWrap(True)
        self.fortune_panel.hide()
        page.addWidget(self.fortune_panel)
        page.addStretch(1)

        bottom = QHBoxLayout()
        bottom.addWidget(self.mode_label, 0, Qt.AlignmentFlag.AlignLeft)
        bottom.addStretch(1)
        footer = QLabel("CRYSTAL BALL  ·  HOME SENSOR LINK")
        footer.setObjectName("footer")
        bottom.addWidget(footer, 0, Qt.AlignmentFlag.AlignRight)
        page.addLayout(bottom)
        self._show_start_action()

    # ----- action area helpers -------------------------------------------------
    def _set_action(self, widget: QWidget, height: int = 96):
        self.action_stack.setFixedHeight(height)
        self.action_stack.setCurrentWidget(widget)

    def _show_start_action(self):
        self.crystal_ball.clear_orb_result()
        self._set_action(self.start_page)

    def _show_home_action(self):
        self._set_action(self.home_page)

    def _show_blank_action(self):
        self._set_action(self.blank_page, 20)

    def _show_ready_action(self, button_text: str, command: str):
        self._ready_command = command
        self.ready_button.setText(button_text)
        self._set_action(self.ready_page)

    def _open_modes(self):
        self.mode_carousel.select_index(1)
        self._set_action(self.mode_page, 140)

    def _confirm_mode(self):
        self._on_mode_selected(self.mode_carousel.current_mode())

    def _return_home(self):
        if self.reader and self.reader.isRunning():
            self.reader.send_command("CMD,HOME")
        self._show_home()

    def _on_ready_clicked(self):
        if not self.reader or not self.reader.isRunning():
            self.environment_label.setText("Connect to the Arduino in Settings first.")
            return
        self.environment_label.clear()
        self.reader.send_command(self._ready_command)
        self._show_blank_action()

    # ----- settings / serial ---------------------------------------------------
    def _open_settings(self):
        self._refresh_ports()
        self.settings_dialog.open()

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
            self.port_box.addItem("No ports found", "")

    def _toggle_connection(self):
        if self.reader and self.reader.isRunning():
            self.reader.stop()
            self.reader = None
            self.connect_button.setText("CONNECT")
            self.connection_label.setText("Not connected")
            return
        port = self.port_box.currentData()
        if not port:
            QMessageBox.information(self, "Serial Port", "Connect the Arduino and refresh the port list.")
            return
        self.reader = SerialReader(port, int(self.baud_box.currentText()))
        self.reader.line_received.connect(self._handle_line)
        self.reader.connection_lost.connect(self._connection_lost)
        self.reader.start()
        self.connect_button.setText("DISCONNECT")
        self.connection_label.setText(f"Connecting · {port}")

    def _handle_line(self, line: str):
        fields = [field.strip() for field in line.strip().split(",")]
        # LIE,DATA diagnostics are intentionally ignored: only TRUTH / LIAR is shown.
        if len(fields) == 7 and fields[:2] == ["LIE", "DATA"]:
            return
        event = parse_device_event(line)
        if event is DeviceEvent.OFF:
            self._show_off()
        elif event is DeviceEvent.HOME:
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
        self.temp_value_label.setText(f"{reading.temperature:.1f}")
        self.humidity_value_label.setText(f"{reading.humidity:.1f}")
        self.light_card.set_value(f"{reading.light:g}")
        is_day = reading.light >= DAY_THRESHOLD
        self._apply_theme(is_day)
        self.mode_label.setText("DAY MODE" if is_day else "NIGHT MODE")
        self.connection_label.setText("Receiving sensor data")

    def _apply_theme(self, is_day: bool):
        self.crystal_ball.set_day_theme(is_day)
        self.scene_background.set_day_theme(is_day)
        if is_day:
            self.setStyleSheet(_DAY_STYLE)
        else:
            self.setStyleSheet(_NIGHT_STYLE)

    def _on_mode_selected(self, mode: str):
        self._show_start_action()
        self._select_mode(mode)

    def _select_mode(self, mode: str):
        if mode == "fortune":
            command = "CMD,FORTUNE"
            hint = "The crystal ball is reading your fortune…"
        elif mode == "lie":
            command = "CMD,LIE"
            hint = "Switching to Lie Detector…"
        elif mode == "advice":
            command = "CMD,ADVICE"
            hint = "Switching to Advice…"
        else:
            return
        if not self.reader or not self.reader.isRunning():
            self.environment_label.setText("Connect to the Arduino in Settings first.")
            return
        self.reader.send_command(command)
        self.environment_label.setText(hint)

    # ----- lie detector --------------------------------------------------------
    def _show_lie_ready(self):
        self._fortune_result = None
        self._advice_result = None
        self.fortune_panel.hide()
        self.crystal_ball.show_orb_result(
            "센서에 손을 올리고 질문한 뒤\nSTART를 눌러 주세요", glow=False)
        self._show_ready_action("START", "CMD,LIE")
        self.environment_label.clear()

    def _show_lie_measuring(self):
        self.fortune_panel.hide()
        self.crystal_ball.show_orb_result("손을 센서에 올린 채 잠시 기다려 주세요")
        self._show_blank_action()
        self.environment_label.clear()

    def _show_lie_result(self, is_liar: bool):
        self.fortune_panel.clear()
        self.fortune_panel.hide()
        self.crystal_ball.show_orb_result("LIAR" if is_liar else "TRUTH")
        self._show_home_action()
        self.environment_label.clear()

    def _show_lie_sensor_error(self):
        self._show_start_action()
        self.fortune_panel.clear()
        self.fortune_panel.hide()
        self.environment_label.setText("Could not read the sensor. Check it and try again.")

    # ----- fortune -------------------------------------------------------------
    def _show_fortune_spinning(self):
        self._fortune_result = None
        self._advice_result = None
        self.fortune_panel.clear()
        self.fortune_panel.hide()
        self.crystal_ball.clear_orb_result()
        self.crystal_ball.set_glow_active(True)
        self._show_blank_action()
        self.environment_label.setText("Reading your fortune… Please wait for the result.")

    def _show_fortune_result(self):
        if self._fortune_result is None:
            self._fortune_result = random.choice(LOCAL_FORTUNES)
        self.fortune_panel.clear()
        self.fortune_panel.hide()
        self.crystal_ball.show_orb_result(f"TODAY'S FORTUNE\n{self._fortune_result}")
        self._show_home_action()
        self.environment_label.clear()

    # ----- advice --------------------------------------------------------------
    def _show_advice_ready(self):
        self._fortune_result = None
        self._advice_result = None
        self.fortune_panel.hide()
        self.crystal_ball.show_orb_result("궁금한 것을 물어보세요", glow=False)
        self._show_ready_action("질문하기", "CMD,ADVICE")
        self.environment_label.clear()

    def _show_advice_spinning(self):
        self._advice_result = None
        self.fortune_panel.hide()
        self.crystal_ball.show_orb_result("생각하는 중…")
        self._show_blank_action()
        self.environment_label.clear()

    def _show_advice_result(self):
        if self._advice_result is None:
            with ADVICE_FILE.open(encoding="utf-8") as advice_file:
                advice_messages = tuple(json.load(advice_file))
            if not advice_messages:
                self.environment_label.setText("No advice messages are available.")
                return
            self._advice_result = random.choice(advice_messages)
        self.fortune_panel.clear()
        self.fortune_panel.hide()
        self.crystal_ball.show_orb_result(f"ADVICE\n{self._advice_result}")
        self._show_home_action()
        self.environment_label.clear()

    # ----- home / off ----------------------------------------------------------
    def _show_home(self):
        self._show_start_action()
        self._fortune_result = None
        self._advice_result = None
        self.fortune_panel.clear()
        self.fortune_panel.hide()
        self.environment_label.clear()

    def _show_off(self):
        self._show_start_action()
        self._fortune_result = None
        self._advice_result = None
        self.fortune_panel.clear()
        self.fortune_panel.hide()
        self.environment_label.setText("Power is off. Hold the HOME switch for 2 seconds, then choose a mode.")

    def _update_clock(self):
        self.clock_label.setText(datetime.now().strftime("%H:%M:%S"))

    def _connection_lost(self, message: str):
        self.connection_label.setText("Connection error")
        self.environment_label.setText(f"Check the serial connection: {message}")
        self.connect_button.setText("CONNECT")

    def closeEvent(self, event):
        if self.reader and self.reader.isRunning():
            self.reader.stop()
        super().closeEvent(event)


_COMMON = """
QWidget { font-family: 'Avenir Next', 'Segoe UI', 'Malgun Gothic', 'Apple SD Gothic Neo', sans-serif; font-size: 14px; }
QLabel { color: #ffffff; }
QLabel#eyebrow { font-size: 10px; font-weight: 700; letter-spacing: 2px; }
QLabel#appTitle { font-size: 34px; font-weight: 700; }
QLabel#clockCaption { font-size: 10px; font-weight: 700; letter-spacing: 2px; }
QLabel#clock { font-size: 21px; font-weight: 600; }
QLabel#cardTitle, QLabel#muted, QLabel#connectionLabel { font-size: 12px; }
QLabel#cardValue { font-size: 35px; font-weight: 650; }
QLabel#readoutTitle { font-size: 12px; font-weight: 600; color: rgba(255,255,255,210); }
QLabel#readoutValue { font-size: 30px; font-weight: 700; }
QLabel#readoutUnit { font-size: 13px; padding-bottom: 4px; }
QLabel#cardUnit { font-size: 14px; padding-bottom: 5px; }
QLabel#sectionTitle { font-size: 19px; font-weight: 650; }
QLabel#environment { font-size: 13px; font-weight: 600; padding: 4px 2px; }
QLabel#modeLabel { font-size: 12px; font-weight: 700; letter-spacing: 2px; color: rgba(255,255,255,215); }
QLabel#message { padding: 10px 14px; border-radius: 12px; }
QLabel#fortunePanel { padding: 18px 24px; border-radius: 18px; font-size: 18px; font-weight: 650; }
QLabel#orbResult { background: rgba(5, 11, 34, 220); border: 1px solid rgba(210, 225, 255, 225); border-radius: 18px; padding: 10px 18px; font-size: 18px; font-weight: 700; color: #ffffff; }
QLabel#footer { font-size: 10px; letter-spacing: 1.6px; }
QFrame#sensorCard { border-radius: 18px; }
QComboBox, QPushButton { border-radius: 10px; padding: 7px 10px; }
QComboBox { min-height: 18px; }
QPushButton { font-weight: 600; }
QPushButton#modeButton { font-size: 15px; }
QPushButton#connectButton { font-weight: 700; }
QPushButton#settingsButton { padding: 9px 14px; font-size: 14px; }
QPushButton#roundActionButton { min-width: 84px; max-width: 84px; min-height: 84px; max-height: 84px; padding: 0; border-radius: 42px; background: qradialgradient(cx:0.35, cy:0.3, radius:0.9, fx:0.35, fy:0.3, stop:0 rgba(120,160,255,235), stop:0.55 rgba(40,60,150,235), stop:1 rgba(10,18,56,240)); color: #ffffff; border: 2px solid rgba(205,229,255,245); font-size: 13px; font-weight: 800; letter-spacing: 2px; }
QPushButton#roundActionButton:hover { background: qradialgradient(cx:0.35, cy:0.3, radius:0.9, fx:0.35, fy:0.3, stop:0 rgba(170,200,255,245), stop:0.55 rgba(80,110,215,240), stop:1 rgba(25,40,110,245)); border: 3px solid #ffffff; }
QPushButton#roundActionButton:pressed { background: rgba(20,32,90,245); }
QPushButton#pillButton { min-width: 150px; max-width: 150px; min-height: 40px; max-height: 40px; padding: 0; border-radius: 20px; background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 rgba(110,150,250,235), stop:1 rgba(35,55,140,240)); color: #ffffff; border: 2px solid rgba(205,229,255,245); font-size: 13px; font-weight: 800; letter-spacing: 2px; }
QPushButton#pillButton:hover { background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 rgba(160,195,255,245), stop:1 rgba(70,100,210,245)); border: 3px solid #ffffff; }
QPushButton#pillButton:pressed { background: rgba(20,32,90,245); }
QComboBox::drop-down { border: 0; width: 22px; }
"""

_NIGHT_STYLE = _COMMON + """
QWidget#root { background: transparent; color: #ffffff; }
QDialog#settingsDialog { background-color: #20213f; color: #ffffff; }
QDialog#settingsDialog QLabel { color: #ffffff; }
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
QPushButton#connectButton { background: rgba(90,73,157,195); border: 1px solid rgba(255,255,255,195); color: white; }
QComboBox { background: rgba(28,31,75,130); color: #ffffff; border: 1px solid rgba(255,255,255,165); }
QComboBox QAbstractItemView { background: #292b62; color: #ffffff; selection-background-color: #7860bb; }
QLabel#dot_temp { color: #f4b17b; } QLabel#dot_humidity { color: #87c8ec; } QLabel#dot_light { color: #f4d57c; }
""" + _COMMON.split("QPushButton#roundActionButton {", 1)[0][:0]

_DAY_STYLE = _COMMON + """
QWidget#root { background: transparent; color: #ffffff; }
QDialog#settingsDialog { background-color: #18345b; color: #ffffff; }
QDialog#settingsDialog QLabel { color: #ffffff; }
QLabel#eyebrow, QLabel#muted, QLabel#cardTitle, QLabel#cardUnit,
QLabel#connectionLabel, QLabel#footer, QLabel#clockCaption { color: rgba(255,255,255,225); }
QLabel#cardTitle, QLabel#cardUnit { color: rgba(255,255,255,240); }
QFrame#sensorCard { background: rgba(255,255,255,60); border: 1px solid rgba(255,255,255,220); }
QLabel#cardValue, QLabel#clock, QLabel#environment { color: #ffffff; }
QLabel#message { background: rgba(255,255,255,62); color: #ffffff; border: 1px solid rgba(255,255,255,200); }
QLabel#fortunePanel { background: rgba(103, 69, 162, 220); color: #ffffff; border: 1px solid rgba(255,255,255,230); }
QPushButton { background: rgba(255,255,255,55); color: #ffffff; border: 1px solid rgba(255,255,255,220); }
QPushButton:hover { background: rgba(255,255,255,105); border: 2px solid #ffffff; }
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
