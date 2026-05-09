# -*- coding: utf-8 -*-
"""Instrument-facing code for the QCM200 monitor."""

from __future__ import annotations

from typing import Tuple

import serial
import serial.tools.list_ports


DEFAULT_BAUD_RATE = 9600
DEFAULT_GATE_TIME = 1.0  # seconds


class QCM200:
    """
    Interface for QCM200 quartz crystal microbalance via RS232.

    Commands:
        'I' - Get identification
        'F' - Get frequency (Hz)
        'R' - Get resistance (Ohm)
    """

    def __init__(
        self,
        port: str,
        baud_rate: int = DEFAULT_BAUD_RATE,
        gate_time: float = DEFAULT_GATE_TIME,
        timeout: float = 1.0,
    ):
        self.port = port
        self.baud_rate = baud_rate
        self.gate_time = gate_time
        self.timeout = timeout
        self._term_char = b"\r"

        try:
            self.ser = serial.Serial(
                port=port,
                baudrate=baud_rate,
                timeout=timeout,
                write_timeout=timeout,
                bytesize=serial.EIGHTBITS,
                parity=serial.PARITY_NONE,
                stopbits=serial.STOPBITS_ONE,
            )
        except Exception as e:
            raise ConnectionError(f"Could not open serial port {port}: {e}") from e

    def send_command(self, cmd: str) -> str:
        """Send a command and return the response."""
        if not self.ser or not self.ser.is_open:
            raise IOError("Serial port is not open")

        try:
            self.ser.reset_input_buffer()
            self.ser.write(cmd.encode("ascii") + self._term_char)
            self.ser.flush()
            # QCM200 responses are commonly CR-terminated. readline() waits for LF,
            # so read_until(CR) gives a snappier UI.
            response = self.ser.read_until(self._term_char)
        except serial.SerialException as e:
            raise IOError(f"Serial communication error: {e}") from e

        return response.decode("ascii", errors="ignore").strip()

    def check_id(self) -> Tuple[str, str, str, str]:
        """Check instrument identification. Returns (model, version, serial, date)."""
        resp = self.send_command("I")
        parts = resp.split("_")
        if len(parts) != 4 or "QCM200" not in resp:
            raise ValueError(f"Invalid identification response: {resp!r}")
        return tuple(parts)  # type: ignore[return-value]

    def get_frequency(self) -> float:
        """Get current frequency reading in Hz, or NaN if read fails."""
        try:
            return float(self.send_command("F"))
        except (ValueError, IOError):
            return float("nan")

    def get_resistance(self) -> float:
        """Get current resistance reading in Ohm, or NaN if read fails."""
        try:
            return float(self.send_command("R"))
        except (ValueError, IOError):
            return float("nan")

    def get_data(self) -> Tuple[float, float]:
        """Get both frequency and resistance. Returns (freq_Hz, res_Ohm)."""
        return self.get_frequency(), self.get_resistance()

    def disconnect(self) -> None:
        """Close the serial connection."""
        if self.ser and self.ser.is_open:
            self.ser.close()

    def is_connected(self) -> bool:
        """Check if serial port is open."""
        return self.ser is not None and self.ser.is_open


def available_serial_ports() -> list[tuple[str, str]]:
    """Return display labels plus raw device names for available serial ports."""
    ports: list[tuple[str, str]] = []
    for port in serial.tools.list_ports.comports():
        label = f"{port.device} — {port.description}"
        ports.append((label, port.device))
    return ports
