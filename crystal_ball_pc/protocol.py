"""HOME CSV line parsing for the Crystal Ball Arduino project."""

from dataclasses import dataclass
from enum import Enum
import math


@dataclass(frozen=True)
class SensorReading:
    temperature: float
    humidity: float
    light: float


class DeviceEvent(Enum):
    OFF = "OFF"
    HOME = "HOME"
    FORTUNE_SPINNING = "FORTUNE_SPINNING"
    FORTUNE_RESULT = "FORTUNE_RESULT"
    FORTUNE_DONE = "FORTUNE_DONE"
    LIE = "LIE"
    LIE_MEASURING = "LIE_MEASURING"
    LIE_TRUTH = "LIE_TRUTH"
    LIE_LIAR = "LIE_LIAR"
    LIE_SENSOR_ERROR = "LIE_SENSOR_ERROR"
    ADVICE = "ADVICE"
    ADVICE_SPINNING = "ADVICE_SPINNING"
    ADVICE_DONE = "ADVICE_DONE"
    ADVICE_RESULT = "ADVICE_RESULT"


def parse_device_event(line: str) -> DeviceEvent | None:
    """Parse Arduino mode/fortune status messages; ignore unrelated lines."""
    text = line.strip()
    if ">" in text:
        text = text.rsplit(">", 1)[-1].strip()
    fields = [field.strip().upper() for field in text.split(",")]
    if fields in (["READY", "OFF"], ["MODE", "OFF"], ["STATE", "OFF"]):
        return DeviceEvent.OFF
    if fields in (["MODE", "HOME"], ["STATE", "HOME"]):
        return DeviceEvent.HOME
    if fields in (["FORTUNE", "START"], ["STATE", "FORTUNE", "SPINNING"]):
        return DeviceEvent.FORTUNE_SPINNING
    if fields == ["FORTUNE", "DONE"]:
        return DeviceEvent.FORTUNE_DONE
    if fields == ["STATE", "FORTUNE", "RESULT"]:
        return DeviceEvent.FORTUNE_RESULT
    if fields in (["MODE", "LIE"], ["STATE", "LIE"]):
        return DeviceEvent.LIE
    if fields in (["LIE", "MEASURING"], ["STATE", "LIE", "MEASURING"]):
        return DeviceEvent.LIE_MEASURING
    if fields in (["LIE", "RESULT", "TRUTH"], ["STATE", "LIE", "TRUTH"]):
        return DeviceEvent.LIE_TRUTH
    if fields in (["LIE", "RESULT", "LIAR"], ["STATE", "LIE", "LIAR"]):
        return DeviceEvent.LIE_LIAR
    if fields == ["LIE", "ERROR", "SENSOR"]:
        return DeviceEvent.LIE_SENSOR_ERROR
    if fields in (["MODE", "ADVICE"], ["STATE", "ADVICE"]):
        return DeviceEvent.ADVICE
    if fields in (["ADVICE", "START"], ["STATE", "ADVICE", "SPINNING"]):
        return DeviceEvent.ADVICE_SPINNING
    if fields == ["ADVICE", "DONE"]:
        return DeviceEvent.ADVICE_DONE
    if fields == ["STATE", "ADVICE", "RESULT"]:
        return DeviceEvent.ADVICE_RESULT
    return None


def parse_home_line(line: str) -> SensorReading | None:
    """Parse HOME,temp,humidity,light. Invalid or unrelated lines return None."""
    text = line.strip()
    # Also accept lines copied from Arduino Serial Monitor with its timestamp prefix.
    if ">" in text:
        text = text.rsplit(">", 1)[-1].strip()
    fields = [field.strip() for field in text.split(",")]
    if len(fields) != 4 or fields[0].upper() != "HOME":
        return None
    try:
        temperature, humidity, light = map(float, fields[1:])
    except ValueError:
        return None
    if not all(map(math.isfinite, (temperature, humidity, light))):
        return None
    if not 0 <= humidity <= 100 or not 0 <= light <= 1023:
        return None
    return SensorReading(temperature, humidity, light)
