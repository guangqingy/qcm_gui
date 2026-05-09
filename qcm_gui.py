# -*- coding: utf-8 -*-
"""
QCM200 Real-time Monitoring GUI — Tkinter version

Features
- Real-time frequency and resistance monitoring from QCM200 via serial
- Data logging to timestamped text files
- Live plotting with robust auto-scaling
- Detached snapshot viewer with independent axis controls and PNG export
- Tkinter layout with sidebar controls, metrics, and plot area

Run:
    python QCM_GUI.py

Dependencies:
    numpy, matplotlib, pyserial, tkinter
"""

from __future__ import annotations

from pathlib import Path
from typing import Optional, Tuple, List
import math
import time

import numpy as np
import serial
import serial.tools.list_ports

import tkinter as tk
from tkinter import ttk, filedialog, messagebox

import matplotlib as mpl
import matplotlib.pyplot as plt
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg, NavigationToolbar2Tk


# --------------------------- Global style ---------------------------
mpl.rcParams.update({
    "font.family": "sans-serif",
    "font.sans-serif": [
        "Helvetica Neue", "Arial", "Helvetica", "DejaVu Sans", "Liberation Sans",
        "Nimbus Sans", "sans-serif"
    ],
    "pdf.fonttype": 42,
    "ps.fonttype": 42,
    "svg.fonttype": "none",
})

DEFAULT_SAVE_DIR = str(Path.home() / "Desktop")
DEFAULT_BAUD_RATE = 9600
DEFAULT_GATE_TIME = 1.0  # seconds

CTRL_W = 450
WINDOW_SIZE = "1480x900"
WINDOW_MIN = (1180, 760)

# UI color tokens.
C_BLUE = "#3E6AE1"
C_BLUE_HOVER = "#3460D4"
C_WHITE = "#FFFFFF"
C_ASH = "#F4F4F4"
C_CARBON = "#171A20"
C_GRAPHITE = "#393C41"
C_PEWTER = "#5C5E62"
C_SILVER = "#8E8E8E"
C_CLOUD = "#EEEEEE"
C_PALE = "#D0D1D2"
C_BG = "#F7F8FA"
C_DANGER = "#C0392B"
C_DANGER_DARK = "#A93226"
C_SUCCESS_BG = "#ECFDF3"
C_SUCCESS_FG = "#027A48"
C_WARN_BG = "#FFF9E8"
C_WARN_FG = "#8A5B00"
C_BAD_BG = "#FFF1F0"
C_BAD_FG = "#B42318"
C_INFO_BG = "#EEF2FF"

# Backward-compatible aliases used by the plotting/acquisition code.
C_SURFACE = C_WHITE
C_SIDEBAR = C_WHITE
C_BORDER = C_CLOUD
C_TEXT = C_CARBON
C_MUTED = C_PEWTER
C_MUTED_2 = C_SILVER
C_PRIMARY = C_BLUE
C_PRIMARY_DARK = C_BLUE_HOVER
C_WARNING = C_WARN_FG
C_GRID = C_CLOUD
C_FREQ = C_BLUE
C_RES = C_DANGER

FONT_BODY = ("Helvetica Neue", 10)
FONT_SMALL = ("Helvetica Neue", 9)
FONT_TINY = ("Helvetica Neue", 8)
FONT_NAV = ("Helvetica Neue", 9)
FONT_NAV_BRAND = ("Helvetica Neue", 10, "bold")
FONT_TITLE = ("Helvetica Neue", 22)
FONT_SUBTITLE = ("Helvetica Neue", 10)
FONT_SECTION = ("Helvetica Neue", 8, "bold")
FONT_CARD_TITLE = ("Helvetica Neue", 11, "bold")
FONT_METRIC = ("Helvetica Neue", 28, "bold")
FONT_MONO = ("Menlo", 9)



# --------------------------- QCM200 Instrument ---------------------------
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
        """Get current frequency reading in Hz, or np.nan if read fails."""
        try:
            return float(self.send_command("F"))
        except (ValueError, IOError):
            return float("nan")

    def get_resistance(self) -> float:
        """Get current resistance reading in Ohm, or np.nan if read fails."""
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


# --------------------------- GUI ---------------------------
class QCM200MonitorGUI(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("QCM200 Real-time Monitor")
        self.geometry(WINDOW_SIZE)
        self.minsize(*WINDOW_MIN)
        self.configure(bg=C_BG)

        self._setup_ttk_style()

        # Device state
        self.qcm: Optional[QCM200] = None
        self._port_map: dict[str, str] = {}
        self.timer_id: Optional[str] = None
        self.acquire_start_time: Optional[float] = None

        # Logging state
        self.saving = False
        self.save_file: Optional[object] = None
        self.log_start_time: Optional[float] = None
        self.current_log_path: Optional[Path] = None

        # Data buffers
        self.time_data: List[float] = []
        self.freq_data: List[float] = []
        self.res_data: List[float] = []

        # Frozen snapshot buffers
        self.snapshot_time_data: List[float] = []
        self.snapshot_freq_data: List[float] = []
        self.snapshot_res_data: List[float] = []

        # Tk variables
        self.port_var = tk.StringVar()
        self.baud_var = tk.StringVar(value=str(DEFAULT_BAUD_RATE))
        self.gate_var = tk.StringVar(value=f"{DEFAULT_GATE_TIME:g}")

        self.status_var = tk.StringVar(value="Ready. Select a serial port and connect to QCM200.")
        self.connection_state_var = tk.StringVar(value="Disconnected")
        self.device_id_var = tk.StringVar(value="—")
        self.log_state_var = tk.StringVar(value="LOG OFF")
        self.log_file_var = tk.StringVar(value="—")

        self.freq_value_var = tk.StringVar(value="—")
        self.res_value_var = tk.StringVar(value="—")
        self.points_value_var = tk.StringVar(value="0")
        self.elapsed_value_var = tk.StringVar(value="0.0 s")
        self.plot_status_var = tk.StringVar(value="No data acquired yet.")

        # Matplotlib objects, assigned in builders
        self.fig: plt.Figure
        self.ax_freq: plt.Axes
        self.ax_res: plt.Axes
        self.canvas: FigureCanvasTkAgg

        self.snapshot_window: Optional[tk.Toplevel] = None
        self.snap_fig: Optional[plt.Figure] = None
        self.snap_ax_freq: Optional[plt.Axes] = None
        self.snap_ax_res: Optional[plt.Axes] = None
        self.snap_canvas: Optional[FigureCanvasTkAgg] = None

        self.protocol("WM_DELETE_WINDOW", self.destroy)

        self._build_layout()
        self._build_sidebar()
        self._build_main()
        self.refresh_ports(initial=True)
        self._update_button_states()

    # ---------- Style ----------
    def _setup_ttk_style(self) -> None:
        self.style = ttk.Style(self)
        try:
            self.style.theme_use("clam")
        except tk.TclError:
            pass

        self.option_add("*Font", FONT_BODY)
        self.option_add("*TCombobox*Listbox.font", FONT_BODY)

        self.style.configure(".", font=FONT_BODY, background=C_BG, foreground=C_GRAPHITE)
        self.style.configure("App.TFrame", background=C_BG)
        self.style.configure("Shell.TFrame", background=C_BG)
        self.style.configure("Sidebar.TFrame", background=C_WHITE)
        self.style.configure("Card.TFrame", background=C_WHITE)
        self.style.configure("CardAsh.TFrame", background=C_ASH)
        self.style.configure("Toolbar.TFrame", background=C_WHITE)

        self.style.configure("TLabel", background=C_BG, foreground=C_GRAPHITE)
        self.style.configure("Card.TLabel", background=C_WHITE, foreground=C_GRAPHITE, font=FONT_BODY)
        self.style.configure("CardTitle.TLabel", background=C_WHITE, foreground=C_CARBON, font=FONT_CARD_TITLE)
        self.style.configure("Muted.TLabel", background=C_WHITE, foreground=C_PEWTER, font=FONT_SMALL)
        self.style.configure("Silver.TLabel", background=C_WHITE, foreground=C_SILVER, font=FONT_SMALL)
        self.style.configure("SidebarMuted.TLabel", background=C_WHITE, foreground=C_PEWTER, font=FONT_SMALL)
        self.style.configure("Title.TLabel", background=C_BG, foreground=C_CARBON, font=FONT_TITLE)
        self.style.configure("Subtitle.TLabel", background=C_BG, foreground=C_PEWTER, font=FONT_SUBTITLE)
        self.style.configure("Section.TLabel", background=C_WHITE, foreground=C_SILVER, font=FONT_SECTION)
        self.style.configure("SectionAsh.TLabel", background=C_ASH, foreground=C_PEWTER, font=FONT_SECTION)
        self.style.configure("Metric.TLabel", background=C_WHITE, foreground=C_CARBON, font=FONT_METRIC)
        self.style.configure("MetricName.TLabel", background=C_WHITE, foreground=C_SILVER, font=FONT_SECTION)
        self.style.configure("MetricUnit.TLabel", background=C_WHITE, foreground=C_PEWTER, font=FONT_SMALL)
        self.style.configure("Mono.TLabel", background=C_WHITE, foreground=C_PEWTER, font=FONT_MONO)
        self.style.configure("Status.TLabel", background=C_WHITE, foreground=C_SILVER, font=FONT_SMALL)

        self.style.configure(
            "TEntry",
            fieldbackground=C_WHITE,
            foreground=C_CARBON,
            bordercolor=C_PALE,
            lightcolor=C_PALE,
            darkcolor=C_PALE,
            insertcolor=C_CARBON,
            padding=(8, 5),
        )
        self.style.map(
            "TEntry",
            bordercolor=[("focus", C_BLUE)],
            lightcolor=[("focus", C_BLUE)],
            darkcolor=[("focus", C_BLUE)],
        )
        self.style.configure(
            "TCombobox",
            fieldbackground=C_WHITE,
            background=C_WHITE,
            foreground=C_CARBON,
            bordercolor=C_PALE,
            lightcolor=C_PALE,
            darkcolor=C_PALE,
            arrowcolor=C_PEWTER,
            padding=(8, 4),
        )
        self.style.map(
            "TCombobox",
            bordercolor=[("focus", C_BLUE)],
            lightcolor=[("focus", C_BLUE)],
            darkcolor=[("focus", C_BLUE)],
            fieldbackground=[("readonly", C_WHITE)],
            foreground=[("readonly", C_CARBON)],
        )

        self.style.configure(
            "Primary.TButton",
            background=C_BLUE,
            foreground=C_WHITE,
            borderwidth=0,
            focusthickness=0,
            padding=(16, 7),
            font=("Helvetica Neue", 10),
        )
        self.style.map(
            "Primary.TButton",
            background=[("active", C_BLUE_HOVER), ("disabled", C_PALE)],
            foreground=[("disabled", C_WHITE)],
        )
        self.style.configure(
            "Secondary.TButton",
            background=C_WHITE,
            foreground=C_GRAPHITE,
            borderwidth=1,
            bordercolor=C_PALE,
            focusthickness=0,
            padding=(12, 6),
            font=("Helvetica Neue", 9),
        )
        self.style.map(
            "Secondary.TButton",
            background=[("active", C_ASH), ("disabled", C_WHITE)],
            foreground=[("disabled", C_SILVER)],
            bordercolor=[("active", C_PEWTER), ("disabled", C_CLOUD)],
        )
        self.style.configure(
            "Danger.TButton",
            background=C_WHITE,
            foreground="#8F3030",
            borderwidth=1,
            bordercolor="#E8CACA",
            focusthickness=0,
            padding=(12, 6),
            font=("Helvetica Neue", 9, "bold"),
        )
        self.style.map(
            "Danger.TButton",
            background=[("active", "#FFF4F4"), ("disabled", C_WHITE)],
            foreground=[("active", "#7A2323"), ("disabled", C_SILVER)],
            bordercolor=[("active", "#D7AAAA"), ("disabled", C_CLOUD)],
        )
        self.style.configure(
            "Ghost.TButton",
            background=C_WHITE,
            foreground=C_GRAPHITE,
            borderwidth=1,
            bordercolor="#D7DCE6",
            focusthickness=0,
            padding=(10, 5),
            font=("Helvetica Neue", 9, "bold"),
        )
        self.style.map(
            "Ghost.TButton",
            background=[("active", C_ASH)],
            bordercolor=[("active", "#C2C8D4")],
            foreground=[("active", C_CARBON)],
        )

        for name, bg, fg in [
            ("PillNeutral.TLabel", C_ASH, C_PEWTER),
            ("PillGood.TLabel", C_SUCCESS_BG, C_SUCCESS_FG),
            ("PillWarn.TLabel", C_WARN_BG, C_WARN_FG),
            ("PillBad.TLabel", C_BAD_BG, C_BAD_FG),
            ("PillBlue.TLabel", C_INFO_BG, C_BLUE),
        ]:
            self.style.configure(name, background=bg, foreground=fg, font=("Helvetica Neue", 8, "bold"), padding=(7, 2))

    # ---------- Layout helpers ----------
    def _card(self, parent: tk.Widget, padding: Tuple[int, int, int, int] = (12, 10, 12, 10)) -> Tuple[tk.Frame, ttk.Frame]:
        outer = tk.Frame(
            parent,
            bg=C_WHITE,
            bd=0,
            highlightthickness=1,
            highlightbackground=C_CLOUD,
            highlightcolor=C_CLOUD,
        )
        inner = ttk.Frame(outer, style="Card.TFrame", padding=padding)
        inner.pack(fill="both", expand=True)
        return outer, inner

    def _section_title(self, parent: tk.Widget, text: str, subtitle: Optional[str] = None) -> None:
        ttk.Label(parent, text=text.upper(), style="Section.TLabel").pack(anchor="w")
        if subtitle:
            ttk.Label(parent, text=subtitle, style="Muted.TLabel", wraplength=390).pack(anchor="w", pady=(5, 10))
        else:
            ttk.Frame(parent, height=7, style="Card.TFrame").pack(fill="x")

    def _kv_row(self, parent: tk.Widget, row: int, key: str, var: tk.StringVar, *, badge: bool = False) -> ttk.Label:
        ttk.Label(parent, text=key, style="Muted.TLabel").grid(row=row, column=0, sticky="w", pady=5)
        style = "PillNeutral.TLabel" if badge else "Card.TLabel"
        lbl = ttk.Label(parent, textvariable=var, style=style, wraplength=300)
        lbl.grid(row=row, column=1, sticky="e", pady=5, padx=(8, 0))
        return lbl

    def _separator(self, parent: tk.Widget, pady: Tuple[int, int] = (10, 10)) -> None:
        tk.Frame(parent, bg=C_CLOUD, height=1).pack(fill="x", pady=pady)

    # ---------- Build UI ----------
    def _build_layout(self) -> None:
        self.grid_rowconfigure(0, weight=1)
        self.grid_columnconfigure(0, weight=1)

        self.shell = ttk.Frame(self, style="Shell.TFrame")
        self.shell.grid(row=0, column=0, sticky="nsew")
        self.shell.grid_rowconfigure(0, weight=1)
        self.shell.grid_columnconfigure(0, minsize=CTRL_W, weight=0)
        self.shell.grid_columnconfigure(1, weight=1)

        self.sidebar = ttk.Frame(self.shell, style="Sidebar.TFrame", padding=(14, 16, 14, 16))
        self.sidebar.grid(row=0, column=0, sticky="nsew")
        self.sidebar.configure(width=CTRL_W)
        self.sidebar.grid_propagate(False)

        self.main = ttk.Frame(self.shell, style="App.TFrame", padding=(22, 20, 22, 14))
        self.main.grid(row=0, column=1, sticky="nsew")
        self.main.grid_columnconfigure(0, weight=1)
        self.main.grid_rowconfigure(2, weight=1)


    def _build_sidebar(self) -> None:
        # Intro card
        card, body = self._card(self.sidebar, padding=(12, 12, 12, 12))
        card.pack(fill="x", pady=(0, 12))
        ttk.Label(body, text="ACQUISITION CONTROL", style="Section.TLabel").pack(anchor="w")
        ttk.Label(body, text="QCM200 serial console", style="CardTitle.TLabel").pack(anchor="w", pady=(6, 2))
        ttk.Label(
            body,
            text="Configure the RS232 connection, start/stop logging, and freeze clean snapshots for export.",
            style="Muted.TLabel",
            wraplength=390,
        ).pack(anchor="w")

        # Device setup card
        card, body = self._card(self.sidebar)
        card.pack(fill="x", pady=(0, 12))
        self._section_title(body, "Device", "Choose a COM/serial port and polling interval.")

        ttk.Label(body, text="Serial Port", style="Muted.TLabel").pack(anchor="w")
        port_row = ttk.Frame(body, style="Card.TFrame")
        port_row.pack(fill="x", pady=(4, 8))
        self.port_combo = ttk.Combobox(port_row, textvariable=self.port_var, state="readonly")
        self.port_combo.pack(side="left", fill="x", expand=True)
        ttk.Button(port_row, text="Refresh", style="Ghost.TButton", command=self.refresh_ports).pack(side="left", padx=(6, 0))

        fields = ttk.Frame(body, style="Card.TFrame")
        fields.pack(fill="x", pady=(0, 10))
        fields.grid_columnconfigure(1, weight=1)
        fields.grid_columnconfigure(3, weight=1)

        ttk.Label(fields, text="Baud", style="Muted.TLabel").grid(row=0, column=0, sticky="w", padx=(0, 6))
        self.baud_entry = ttk.Entry(fields, textvariable=self.baud_var, width=10)
        self.baud_entry.grid(row=0, column=1, sticky="ew", padx=(0, 10))

        ttk.Label(fields, text="Gate (s)", style="Muted.TLabel").grid(row=0, column=2, sticky="w", padx=(0, 6))
        self.gate_entry = ttk.Entry(fields, textvariable=self.gate_var, width=10)
        self.gate_entry.grid(row=0, column=3, sticky="ew")

        btns = ttk.Frame(body, style="Card.TFrame")
        btns.pack(fill="x")
        btns.grid_columnconfigure(0, weight=1)
        btns.grid_columnconfigure(1, weight=1)
        self.connect_btn = ttk.Button(btns, text="Connect", style="Primary.TButton", command=self.connect_device)
        self.connect_btn.grid(row=0, column=0, sticky="ew", padx=(0, 4))
        self.disconnect_btn = ttk.Button(btns, text="Disconnect", style="Secondary.TButton", command=self.disconnect_device)
        self.disconnect_btn.grid(row=0, column=1, sticky="ew", padx=(4, 0))

        # Session card
        card, body = self._card(self.sidebar)
        card.pack(fill="x", pady=(0, 12))
        self._section_title(body, "Session")

        info_grid = ttk.Frame(body, style="Card.TFrame")
        info_grid.pack(fill="x")
        info_grid.grid_columnconfigure(1, weight=1)
        self.connection_badge = self._kv_row(info_grid, 0, "State", self.connection_state_var, badge=True)
        self.log_badge = self._kv_row(info_grid, 1, "Logging", self.log_state_var, badge=True)
        self.device_id_label = self._kv_row(info_grid, 2, "Device ID", self.device_id_var)
        self.log_file_label = self._kv_row(info_grid, 3, "Log file", self.log_file_var)

        # Logging card
        card, body = self._card(self.sidebar)
        card.pack(fill="x", pady=(0, 12))
        self._section_title(body, "Data Logging", "Save time, frequency and resistance as a text file.")

        log_btns = ttk.Frame(body, style="Card.TFrame")
        log_btns.pack(fill="x")
        log_btns.grid_columnconfigure(0, weight=1)
        log_btns.grid_columnconfigure(1, weight=1)
        self.start_log_btn = ttk.Button(log_btns, text="Start Logging", style="Primary.TButton", command=self.start_logging)
        self.start_log_btn.grid(row=0, column=0, sticky="ew", padx=(0, 4))
        self.stop_log_btn = ttk.Button(log_btns, text="Stop", style="Danger.TButton", command=self.stop_logging)
        self.stop_log_btn.grid(row=0, column=1, sticky="ew", padx=(4, 0))

        # Data tools card
        card, body = self._card(self.sidebar)
        card.pack(fill="x", pady=(0, 12))
        self._section_title(body, "Tools", "Clear the live chart or freeze a snapshot for detailed inspection.")
        self.snapshot_btn = ttk.Button(body, text="Take Snapshot", style="Secondary.TButton", command=self.take_snapshot)
        self.snapshot_btn.pack(fill="x", pady=(0, 7))
        self.clear_btn = ttk.Button(body, text="Clear Live Data", style="Secondary.TButton", command=self.clear_data)
        self.clear_btn.pack(fill="x")

        footer = ttk.Frame(self.sidebar, style="Sidebar.TFrame")
        footer.pack(side="bottom", fill="x", pady=(8, 0))
        ttk.Label(footer, text="STATUS", style="Section.TLabel").pack(anchor="w")
        ttk.Label(footer, textvariable=self.status_var, style="SidebarMuted.TLabel", wraplength=400).pack(anchor="w", pady=(5, 0))

    def _build_main(self) -> None:
        self._build_header()
        self._build_metric_row()
        self._build_plot_card()

    def _build_header(self) -> None:
        header = ttk.Frame(self.main, style="App.TFrame")
        header.grid(row=0, column=0, sticky="ew", pady=(0, 14))
        header.grid_columnconfigure(0, weight=1)

        left = ttk.Frame(header, style="App.TFrame")
        left.grid(row=0, column=0, sticky="w")
        ttk.Label(left, text="QCM200 Real-time Monitor", style="Title.TLabel").pack(anchor="w")
        ttk.Label(left, text="Frequency and motional resistance acquisition", style="Subtitle.TLabel").pack(anchor="w", pady=(3, 0))

        status_card = tk.Frame(header, bg=C_WHITE, bd=0, highlightthickness=1, highlightbackground=C_CLOUD, highlightcolor=C_CLOUD)
        status_card.grid(row=0, column=1, sticky="e")
        status_inner = ttk.Frame(status_card, style="Card.TFrame", padding=(14, 8, 14, 8))
        status_inner.pack(fill="both", expand=True)
        ttk.Label(status_inner, text="STATUS", style="Section.TLabel").pack(anchor="w")
        ttk.Label(status_inner, textvariable=self.status_var, style="Card.TLabel", wraplength=430).pack(anchor="w", pady=(3, 0))

    def _metric_card(self, parent: tk.Widget, col: int, title: str, value_var: tk.StringVar, unit: str) -> None:
        card, body = self._card(parent, padding=(16, 14, 16, 14))
        card.grid(row=0, column=col, sticky="nsew", padx=(0 if col == 0 else 10, 0))
        parent.grid_columnconfigure(col, weight=1, uniform="metrics")
        ttk.Label(body, text=title.upper(), style="MetricName.TLabel").pack(anchor="w")
        row = ttk.Frame(body, style="Card.TFrame")
        row.pack(fill="x", pady=(7, 0))
        ttk.Label(row, textvariable=value_var, style="Metric.TLabel").pack(side="left", anchor="s")
        if unit:
            ttk.Label(row, text=unit, style="MetricUnit.TLabel").pack(side="left", anchor="s", padx=(7, 0), pady=(0, 5))

    def _build_metric_row(self) -> None:
        row = ttk.Frame(self.main, style="App.TFrame")
        row.grid(row=1, column=0, sticky="ew", pady=(0, 14))
        self._metric_card(row, 0, "Frequency", self.freq_value_var, "Hz")
        self._metric_card(row, 1, "Resistance", self.res_value_var, "Ω")
        self._metric_card(row, 2, "Points", self.points_value_var, "samples")
        self._metric_card(row, 3, "Elapsed", self.elapsed_value_var, "")

    def _build_plot_card(self) -> None:
        card, body = self._card(self.main, padding=(0, 0, 0, 0))
        card.grid(row=2, column=0, sticky="nsew")
        body.grid_columnconfigure(0, weight=1)
        body.grid_rowconfigure(2, weight=1)

        top = ttk.Frame(body, style="CardAsh.TFrame", padding=(14, 8, 14, 8))
        top.grid(row=0, column=0, sticky="ew")
        top.grid_columnconfigure(0, weight=1)
        ttk.Label(top, text="LIVE SIGNAL", style="SectionAsh.TLabel").grid(row=0, column=0, sticky="w")
        ttk.Button(top, text="Autoscale", style="Ghost.TButton", command=self.autoscale_main_plot).grid(row=0, column=1, sticky="e")

        tk.Frame(body, bg=C_CLOUD, height=1).grid(row=1, column=0, sticky="ew")

        plot_frame = ttk.Frame(body, style="Card.TFrame", padding=(14, 10, 14, 0))
        plot_frame.grid(row=2, column=0, sticky="nsew")
        plot_frame.grid_columnconfigure(0, weight=1)
        plot_frame.grid_rowconfigure(1, weight=1)

        toolbar_frame = ttk.Frame(plot_frame, style="Toolbar.TFrame")
        toolbar_frame.grid(row=0, column=0, sticky="ew", pady=(0, 6))

        self.fig = plt.Figure(figsize=(9.2, 5.4), dpi=100, facecolor=C_WHITE)
        self.ax_freq, self.ax_res = self.fig.subplots(2, 1, sharex=True)
        self._style_axis(self.ax_freq)
        self._style_axis(self.ax_res)

        self.ax_freq.set_ylabel("Frequency (Hz)")
        self.ax_res.set_ylabel("Resistance (Ω)")
        self.ax_res.set_xlabel("Time (s)")

        self.line_freq, = self.ax_freq.plot([], [], color=C_FREQ, lw=1.6, label="Frequency")
        self.line_res, = self.ax_res.plot([], [], color=C_RES, lw=1.6, label="Resistance")
        self.ax_freq.legend(loc="upper right", frameon=False, fontsize=8)
        self.ax_res.legend(loc="upper right", frameon=False, fontsize=8)
        self.fig.subplots_adjust(left=0.075, right=0.985, top=0.965, bottom=0.11, hspace=0.18)

        self.canvas = FigureCanvasTkAgg(self.fig, master=plot_frame)
        self.canvas.get_tk_widget().grid(row=1, column=0, sticky="nsew")

        toolbar = NavigationToolbar2Tk(self.canvas, toolbar_frame, pack_toolbar=False)
        toolbar.update()
        toolbar.pack(side="left", fill="x")
        self._polish_toolbar(toolbar)

        status = ttk.Frame(body, style="Card.TFrame", padding=(14, 7, 14, 11))
        status.grid(row=3, column=0, sticky="ew")
        ttk.Label(status, textvariable=self.plot_status_var, style="Status.TLabel").pack(anchor="w")

    # ---------- Plot styling ----------
    def _polish_toolbar(self, toolbar: NavigationToolbar2Tk) -> None:
        try:
            toolbar.configure(background=C_WHITE)
            for child in toolbar.winfo_children():
                child.configure(background=C_WHITE)
                if hasattr(child, "configure"):
                    try:
                        child.configure(relief="flat", bd=0)
                    except tk.TclError:
                        pass
        except tk.TclError:
            pass

    def _style_axis(self, ax: plt.Axes) -> None:
        ax.set_facecolor(C_WHITE)
        ax.grid(True, color=C_CLOUD, linewidth=0.8)
        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)
        ax.spines["left"].set_color(C_PALE)
        ax.spines["bottom"].set_color(C_PALE)
        ax.tick_params(colors=C_PEWTER, labelsize=8)
        ax.yaxis.label.set_color(C_PEWTER)
        ax.xaxis.label.set_color(C_PEWTER)
        ax.yaxis.label.set_size(9)
        ax.xaxis.label.set_size(9)

    @staticmethod
    def _finite_limits(values: np.ndarray, default_span: float) -> Optional[Tuple[float, float]]:
        values = values[np.isfinite(values)]
        if values.size == 0:
            return None
        v_min = float(values.min())
        v_max = float(values.max())
        span = v_max - v_min
        if span <= 0:
            span = default_span
        pad = span * 0.05
        return v_min - pad, v_max + pad

    def autoscale_main_plot(self) -> None:
        if not self.time_data:
            return

        x = np.asarray(self.time_data, dtype=float)
        freq = np.asarray(self.freq_data, dtype=float)
        res = np.asarray(self.res_data, dtype=float)

        xlim = self._finite_limits(x, default_span=1.0)
        flim = self._finite_limits(freq, default_span=0.1)
        rlim = self._finite_limits(res, default_span=0.1)

        if xlim:
            self.ax_freq.set_xlim(*xlim)
            self.ax_res.set_xlim(*xlim)
        if flim:
            self.ax_freq.set_ylim(*flim)
        if rlim:
            self.ax_res.set_ylim(*rlim)
        self.canvas.draw_idle()

    # ---------- Serial ports and connection ----------
    def refresh_ports(self, initial: bool = False) -> None:
        ports = list(serial.tools.list_ports.comports())
        self._port_map.clear()

        choices = []
        for p in ports:
            label = f"{p.device} — {p.description}"
            choices.append(label)
            self._port_map[label] = p.device

        self.port_combo["values"] = choices
        if choices:
            current = self.port_var.get()
            if current not in choices:
                self.port_var.set(choices[0])
            if not initial:
                self.status_var.set(f"Found {len(choices)} serial port(s).")
        else:
            self.port_var.set("")
            if not initial:
                self.status_var.set("No serial ports found. Check cable, adapter and driver.")

    def _selected_port(self) -> Optional[str]:
        selected = self.port_var.get().strip()
        if not selected:
            return None
        return self._port_map.get(selected, selected.split(" — ")[0])

    def connect_device(self) -> None:
        port = self._selected_port()
        if not port:
            messagebox.showwarning("No Port", "No serial port selected.")
            return

        try:
            baud = int(self.baud_var.get())
            gate = float(self.gate_var.get())
            if baud <= 0:
                raise ValueError
            if gate <= 0:
                raise ValueError
        except ValueError:
            messagebox.showwarning("Invalid Settings", "Baud rate must be a positive integer and gate time must be positive.")
            return

        if self.qcm:
            self.disconnect_device(show_message=False)

        try:
            self.status_var.set(f"Connecting to {port}...")
            self.update_idletasks()
            self.qcm = QCM200(port, baud_rate=baud, gate_time=gate)
            id_info = self.qcm.check_id()
        except Exception as e:
            if self.qcm:
                try:
                    self.qcm.disconnect()
                except Exception:
                    pass
                self.qcm = None
            self._set_connection_state("Disconnected", "bad")
            self.status_var.set("Connection failed.")
            messagebox.showerror("Connection Error", f"Failed to connect to {port}:\n\n{e}")
            self._update_button_states()
            return

        self.acquire_start_time = time.monotonic()
        self.device_id_var.set(" | ".join(id_info))
        self._set_connection_state("Connected", "good")
        self.status_var.set(f"Connected to {port}. Polling every {gate:g} s.")
        self.clear_data(silent=True)
        self._update_button_states()
        self._start_timer(int(max(gate, 0.05) * 1000))

    def disconnect_device(self, show_message: bool = True) -> None:
        if not self.qcm:
            if show_message:
                messagebox.showinfo("Info", "No device to disconnect.")
            return

        if self.saving:
            self.stop_logging(show_message=False)

        self._stop_timer()
        try:
            self.qcm.disconnect()
        finally:
            self.qcm = None

        self.device_id_var.set("—")
        self._set_connection_state("Disconnected", "neutral")
        self.status_var.set("Device disconnected.")
        self._update_button_states()

    def _set_connection_state(self, text: str, level: str) -> None:
        self.connection_state_var.set(text)
        style = {
            "good": "PillGood.TLabel",
            "bad": "PillBad.TLabel",
            "warn": "PillWarn.TLabel",
            "neutral": "PillNeutral.TLabel",
            "blue": "PillBlue.TLabel",
        }.get(level, "PillNeutral.TLabel")
        self.connection_badge.configure(style=style)
        if hasattr(self, "nav_connection_badge"):
            self.nav_connection_badge.configure(style=style)

    def _set_logging_state(self, active: bool) -> None:
        self.log_state_var.set("LOG ON" if active else "LOG OFF")
        style = "PillGood.TLabel" if active else "PillNeutral.TLabel"
        self.log_badge.configure(style=style)
        if hasattr(self, "nav_log_badge"):
            self.nav_log_badge.configure(style=style)

    def _update_button_states(self) -> None:
        connected = self.qcm is not None and self.qcm.is_connected()
        self.connect_btn.configure(state="disabled" if connected else "normal")
        self.disconnect_btn.configure(state="normal" if connected else "disabled")
        self.start_log_btn.configure(state="normal" if connected and not self.saving else "disabled")
        self.stop_log_btn.configure(state="normal" if self.saving else "disabled")
        self.snapshot_btn.configure(state="normal" if self.time_data else "disabled")
        self.clear_btn.configure(state="normal" if self.time_data else "disabled")

    # ---------- Data acquisition ----------
    def _start_timer(self, interval_ms: int) -> None:
        self._stop_timer()
        self.timer_id = self.after(interval_ms, self._update_data)

    def _stop_timer(self) -> None:
        if self.timer_id is not None:
            try:
                self.after_cancel(self.timer_id)
            except tk.TclError:
                pass
            self.timer_id = None

    def _update_data(self) -> None:
        if not self.qcm or not self.qcm.is_connected():
            self.timer_id = None
            return

        interval_ms = int(max(self.qcm.gate_time, 0.05) * 1000)

        try:
            freq, res = self.qcm.get_data()
            now = time.monotonic()
            if self.saving and self.log_start_time is not None:
                t = now - self.log_start_time
            elif self.acquire_start_time is not None:
                t = now - self.acquire_start_time
            else:
                t = len(self.time_data) * self.qcm.gate_time

            self.time_data.append(t)
            self.freq_data.append(freq)
            self.res_data.append(res)

            self.line_freq.set_data(self.time_data, self.freq_data)
            self.line_res.set_data(self.time_data, self.res_data)
            self.autoscale_main_plot()

            self._update_metrics(t, freq, res)
            self._write_log_row(t, freq, res)
            self._update_button_states()

        except Exception as e:
            self.status_var.set(f"Read error: {e}")
            self._set_connection_state("Read error", "warn")
        finally:
            if self.qcm and self.qcm.is_connected():
                self.timer_id = self.after(interval_ms, self._update_data)
            else:
                self.timer_id = None

    def _update_metrics(self, elapsed: float, freq: float, res: float) -> None:
        self.freq_value_var.set(self._format_num(freq, decimals=2))
        self.res_value_var.set(self._format_num(res, decimals=3))
        self.points_value_var.set(str(len(self.time_data)))
        self.elapsed_value_var.set(f"{elapsed:,.1f} s")
        self.plot_status_var.set(
            f"{len(self.time_data)} point(s)  ·  Last sample: "
            f"F={self._format_num(freq, 2)} Hz, R={self._format_num(res, 3)} Ω"
        )
        if self.qcm and self.connection_state_var.get() != "Connected":
            self._set_connection_state("Connected", "good")

    @staticmethod
    def _format_num(value: float, decimals: int) -> str:
        if value is None or not math.isfinite(value):
            return "—"
        return f"{value:,.{decimals}f}"

    def _write_log_row(self, t: float, freq: float, res: float) -> None:
        if not (self.saving and self.save_file):
            return
        try:
            self.save_file.write(f"{t:12.3f}  {freq:12.3f}  {res:10.4f}\n")
            self.save_file.flush()
        except IOError as e:
            self.status_var.set(f"Write error: {e}")

    # ---------- Data logging ----------
    def start_logging(self) -> None:
        if self.saving:
            messagebox.showinfo("Info", "Data logging is already active.")
            return
        if not self.qcm:
            messagebox.showwarning("Warning", "Please connect a device first.")
            return

        initial_name = time.strftime("qcm200_%Y%m%d_%H%M%S.txt")
        fname = filedialog.asksaveasfilename(
            title="Save Data File",
            initialdir=DEFAULT_SAVE_DIR,
            initialfile=initial_name,
            defaultextension=".txt",
            filetypes=[("Text Files", "*.txt"), ("All Files", "*.*")],
        )
        if not fname:
            return

        out_path = Path(fname)
        if out_path.suffix.lower() != ".txt":
            out_path = out_path.with_suffix(".txt")

        counter = 1
        base_path = out_path
        while out_path.exists():
            out_path = base_path.parent / f"{base_path.stem}_{counter}{base_path.suffix}"
            counter += 1

        try:
            self.save_file = open(out_path, "w", buffering=1, encoding="utf-8")
            self.save_file.write("# QCM200 Data Log\n")
            self.save_file.write(f"# Started: {time.strftime('%Y-%m-%d %H:%M:%S')}\n")
            self.save_file.write(f"# Port: {self.qcm.port}, Baud: {self.qcm.baud_rate}, Gate: {self.qcm.gate_time:g} s\n")
            self.save_file.write("# Time(s)    Frequency(Hz)    Resistance(Ohm)\n")
        except IOError as e:
            messagebox.showerror("File Error", f"Cannot create file:\n{out_path}\n\n{e}")
            return

        self.saving = True
        self.current_log_path = out_path
        self.log_start_time = time.monotonic()
        self.log_file_var.set(out_path.name)
        self._set_logging_state(True)
        self.clear_data(silent=True)
        self.status_var.set(f"Logging to {out_path.name}")
        self._update_button_states()

    def stop_logging(self, show_message: bool = True) -> None:
        if not self.saving:
            if show_message:
                messagebox.showinfo("Info", "Data logging is not active.")
            return

        self._close_log_file()
        self.saving = False
        self.log_start_time = None
        self._set_logging_state(False)
        self.status_var.set("Logging stopped.")
        self._update_button_states()

    def _close_log_file(self) -> None:
        if self.save_file:
            try:
                self.save_file.close()
            except Exception:
                pass
            self.save_file = None

    def clear_data(self, silent: bool = False) -> None:
        self.time_data.clear()
        self.freq_data.clear()
        self.res_data.clear()

        if not self.saving:
            self.acquire_start_time = time.monotonic()

        self.line_freq.set_data([], [])
        self.line_res.set_data([], [])
        self.ax_freq.set_xlim(0, 1)
        self.ax_freq.set_ylim(-0.5, 0.5)
        self.ax_res.set_xlim(0, 1)
        self.ax_res.set_ylim(-0.5, 0.5)
        self.canvas.draw_idle()

        self.freq_value_var.set("—")
        self.res_value_var.set("—")
        self.points_value_var.set("0")
        self.elapsed_value_var.set("0.0 s")
        self.plot_status_var.set("No data acquired yet.")
        self._update_button_states()
        if not silent:
            self.status_var.set("Live data cleared.")

    # ---------- Snapshot viewer ----------
    def _ensure_snapshot_window(self) -> None:
        if self.snapshot_window is not None and self.snapshot_window.winfo_exists():
            self.snapshot_window.lift()
            return

        win = tk.Toplevel(self)
        win.title("QCM200 Snapshot Viewer")
        win.geometry("1220x720")
        win.minsize(1040, 620)
        win.configure(bg=C_BG)
        win.protocol("WM_DELETE_WINDOW", self._close_snapshot_window)
        self.snapshot_window = win

        win.grid_columnconfigure(0, weight=1)
        win.grid_columnconfigure(1, minsize=380, weight=0)
        win.grid_rowconfigure(0, weight=1)

        plot_card, plot_body = self._card(win, padding=(0, 0, 0, 0))
        plot_card.grid(row=0, column=0, sticky="nsew", padx=(14, 8), pady=14)
        plot_body.grid_columnconfigure(0, weight=1)
        plot_body.grid_rowconfigure(2, weight=1)

        head = ttk.Frame(plot_body, style="CardAsh.TFrame", padding=(14, 8, 14, 8))
        head.grid(row=0, column=0, sticky="ew")
        head.grid_columnconfigure(0, weight=1)
        ttk.Label(head, text="FROZEN SNAPSHOT", style="SectionAsh.TLabel").grid(row=0, column=0, sticky="w")
        ttk.Button(head, text="Save PNG", style="Ghost.TButton", command=self.save_snapshot_png).grid(row=0, column=1, sticky="e")

        toolbar_frame = ttk.Frame(plot_body, style="Toolbar.TFrame", padding=(8, 0, 8, 6))
        toolbar_frame.grid(row=1, column=0, sticky="ew")

        plot_frame = ttk.Frame(plot_body, style="Card.TFrame", padding=(10, 0, 10, 10))
        plot_frame.grid(row=2, column=0, sticky="nsew")
        plot_frame.grid_rowconfigure(0, weight=1)
        plot_frame.grid_columnconfigure(0, weight=1)

        self.snap_fig = plt.Figure(figsize=(7.2, 4.9), dpi=100, facecolor=C_SURFACE)
        self.snap_ax_freq, self.snap_ax_res = self.snap_fig.subplots(2, 1, sharex=False)
        self.snap_canvas = FigureCanvasTkAgg(self.snap_fig, master=plot_frame)
        self.snap_canvas.get_tk_widget().grid(row=0, column=0, sticky="nsew")

        toolbar = NavigationToolbar2Tk(self.snap_canvas, toolbar_frame, pack_toolbar=False)
        toolbar.update()
        toolbar.pack(side="left", fill="x")
        self._polish_toolbar(toolbar)

        ctrl_card, ctrl_body = self._card(win)
        ctrl_card.grid(row=0, column=1, sticky="nsew", padx=(8, 14), pady=14)
        self._section_title(ctrl_body, "Axis Controls", "Set X/Y ranges. Leave Y min ≥ Y max to auto-scale Y within the visible X range.")

        self._build_snapshot_axis_controls(ctrl_body)

    def _build_snapshot_axis_controls(self, parent: tk.Widget) -> None:
        # Frequency controls
        freq_box = ttk.Frame(parent, style="Card.TFrame")
        freq_box.pack(fill="x", pady=(0, 14))
        ttk.Label(freq_box, text="Frequency", style="Section.TLabel").pack(anchor="w", pady=(0, 8))
        self.snap_freq_xmin, self.snap_freq_xmax, self.snap_freq_ymin, self.snap_freq_ymax = self._axis_entries(freq_box)
        ttk.Button(freq_box, text="Apply Frequency Range", style="Secondary.TButton", command=lambda: self.apply_snapshot_range("freq")).pack(fill="x", pady=(8, 0))

        sep = tk.Frame(parent, bg=C_BORDER, height=1)
        sep.pack(fill="x", pady=(0, 14))

        # Resistance controls
        res_box = ttk.Frame(parent, style="Card.TFrame")
        res_box.pack(fill="x", pady=(0, 14))
        ttk.Label(res_box, text="Resistance", style="Section.TLabel").pack(anchor="w", pady=(0, 8))
        self.snap_res_xmin, self.snap_res_xmax, self.snap_res_ymin, self.snap_res_ymax = self._axis_entries(res_box)
        ttk.Button(res_box, text="Apply Resistance Range", style="Secondary.TButton", command=lambda: self.apply_snapshot_range("res")).pack(fill="x", pady=(8, 0))

        ttk.Button(parent, text="Reset Snapshot Autoscale", style="Primary.TButton", command=self.reset_snapshot_autoscale).pack(fill="x", pady=(10, 8))
        ttk.Button(parent, text="Take New Snapshot", style="Secondary.TButton", command=self.take_snapshot).pack(fill="x")

    def _axis_entries(self, parent: tk.Widget) -> Tuple[ttk.Entry, ttk.Entry, ttk.Entry, ttk.Entry]:
        grid = ttk.Frame(parent, style="Card.TFrame")
        grid.pack(fill="x")
        for col in (1, 3):
            grid.grid_columnconfigure(col, weight=1)

        ttk.Label(grid, text="X min", style="Muted.TLabel").grid(row=0, column=0, sticky="w", padx=(0, 6), pady=3)
        xmin = ttk.Entry(grid, width=10)
        xmin.grid(row=0, column=1, sticky="ew", padx=(0, 8), pady=3)
        ttk.Label(grid, text="X max", style="Muted.TLabel").grid(row=0, column=2, sticky="w", padx=(0, 6), pady=3)
        xmax = ttk.Entry(grid, width=10)
        xmax.grid(row=0, column=3, sticky="ew", pady=3)

        ttk.Label(grid, text="Y min", style="Muted.TLabel").grid(row=1, column=0, sticky="w", padx=(0, 6), pady=3)
        ymin = ttk.Entry(grid, width=10)
        ymin.grid(row=1, column=1, sticky="ew", padx=(0, 8), pady=3)
        ttk.Label(grid, text="Y max", style="Muted.TLabel").grid(row=1, column=2, sticky="w", padx=(0, 6), pady=3)
        ymax = ttk.Entry(grid, width=10)
        ymax.grid(row=1, column=3, sticky="ew", pady=3)
        return xmin, xmax, ymin, ymax

    def take_snapshot(self) -> None:
        if not self.time_data:
            messagebox.showinfo("Info", "No data available to snapshot.")
            return

        self.snapshot_time_data = list(self.time_data)
        self.snapshot_freq_data = list(self.freq_data)
        self.snapshot_res_data = list(self.res_data)

        self._ensure_snapshot_window()
        self._plot_snapshot()
        self.status_var.set("Snapshot taken.")

    def _plot_snapshot(self) -> None:
        if not (self.snap_fig and self.snap_ax_freq and self.snap_ax_res and self.snap_canvas):
            return

        x = np.asarray(self.snapshot_time_data, dtype=float)
        f = np.asarray(self.snapshot_freq_data, dtype=float)
        r = np.asarray(self.snapshot_res_data, dtype=float)

        self.snap_ax_freq.clear()
        self.snap_ax_res.clear()
        self._style_axis(self.snap_ax_freq)
        self._style_axis(self.snap_ax_res)

        self.snap_ax_freq.plot(x, f, color=C_FREQ, lw=1.6, label="Frequency")
        self.snap_ax_res.plot(x, r, color=C_RES, lw=1.6, label="Resistance")

        self.snap_ax_freq.set_ylabel("Frequency (Hz)")
        self.snap_ax_res.set_ylabel("Resistance (Ω)")
        self.snap_ax_freq.set_xlabel("Time (s)")
        self.snap_ax_res.set_xlabel("Time (s)")
        self.snap_ax_freq.legend(loc="upper right", frameon=False, fontsize=9)
        self.snap_ax_res.legend(loc="upper right", frameon=False, fontsize=9)

        self.reset_snapshot_autoscale(draw=False)
        self.snap_fig.subplots_adjust(left=0.09, right=0.985, top=0.955, bottom=0.10, hspace=0.30)
        self.snap_canvas.draw_idle()

    def reset_snapshot_autoscale(self, draw: bool = True) -> None:
        if not (self.snap_ax_freq and self.snap_ax_res):
            return

        x = np.asarray(self.snapshot_time_data, dtype=float)
        f = np.asarray(self.snapshot_freq_data, dtype=float)
        r = np.asarray(self.snapshot_res_data, dtype=float)

        xlim = self._finite_limits(x, default_span=1.0)
        flim = self._finite_limits(f, default_span=0.1)
        rlim = self._finite_limits(r, default_span=0.1)

        if xlim:
            self.snap_ax_freq.set_xlim(*xlim)
            self.snap_ax_res.set_xlim(*xlim)
        if flim:
            self.snap_ax_freq.set_ylim(*flim)
        if rlim:
            self.snap_ax_res.set_ylim(*rlim)

        self._fill_snapshot_entries()
        if draw and self.snap_canvas:
            self.snap_canvas.draw_idle()

    def _fill_snapshot_entries(self) -> None:
        if not (self.snap_ax_freq and self.snap_ax_res):
            return

        def put(entry: ttk.Entry, value: float) -> None:
            entry.delete(0, tk.END)
            entry.insert(0, f"{value:.6g}")

        fx0, fx1 = self.snap_ax_freq.get_xlim()
        fy0, fy1 = self.snap_ax_freq.get_ylim()
        rx0, rx1 = self.snap_ax_res.get_xlim()
        ry0, ry1 = self.snap_ax_res.get_ylim()

        put(self.snap_freq_xmin, fx0)
        put(self.snap_freq_xmax, fx1)
        put(self.snap_freq_ymin, fy0)
        put(self.snap_freq_ymax, fy1)
        put(self.snap_res_xmin, rx0)
        put(self.snap_res_xmax, rx1)
        put(self.snap_res_ymin, ry0)
        put(self.snap_res_ymax, ry1)

    def apply_snapshot_range(self, axis_type: str) -> None:
        if not (self.snap_ax_freq and self.snap_ax_res and self.snap_canvas):
            return

        if axis_type == "freq":
            entries = (self.snap_freq_xmin, self.snap_freq_xmax, self.snap_freq_ymin, self.snap_freq_ymax)
            ax = self.snap_ax_freq
            data_y = np.asarray(self.snapshot_freq_data, dtype=float)
        else:
            entries = (self.snap_res_xmin, self.snap_res_xmax, self.snap_res_ymin, self.snap_res_ymax)
            ax = self.snap_ax_res
            data_y = np.asarray(self.snapshot_res_data, dtype=float)

        try:
            xmin, xmax, ymin, ymax = [float(e.get()) for e in entries]
        except ValueError:
            messagebox.showwarning("Invalid Input", "Please enter valid numbers for axis ranges.")
            return

        if xmin >= xmax:
            messagebox.showwarning("Invalid Input", "X min must be smaller than X max.")
            return

        ax.set_xlim(xmin, xmax)

        if ymin < ymax:
            ax.set_ylim(ymin, ymax)
        else:
            data_x = np.asarray(self.snapshot_time_data, dtype=float)
            mask = (data_x >= xmin) & (data_x <= xmax) & np.isfinite(data_y)
            visible_y = data_y[mask]
            if visible_y.size > 0:
                ylim = self._finite_limits(visible_y, default_span=0.1)
                if ylim:
                    ax.set_ylim(*ylim)
                    entries[2].delete(0, tk.END)
                    entries[2].insert(0, f"{ylim[0]:.6g}")
                    entries[3].delete(0, tk.END)
                    entries[3].insert(0, f"{ylim[1]:.6g}")

        self.snap_canvas.draw_idle()

    def save_snapshot_png(self) -> None:
        if not self.snap_fig:
            return
        initial = time.strftime("qcm200_snapshot_%Y%m%d_%H%M%S.png")
        fname = filedialog.asksaveasfilename(
            title="Save Snapshot PNG",
            initialdir=DEFAULT_SAVE_DIR,
            initialfile=initial,
            defaultextension=".png",
            filetypes=[("PNG Image", "*.png"), ("All Files", "*.*")],
        )
        if not fname:
            return
        out_path = Path(fname)
        if out_path.suffix.lower() != ".png":
            out_path = out_path.with_suffix(".png")
        try:
            self.snap_fig.savefig(out_path, dpi=200, bbox_inches="tight", facecolor=C_SURFACE)
            self.status_var.set(f"Snapshot saved: {out_path.name}")
        except IOError as e:
            messagebox.showerror("Save Error", f"Could not save snapshot:\n{out_path}\n\n{e}")

    def _close_snapshot_window(self) -> None:
        if self.snapshot_window is not None:
            try:
                self.snapshot_window.destroy()
            except tk.TclError:
                pass
        self.snapshot_window = None
        self.snap_fig = None
        self.snap_ax_freq = None
        self.snap_ax_res = None
        self.snap_canvas = None

    # ---------- Shutdown ----------
    def destroy(self) -> None:
        self._stop_timer()
        if self.saving:
            self._close_log_file()
            self.saving = False
        if self.qcm:
            try:
                self.qcm.disconnect()
            except Exception:
                pass
            self.qcm = None
        super().destroy()


# --------------------------- Main ---------------------------
if __name__ == "__main__":
    app = QCM200MonitorGUI()
    app.mainloop()
