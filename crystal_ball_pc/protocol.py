"""HOME CSV line parsing for the Crystal Ball Arduino project."""

from dataclasses import dataclass
import math


@dataclass(frozen=True)
class SensorReading:
    temperature: float
    humidity: float
    light: float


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
