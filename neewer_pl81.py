# SPDX-License-Identifier: GPL-3.0-or-later
"""Controlador serie USB para el foco LED Neewer PL81 Pro."""

from __future__ import annotations

import glob
import json
import os
import termios
import time
from pathlib import Path
from typing import Any

DEFAULT_BY_ID = "/dev/serial/by-id/usb-1a86_USB_Serial-if00-port0"
FALLBACK_PORT = "/dev/ttyUSB0"

MIN_BRIGHTNESS = 0
MAX_BRIGHTNESS = 100
MIN_TEMPERATURE = 2900
MAX_TEMPERATURE = 7000

PROFILES: dict[str, dict[str, Any]] = {
    "cold": {"label": "Fría", "brightness": 100, "temperature": 7000},
    "sunlight": {"label": "Luz día", "brightness": 28, "temperature": 5600},
    "afternoon": {"label": "Tarde", "brightness": 16, "temperature": 5000},
    "sunset": {"label": "Atardecer", "brightness": 16, "temperature": 4500},
    "candle": {"label": "Vela", "brightness": 28, "temperature": 3400},
}


def clamp(val: int, lo: int, hi: int) -> int:
    """Limita un entero al rango [lo, hi]."""
    return max(lo, min(hi, int(val)))


def kelvin_to_temp_byte(kelvin: int) -> int:
    """Convierte temperatura en Kelvin (2900-7000) al byte del protocolo Neewer."""
    k = clamp(kelvin, MIN_TEMPERATURE, MAX_TEMPERATURE)
    return ((k - 2900) * 40 // 4100) + 1


def make_frame(on: bool, brightness: int, kelvin: int) -> bytes:
    """Construye la trama serie de 8 bytes para el foco Neewer PL81 Pro."""
    b = clamp(brightness, MIN_BRIGHTNESS, MAX_BRIGHTNESS)
    t = kelvin_to_temp_byte(kelvin)
    pwr = 1 if on else 0
    frame = [0x3A, 0x02, 0x03, pwr, b, t, 0x00]
    checksum = sum(frame[:6]) & 0xFF
    frame.append(checksum)
    return bytes(frame)


def resolve_port(port: str | None = None) -> str:
    """Devuelve el puerto serie especificado o detecta el dongle CH340 por by-id."""
    if port:
        return port
    if os.path.exists(DEFAULT_BY_ID):
        return DEFAULT_BY_ID
    matches = sorted(glob.glob("/dev/serial/by-id/*1a86*"))
    if matches:
        return matches[0]
    return FALLBACK_PORT


def state_path() -> Path:
    """Ruta XDG del archivo de estado guardado."""
    xdg_state = os.environ.get("XDG_STATE_HOME")
    base = Path(xdg_state) if xdg_state else Path.home() / ".local" / "state"
    return base / "neewer-pl81" / "state.json"


def default_state() -> dict[str, Any]:
    """Estado inicial por defecto."""
    return {
        "power": False,
        "brightness": 35,
        "temperature": 5000,
    }


def load_state() -> dict[str, Any]:
    """Carga el último estado guardado o devuelve los valores por defecto."""
    path = state_path()
    defaults = default_state()
    if not path.exists():
        return defaults
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return defaults
    return {
        "power": bool(data.get("power", defaults["power"])),
        "brightness": clamp(data.get("brightness", defaults["brightness"]), MIN_BRIGHTNESS, MAX_BRIGHTNESS),
        "temperature": clamp(data.get("temperature", defaults["temperature"]), MIN_TEMPERATURE, MAX_TEMPERATURE),
    }


def save_state(state: dict[str, Any]) -> None:
    """Guarda el estado actual en disco."""
    path = state_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    clean = {
        "power": bool(state["power"]),
        "brightness": clamp(state["brightness"], MIN_BRIGHTNESS, MAX_BRIGHTNESS),
        "temperature": clamp(state["temperature"], MIN_TEMPERATURE, MAX_TEMPERATURE),
    }
    path.write_text(json.dumps(clean, indent=2) + "\n", encoding="utf-8")


def _configure_raw_115200(fd: int) -> None:
    """Configura el puerto serie en modo raw 115200 8N1 sin control de flujo."""
    attrs = termios.tcgetattr(fd)
    attrs[0] &= ~(
        termios.IGNBRK
        | termios.BRKINT
        | termios.PARMRK
        | termios.ISTRIP
        | termios.INLCR
        | termios.IGNCR
        | termios.ICRNL
        | termios.IXON
        | termios.IXOFF
        | termios.IXANY
    )
    attrs[1] &= ~termios.OPOST
    attrs[2] &= ~(termios.CSIZE | termios.PARENB | termios.CRTSCTS)
    attrs[2] |= termios.CS8 | termios.CREAD | termios.CLOCAL
    attrs[3] &= ~(termios.ECHO | termios.ECHONL | termios.ICANON | termios.ISIG | termios.IEXTEN)
    attrs[4] = termios.B115200
    attrs[5] = termios.B115200
    attrs[6][termios.VMIN] = 0
    attrs[6][termios.VTIME] = 5
    termios.tcsetattr(fd, termios.TCSANOW, attrs)


def _write_all(fd: int, data: bytes) -> None:
    """Escribe todos los bytes de forma segura."""
    view = memoryview(data)
    written = 0
    while written < len(data):
        written += os.write(fd, view[written:])


def send_state(
    on: bool,
    brightness: int,
    kelvin: int,
    port: str | None = None,
) -> dict[str, Any]:
    """Envía la trama de estado al foco Neewer PL81 Pro y guarda el estado."""
    target_port = resolve_port(port)
    clean_brightness = clamp(brightness, MIN_BRIGHTNESS, MAX_BRIGHTNESS)
    clean_temp = clamp(kelvin, MIN_TEMPERATURE, MAX_TEMPERATURE)
    frame = make_frame(on, clean_brightness, clean_temp)

    flags = os.O_RDWR | os.O_NOCTTY | getattr(os, "O_CLOEXEC", 0)
    fd = os.open(target_port, flags)
    try:
        _configure_raw_115200(fd)
        termios.tcflush(fd, termios.TCIOFLUSH)
        _write_all(fd, b"\x00\x00\x00\x00")
        termios.tcdrain(fd)
        time.sleep(0.08)
        time.sleep(0.06)
        _write_all(fd, frame)
        termios.tcdrain(fd)
        time.sleep(0.10)
    finally:
        os.close(fd)

    new_state = {
        "power": bool(on),
        "brightness": clean_brightness,
        "temperature": clean_temp,
    }
    save_state(new_state)
    return new_state
