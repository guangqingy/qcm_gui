# -*- coding: utf-8 -*-
"""
QCM200 Real-time Monitoring GUI — Tesla-inspired Tkinter version

Features
- Real-time frequency and resistance monitoring from QCM200 via serial
- Data logging to timestamped text files
- Remembered serial settings, save folders, and recent outputs
- Bounded live acquisition buffer for long-running sessions
- Live plotting with robust auto-scaling
- Detached snapshot viewer with independent axis controls and PNG export
- Webapp-aligned Tkinter layout: top nav, control panel, metric cards, and result-card plot area

Run:
    python qcm_gui.py

Dependencies:
    numpy, matplotlib, pyserial, tkinter
"""

from __future__ import annotations

from pathlib import Path
from typing import Optional, Tuple
import math
import time

import numpy as np

import tkinter as tk
from tkinter import ttk, filedialog, messagebox

import matplotlib.pyplot as plt
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg, NavigationToolbar2Tk

from qcm_buffer import AcquisitionBuffer
from qcm_instrument import QCM200, available_serial_ports
from qcm_memory import AppMemory
from qcm_snapshot import SnapshotViewer
from qcm_theme import (
    C_BG,
    C_CLOUD,
    C_FREQ,
    C_RES,
    C_WHITE,
    CTRL_W,
    NAV_H,
    WINDOW_MIN,
    WINDOW_SIZE,
    configure_matplotlib,
    polish_toolbar,
    setup_ttk_style,
    style_axis,
)


configure_matplotlib()


# --------------------------- GUI ---------------------------
class QCM200MonitorGUI(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("QCM200 Real-time Monitor")
        self.geometry(WINDOW_SIZE)
        self.minsize(*WINDOW_MIN)
        self.configure(bg=C_BG)

        self.memory = AppMemory.load()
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
        self.live_buffer = AcquisitionBuffer(max_points=self.memory.max_buffer_points)
        self.time_data = self.live_buffer.time_data
        self.freq_data = self.live_buffer.freq_data
        self.res_data = self.live_buffer.res_data

        # Tk variables
        self.port_var = tk.StringVar()
        self.baud_var = tk.StringVar(value=str(self.memory.baud_rate))
        self.gate_var = tk.StringVar(value=f"{self.memory.gate_time:g}")

        self.status_var = tk.StringVar(value="Ready. Select a serial port and connect to QCM200.")
        self.connection_state_var = tk.StringVar(value="Disconnected")
        self.device_id_var = tk.StringVar(value="—")
        self.log_state_var = tk.StringVar(value="LOG OFF")
        self.log_file_var = tk.StringVar(value="—")
        self.memory_save_dir_var = tk.StringVar(value=self._compact_path(self.memory.save_dir))
        self.recent_log_var = tk.StringVar(value=self._recent_name(self.memory.recent_logs))
        self.buffer_status_var = tk.StringVar(value=self._buffer_status())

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

        self.snapshot_viewer = SnapshotViewer(
            self,
            self.memory,
            self.status_var,
            self._update_memory_display,
            self.live_buffer.snapshot,
        )

        self.protocol("WM_DELETE_WINDOW", self.destroy)

        self._build_layout()
        self._build_sidebar()
        self._build_main()
        self.refresh_ports(initial=True)
        self._update_button_states()

    # ---------- Style ----------
    def _setup_ttk_style(self) -> None:
        self.style = setup_ttk_style(self)

    # ---------- App memory ----------
    @staticmethod
    def _compact_path(path: str, max_chars: int = 38) -> str:
        text = str(path or "—")
        if len(text) <= max_chars:
            return text
        return f"...{text[-max_chars + 3:]}"

    @staticmethod
    def _recent_name(paths: list[str]) -> str:
        if not paths:
            return "—"
        return Path(paths[0]).name

    def _buffer_status(self) -> str:
        return f"{len(self.live_buffer):,} / {self.live_buffer.max_points:,} samples"

    def _update_memory_display(self) -> None:
        self.memory_save_dir_var.set(self._compact_path(self.memory.save_dir))
        self.recent_log_var.set(self._recent_name(self.memory.recent_logs))
        self.buffer_status_var.set(self._buffer_status())

    def _remember_current_settings(self) -> None:
        try:
            baud = int(self.baud_var.get())
            gate = float(self.gate_var.get())
        except ValueError:
            return
        if baud <= 0 or gate <= 0:
            return
        self.memory.remember_connection(self._selected_port() or self.memory.last_port, baud, gate)
        self._update_memory_display()

    def choose_default_folder(self) -> None:
        folder = filedialog.askdirectory(
            title="Choose Default Save Folder",
            initialdir=self.memory.save_dir,
        )
        if not folder:
            return
        self.memory.save_dir = folder
        self.memory.snapshot_dir = folder
        self.memory.save()
        self._update_memory_display()
        self.status_var.set(f"Default folder set to {Path(folder).name}")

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
        self.grid_rowconfigure(0, minsize=NAV_H, weight=0)
        self.grid_rowconfigure(1, weight=1)
        self.grid_columnconfigure(0, weight=1)

        self.nav = ttk.Frame(self, style="Nav.TFrame", padding=(18, 0, 18, 0))
        self.nav.grid(row=0, column=0, sticky="nsew")
        self.nav.grid_columnconfigure(1, weight=1)
        self.nav.grid_rowconfigure(0, weight=1)

        tk.Frame(self, bg=C_CLOUD, height=1).grid(row=0, column=0, sticky="sew")

        self.shell = ttk.Frame(self, style="Shell.TFrame")
        self.shell.grid(row=1, column=0, sticky="nsew")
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

        self._build_navbar()

    def _build_navbar(self) -> None:
        brand = ttk.Label(self.nav, text="QCM200 MONITOR", style="NavBrand.TLabel")
        brand.grid(row=0, column=0, sticky="w", padx=(0, 16))

        group = ttk.Frame(self.nav, style="Nav.TFrame")
        group.grid(row=0, column=1, sticky="w")
        ttk.Label(group, text="Live", style="NavActive.TLabel").pack(side="left", padx=(0, 2))
        ttk.Label(group, text="Snapshot", style="NavItem.TLabel").pack(side="left", padx=(0, 2))
        ttk.Label(group, text="Logs", style="NavItem.TLabel").pack(side="left", padx=(0, 2))

        right = ttk.Frame(self.nav, style="Nav.TFrame")
        right.grid(row=0, column=2, sticky="e")
        self.nav_connection_badge = ttk.Label(right, textvariable=self.connection_state_var, style="PillNeutral.TLabel")
        self.nav_connection_badge.pack(side="left", padx=(0, 6))
        self.nav_log_badge = ttk.Label(right, textvariable=self.log_state_var, style="PillNeutral.TLabel")
        self.nav_log_badge.pack(side="left")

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

        # App memory card
        card, body = self._card(self.sidebar)
        card.pack(fill="x", pady=(0, 12))
        self._section_title(body, "Memory", "Keeps the last settings and recent outputs ready for the next run.")

        memory_grid = ttk.Frame(body, style="Card.TFrame")
        memory_grid.pack(fill="x")
        memory_grid.grid_columnconfigure(1, weight=1)
        self._kv_row(memory_grid, 0, "Folder", self.memory_save_dir_var)
        self._kv_row(memory_grid, 1, "Recent", self.recent_log_var)
        self._kv_row(memory_grid, 2, "Buffer", self.buffer_status_var)
        ttk.Button(
            body,
            text="Choose Default Folder",
            style="Secondary.TButton",
            command=self.choose_default_folder,
        ).pack(fill="x", pady=(10, 0))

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
        header.grid(row=0, column=0, sticky="ew", pady=(0, 16))
        header.grid_columnconfigure(0, weight=1)

        left = ttk.Frame(header, style="App.TFrame")
        left.grid(row=0, column=0, sticky="w")
        ttk.Label(left, text="LIVE ACQUISITION", style="Subtitle.TLabel").pack(anchor="w")
        ttk.Label(left, text="QCM200 Real-time Monitor", style="Title.TLabel").pack(anchor="w")
        ttk.Label(left, text="Frequency and motional resistance acquisition", style="Subtitle.TLabel").pack(anchor="w", pady=(2, 0))

        status_card = tk.Frame(header, bg=C_WHITE, bd=0, highlightthickness=1, highlightbackground=C_CLOUD, highlightcolor=C_CLOUD)
        status_card.grid(row=0, column=1, sticky="e")
        status_inner = ttk.Frame(status_card, style="Card.TFrame", padding=(14, 8, 14, 8))
        status_inner.pack(fill="both", expand=True)
        ttk.Label(status_inner, text="STATUS", style="Section.TLabel").pack(anchor="w")
        ttk.Label(status_inner, textvariable=self.status_var, style="Card.TLabel", wraplength=430).pack(anchor="w", pady=(3, 0))

    def _metric_card(
        self,
        parent: tk.Widget,
        col: int,
        title: str,
        value_var: tk.StringVar,
        unit: str,
        *,
        accent: Optional[str] = None,
    ) -> None:
        card, body = self._card(parent, padding=(16, 14, 16, 14))
        card.grid(row=0, column=col, sticky="nsew", padx=(0 if col == 0 else 10, 0))
        parent.grid_columnconfigure(col, weight=1, uniform="metrics")
        tk.Frame(body, bg=accent or C_CLOUD, height=2).pack(fill="x", pady=(0, 10))
        ttk.Label(body, text=title.upper(), style="MetricName.TLabel").pack(anchor="w")
        row = ttk.Frame(body, style="Card.TFrame")
        row.pack(fill="x", pady=(7, 0))
        value_style = "Metric.TLabel"
        if accent == C_FREQ:
            value_style = "MetricBlue.TLabel"
        elif accent == C_RES:
            value_style = "MetricRed.TLabel"
        ttk.Label(row, textvariable=value_var, style=value_style).pack(side="left", anchor="s")
        if unit:
            ttk.Label(row, text=unit, style="MetricUnit.TLabel").pack(side="left", anchor="s", padx=(7, 0), pady=(0, 5))

    def _build_metric_row(self) -> None:
        row = ttk.Frame(self.main, style="App.TFrame")
        row.grid(row=1, column=0, sticky="ew", pady=(0, 14))
        self._metric_card(row, 0, "Frequency", self.freq_value_var, "Hz", accent=C_FREQ)
        self._metric_card(row, 1, "Resistance", self.res_value_var, "Ω", accent=C_RES)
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
        polish_toolbar(toolbar)

    def _style_axis(self, ax: plt.Axes) -> None:
        style_axis(ax)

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
        self._port_map.clear()

        choices = []
        remembered_label = ""
        for label, device in available_serial_ports():
            choices.append(label)
            self._port_map[label] = device
            if device == self.memory.last_port:
                remembered_label = label

        self.port_combo["values"] = choices
        if choices:
            current = self.port_var.get()
            if remembered_label and (initial or current not in choices):
                self.port_var.set(remembered_label)
            elif current not in choices:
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
        device_id = " | ".join(id_info)
        self.device_id_var.set(device_id)
        self._set_connection_state("Connected", "good")
        self.status_var.set(f"Connected to {port}. Polling every {gate:g} s.")
        self.memory.remember_connection(port, baud, gate, device_id)
        self._update_memory_display()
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

            self.live_buffer.append(t, freq, res)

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
        self.buffer_status_var.set(self._buffer_status())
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
            initialdir=self.memory.save_dir,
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
        self.memory.remember_log(out_path)
        self._update_memory_display()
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
        self.live_buffer.clear()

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
        self._update_memory_display()
        self._update_button_states()
        if not silent:
            self.status_var.set("Live data cleared.")

    # ---------- Snapshot viewer ----------
    def take_snapshot(self) -> None:
        time_data, freq_data, res_data = self.live_buffer.snapshot()
        self.snapshot_viewer.show(time_data, freq_data, res_data)

    # ---------- Shutdown ----------
    def destroy(self) -> None:
        self._remember_current_settings()
        self.snapshot_viewer.close()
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
