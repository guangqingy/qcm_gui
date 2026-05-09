# qcm_gui.py
# -*- coding: utf-8 -*-
"""
QCM200 Real-time Monitoring GUI — Tkinter version

Features:
- Real-time frequency and resistance monitoring from QCM200 via serial
- Data logging to timestamped text files
- Live plotting with auto-scaling
- Snapshot viewer with independent axis control
- Layout consistent with other Tk/ttk GUIs (left sidebar, top controls, plot area)

Run:
    python qcm_gui.py

Dependencies: numpy, matplotlib, pyserial, tkinter
"""

from pathlib import Path
from typing import Optional, Tuple, List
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
    "font.sans-serif": ["Arial", "Helvetica", "DejaVu Sans", "Liberation Sans", "Nimbus Sans", "sans-serif"],
    "pdf.fonttype": 42,
    "ps.fonttype": 42,
    "svg.fonttype": "none",
})

DEFAULT_SAVE_DIR = str(Path.home() / "Desktop")
SIDEBAR_INIT_W = 340
PLOT_INIT_H = 520
LINE_COLOR_FREQ = "tab:blue"
LINE_COLOR_RES = "tab:red"

DEFAULT_BAUD_RATE = 9600
DEFAULT_GATE_TIME = 1.0  # seconds

# --------------------------- QCM200 Instrument ---------------------------
class QCM200:
    """
    Interface for QCM200 quartz crystal microbalance via RS232.
    
    Commands:
        'I' - Get identification
        'F' - Get frequency (Hz)
        'R' - Get resistance (Ohm)
    """
    
    def __init__(self, port: str, baud_rate: int = DEFAULT_BAUD_RATE, 
                 gate_time: float = DEFAULT_GATE_TIME, timeout: float = 1.0):
        self.port = port
        self.baud_rate = baud_rate
        self.gate_time = gate_time
        self.timeout = timeout
        self._term_char = b'\r'
        
        try:
            self.ser = serial.Serial(
                port=port,
                baudrate=baud_rate,
                timeout=timeout,
                bytesize=serial.EIGHTBITS,
                parity=serial.PARITY_NONE,
                stopbits=serial.STOPBITS_ONE
            )
        except Exception as e:
            raise ConnectionError(f"Could not open serial port {port}: {e}")
    
    def send_command(self, cmd: str) -> str:
        """Send a command and return the response."""
        if not self.ser or not self.ser.is_open:
            raise IOError("Serial port is not open")
        
        self.ser.write(cmd.encode('ascii') + self._term_char)
        response = self.ser.readline().decode('ascii', errors='ignore').strip()
        return response
    
    def check_id(self) -> Tuple[str, str, str, str]:
        """Check instrument identification. Returns (model, version, serial, date)."""
        resp = self.send_command('I')
        parts = resp.split('_')
        if len(parts) != 4 or 'QCM200' not in resp:
            raise ValueError(f"Invalid identification response: {resp}")
        return tuple(parts)
    
    def get_frequency(self) -> float:
        """Get current frequency reading in Hz, or np.nan if read fails."""
        try:
            resp = self.send_command('F')
            return float(resp)
        except (ValueError, IOError):
            return np.nan
    
    def get_resistance(self) -> float:
        """Get current resistance reading in Ohm, or np.nan if read fails."""
        try:
            resp = self.send_command('R')
            return float(resp)
        except (ValueError, IOError):
            return np.nan
    
    def get_data(self) -> Tuple[float, float]:
        """Get both frequency and resistance. Returns (freq_Hz, res_Ohm)."""
        freq = self.get_frequency()
        res = self.get_resistance()
        return freq, res
    
    def disconnect(self):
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
        self.geometry("1280x820")
        self.minsize(1100, 740)

        # State
        self.qcm: Optional[QCM200] = None
        self.saving: bool = False
        self.save_file: Optional[object] = None
        self.log_start_time: Optional[float] = None

        # Data buffers
        self.time_data: List[float] = []
        self.freq_data: List[float] = []
        self.res_data: List[float] = []

        # Plot objects
        self.fig: plt.Figure
        self.ax_freq: plt.Axes
        self.ax_res: plt.Axes
        self.canvas: FigureCanvasTkAgg

        # Snapshot objects
        self.snap_fig: plt.Figure
        self.snap_ax_freq: plt.Axes
        self.snap_ax_res: plt.Axes
        self.snap_canvas: FigureCanvasTkAgg

        # Build UI
        self._build_layout()
        self._build_left()
        self._build_top_controls()
        self._build_plot()

        # Timer for data acquisition
        self.timer_id = None

    # ---------- Layout (grid) ----------
    def _build_layout(self):
        self.grid_columnconfigure(0, minsize=SIDEBAR_INIT_W, weight=0)
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=0)
        self.grid_rowconfigure(1, minsize=PLOT_INIT_H, weight=1)

        self.left = ttk.Frame(self, padding=(8, 8, 8, 8))
        self.left.grid(row=0, column=0, rowspan=2, sticky="nsew")
        self.left.update_idletasks()
        self.left.grid_propagate(False)

        self.top_controls = ttk.Frame(self, padding=(8, 8, 8, 0))
        self.top_controls.grid(row=0, column=1, sticky="ew")
        self.top_controls.grid_columnconfigure(0, weight=1)

        self.plot_area = ttk.Frame(self, padding=(8, 6, 8, 8))
        self.plot_area.grid(row=1, column=1, sticky="nsew")
        self.plot_area.grid_columnconfigure(0, weight=1)
        self.plot_area.grid_rowconfigure(1, weight=1)

    # ---------- Left sidebar ----------
    def _build_left(self):
        # Device connection
        conn_box = ttk.LabelFrame(self.left, text="Device Connection")
        conn_box.pack(fill="x", pady=(0, 6))

        r1 = ttk.Frame(conn_box)
        r1.pack(fill="x", padx=6, pady=(6, 4))
        ttk.Button(r1, text="Connect Device", command=self.connect_device).pack(fill="x")

        r2 = ttk.Frame(conn_box)
        r2.pack(fill="x", padx=6, pady=(4, 8))
        ttk.Button(r2, text="Disconnect", command=self.disconnect_device).pack(fill="x")

        # Connection info
        info_box = ttk.LabelFrame(self.left, text="Connection Info")
        info_box.pack(fill="x", pady=(6, 6))

        self.info_text = tk.Text(info_box, height=4, wrap="word", state="disabled")
        self.info_text.pack(fill="x", padx=6, pady=6)
        self._update_info("No device connected.")

        # Data logging
        log_box = ttk.LabelFrame(self.left, text="Data Logging")
        log_box.pack(fill="x", pady=(6, 6))

        r3 = ttk.Frame(log_box)
        r3.pack(fill="x", padx=6, pady=(6, 4))
        ttk.Button(r3, text="Start Logging", command=self.start_logging).pack(fill="x")

        r4 = ttk.Frame(log_box)
        r4.pack(fill="x", padx=6, pady=(4, 8))
        ttk.Button(r4, text="Stop Logging", command=self.stop_logging).pack(fill="x")

        # Data control
        data_box = ttk.LabelFrame(self.left, text="Data Control")
        data_box.pack(fill="x", pady=(6, 6))

        r5 = ttk.Frame(data_box)
        r5.pack(fill="x", padx=6, pady=(6, 8))
        ttk.Button(r5, text="Clear Data", command=self.clear_data).pack(fill="x")

        # Snapshot viewer
        snap_box = ttk.LabelFrame(self.left, text="Snapshot Viewer")
        snap_box.pack(fill="both", expand=True, pady=(6, 0))

        r6 = ttk.Frame(snap_box)
        r6.pack(fill="x", padx=6, pady=(6, 4))
        ttk.Button(r6, text="Take Snapshot", command=self.take_snapshot).pack(fill="x")

        # Snapshot canvas
        self.snap_fig = plt.Figure(figsize=(3.5, 3.5), dpi=80)
        self.snap_ax_freq, self.snap_ax_res = self.snap_fig.subplots(2, 1, sharex=True)
        self.snap_canvas = FigureCanvasTkAgg(self.snap_fig, master=snap_box)
        self.snap_canvas.get_tk_widget().pack(fill="both", expand=True, padx=6, pady=4)

        # Snapshot axis controls
        snap_ctrl = ttk.Frame(snap_box)
        snap_ctrl.pack(fill="x", padx=6, pady=(0, 6))

        # Frequency axis
        freq_frame = ttk.LabelFrame(snap_ctrl, text="Frequency Axis")
        freq_frame.pack(fill="x", pady=(0, 4))

        freq_grid = ttk.Frame(freq_frame)
        freq_grid.pack(fill="x", padx=4, pady=4)

        ttk.Label(freq_grid, text="X:").grid(row=0, column=0, padx=2, pady=2, sticky="w")
        self.snap_freq_xmin = ttk.Entry(freq_grid, width=8)
        self.snap_freq_xmin.grid(row=0, column=1, padx=2, pady=2)
        ttk.Label(freq_grid, text="to").grid(row=0, column=2, padx=2, pady=2)
        self.snap_freq_xmax = ttk.Entry(freq_grid, width=8)
        self.snap_freq_xmax.grid(row=0, column=3, padx=2, pady=2)

        ttk.Label(freq_grid, text="Y:").grid(row=1, column=0, padx=2, pady=2, sticky="w")
        self.snap_freq_ymin = ttk.Entry(freq_grid, width=8)
        self.snap_freq_ymin.grid(row=1, column=1, padx=2, pady=2)
        ttk.Label(freq_grid, text="to").grid(row=1, column=2, padx=2, pady=2)
        self.snap_freq_ymax = ttk.Entry(freq_grid, width=8)
        self.snap_freq_ymax.grid(row=1, column=3, padx=2, pady=2)

        ttk.Button(freq_frame, text="Apply", command=lambda: self.apply_snapshot_range("freq")).pack(
            fill="x", padx=4, pady=(0, 4))

        # Resistance axis
        res_frame = ttk.LabelFrame(snap_ctrl, text="Resistance Axis")
        res_frame.pack(fill="x", pady=(0, 4))

        res_grid = ttk.Frame(res_frame)
        res_grid.pack(fill="x", padx=4, pady=4)

        ttk.Label(res_grid, text="X:").grid(row=0, column=0, padx=2, pady=2, sticky="w")
        self.snap_res_xmin = ttk.Entry(res_grid, width=8)
        self.snap_res_xmin.grid(row=0, column=1, padx=2, pady=2)
        ttk.Label(res_grid, text="to").grid(row=0, column=2, padx=2, pady=2)
        self.snap_res_xmax = ttk.Entry(res_grid, width=8)
        self.snap_res_xmax.grid(row=0, column=3, padx=2, pady=2)

        ttk.Label(res_grid, text="Y:").grid(row=1, column=0, padx=2, pady=2, sticky="w")
        self.snap_res_ymin = ttk.Entry(res_grid, width=8)
        self.snap_res_ymin.grid(row=1, column=1, padx=2, pady=2)
        ttk.Label(res_grid, text="to").grid(row=1, column=2, padx=2, pady=2)
        self.snap_res_ymax = ttk.Entry(res_grid, width=8)
        self.snap_res_ymax.grid(row=1, column=3, padx=2, pady=2)

        ttk.Button(res_frame, text="Apply", command=lambda: self.apply_snapshot_range("res")).pack(
            fill="x", padx=4, pady=(0, 4))

    # ---------- Top controls ----------
    def _build_top_controls(self):
        # Device status
        status_box = ttk.LabelFrame(self.top_controls, text="Device Status")
        status_box.grid(row=0, column=0, sticky="ew", pady=(0, 4))
        
        self.status_var = tk.StringVar(value="Ready. No device connected.")
        ttk.Label(status_box, textvariable=self.status_var, foreground="blue").pack(
            padx=6, pady=6, anchor="w")

    # ---------- Plot area ----------
    def _build_plot(self):
        self.fig = plt.Figure(figsize=(9, 5.2), dpi=100)
        self.ax_freq, self.ax_res = self.fig.subplots(2, 1, sharex=True)
        
        # Configure frequency axis
        self.ax_freq.set_ylabel("Frequency (Hz)")
        self.ax_freq.grid(True, alpha=0.3, linewidth=0.5)
        self.line_freq, = self.ax_freq.plot([], [], color=LINE_COLOR_FREQ, lw=1.5)
        
        # Configure resistance axis
        self.ax_res.set_ylabel("Resistance (Ω)")
        self.ax_res.set_xlabel("Time (s)")
        self.ax_res.grid(True, alpha=0.3, linewidth=0.5)
        self.line_res, = self.ax_res.plot([], [], color=LINE_COLOR_RES, lw=1.5)
        
        self.fig.tight_layout()
        
        self.canvas = FigureCanvasTkAgg(self.fig, master=self.plot_area)
        self.canvas.get_tk_widget().grid(row=1, column=0, sticky="nsew")

        toolbar_frame = ttk.Frame(self.plot_area)
        toolbar_frame.grid(row=0, column=0, sticky="ew", pady=(0, 4))
        toolbar = NavigationToolbar2Tk(self.canvas, toolbar_frame)
        toolbar.update()

        status_frame = ttk.Frame(self.plot_area)
        status_frame.grid(row=2, column=0, sticky="ew", pady=(4, 0))
        self.plot_status_var = tk.StringVar(value="No data.")
        ttk.Label(status_frame, textvariable=self.plot_status_var, relief="sunken", anchor="w").pack(fill="x")

        # Disable scroll zoom for stability
        self.canvas.mpl_connect("scroll_event", lambda e: "break")

    # ---------- Device connection ----------
    def connect_device(self):
        """Open dialog to connect to QCM200 device."""
        # Get available ports
        ports = serial.tools.list_ports.comports()
        port_choices = [p.device for p in ports]
        
        if not port_choices:
            messagebox.showwarning("No Ports", "No serial ports found. Please check device connection.")
            return
        
        # Simple dialog for port selection
        dialog = tk.Toplevel(self)
        dialog.title("Connect to QCM200")
        dialog.geometry("400x250")
        dialog.resizable(False, False)
        dialog.transient(self)
        dialog.grab_set()

        main_frame = ttk.Frame(dialog, padding=10)
        main_frame.pack(fill="both", expand=True)

        # Port selection
        port_frame = ttk.Frame(main_frame)
        port_frame.pack(fill="x", pady=(0, 8))
        ttk.Label(port_frame, text="Serial Port:").pack(side="left")
        port_var = tk.StringVar(value=port_choices[0])
        port_combo = ttk.Combobox(port_frame, textvariable=port_var, values=port_choices, 
                                  state="readonly", width=25)
        port_combo.pack(side="left", padx=(6, 0), fill="x", expand=True)

        # Baud rate
        baud_frame = ttk.Frame(main_frame)
        baud_frame.pack(fill="x", pady=(0, 8))
        ttk.Label(baud_frame, text="Baud Rate:").pack(side="left")
        baud_var = tk.IntVar(value=DEFAULT_BAUD_RATE)
        baud_entry = ttk.Entry(baud_frame, textvariable=baud_var, width=27)
        baud_entry.pack(side="left", padx=(6, 0), fill="x", expand=True)

        # Gate time
        gate_frame = ttk.Frame(main_frame)
        gate_frame.pack(fill="x", pady=(0, 12))
        ttk.Label(gate_frame, text="Gate Time (s):").pack(side="left")
        gate_var = tk.DoubleVar(value=DEFAULT_GATE_TIME)
        gate_entry = ttk.Entry(gate_frame, textvariable=gate_var, width=27)
        gate_entry.pack(side="left", padx=(6, 0), fill="x", expand=True)

        result = {"ok": False}

        def on_ok():
            result["ok"] = True
            result["port"] = port_var.get()
            result["baud"] = baud_var.get()
            result["gate"] = gate_var.get()
            dialog.destroy()

        def on_cancel():
            dialog.destroy()

        btn_frame = ttk.Frame(main_frame)
        btn_frame.pack(fill="x")
        ttk.Button(btn_frame, text="Connect", command=on_ok).pack(side="left", padx=(0, 5), expand=True, fill="x")
        ttk.Button(btn_frame, text="Cancel", command=on_cancel).pack(side="left", padx=(5, 0), expand=True, fill="x")

        self.wait_window(dialog)

        if not result["ok"]:
            return

        # Attempt connection
        try:
            self.qcm = QCM200(result["port"], baud_rate=result["baud"], gate_time=result["gate"])
            id_info = self.qcm.check_id()
            
            info_text = f"Port: {result['port']}\nBaud: {result['baud']}\nGate: {result['gate']}s\nID: {id_info[0]}"
            self._update_info(info_text)
            self.status_var.set(f"Connected to {result['port']}")
            
            # Clear existing data
            self.clear_data(silent=True)
            
            # Start polling
            self._start_timer(int(result["gate"] * 1000))
            
        except Exception as e:
            messagebox.showerror("Connection Error", f"Failed to connect:\n\n{str(e)}")
            self.status_var.set("Connection failed.")

    def disconnect_device(self):
        """Disconnect from QCM200 device."""
        if not self.qcm:
            messagebox.showinfo("Info", "No device to disconnect.")
            return
        
        # Stop logging if active
        if self.saving:
            self.stop_logging()
        
        # Stop timer and disconnect
        self._stop_timer()
        self.qcm.disconnect()
        self.qcm = None
        
        self._update_info("No device connected.")
        self.status_var.set("Device disconnected.")

    # ---------- Data acquisition ----------
    def _start_timer(self, interval_ms: int):
        """Start periodic data acquisition timer."""
        self._stop_timer()
        self.timer_id = self.after(interval_ms, self._update_data)

    def _stop_timer(self):
        """Stop periodic data acquisition timer."""
        if self.timer_id is not None:
            self.after_cancel(self.timer_id)
            self.timer_id = None

    def _update_data(self):
        """Timer callback to acquire and plot data."""
        if not self.qcm or not self.qcm.is_connected():
            return
        
        try:
            freq, res = self.qcm.get_data()
        except Exception as e:
            self.status_var.set(f"Read error: {e}")
            return
        
        # Calculate elapsed time
        if self.log_start_time is not None:
            t = time.time() - self.log_start_time
        else:
            t = len(self.time_data) * self.qcm.gate_time
        
        # Append data
        self.time_data.append(t)
        self.freq_data.append(freq)
        self.res_data.append(res)
        
        # Update plots
        self.line_freq.set_data(self.time_data, self.freq_data)
        self.line_res.set_data(self.time_data, self.res_data)
        
        # Auto-scale
        self.ax_freq.relim()
        self.ax_freq.autoscale_view()
        self.ax_res.relim()
        self.ax_res.autoscale_view()
        
        self.canvas.draw_idle()
        
        self.plot_status_var.set(f"{len(self.time_data)} points | Last: F={freq:.2f} Hz, R={res:.3f} Ω")
        
        # Write to file if logging
        if self.saving and self.save_file:
            try:
                self.save_file.write(f"{t:12.3f}  {freq:12.3f}  {res:10.4f}\n")
                self.save_file.flush()
            except IOError as e:
                self.status_var.set(f"Write error: {e}")
        
        # Schedule next update
        if self.qcm:
            self.timer_id = self.after(int(self.qcm.gate_time * 1000), self._update_data)

    # ---------- Data logging ----------
    def start_logging(self):
        """Start logging data to file."""
        if self.saving:
            messagebox.showinfo("Info", "Data logging is already active.")
            return
        
        if not self.qcm:
            messagebox.showwarning("Warning", "Please connect a device first.")
            return
        
        # Select file
        fname = filedialog.asksaveasfilename(
            title="Save Data File",
            initialdir=DEFAULT_SAVE_DIR,
            defaultextension=".txt",
            filetypes=[("Text Files", "*.txt"), ("All Files", "*.*")]
        )
        if not fname:
            return
        
        # Ensure .txt extension
        if not fname.endswith('.txt'):
            fname += '.txt'
        
        # Avoid overwriting
        out_path = Path(fname)
        counter = 1
        while out_path.exists():
            out_path = out_path.parent / f"{out_path.stem}_{counter}{out_path.suffix}"
            counter += 1
        
        # Open file
        try:
            self.save_file = open(out_path, 'w', buffering=1)
            
            # Write header
            self.save_file.write("# QCM200 Data Log\n")
            self.save_file.write(f"# Started: {time.strftime('%Y-%m-%d %H:%M:%S')}\n")
            self.save_file.write(f"# Port: {self.qcm.port}, Baud: {self.qcm.baud_rate}\n")
            self.save_file.write("# Time(s)    Frequency(Hz)    Resistance(Ohm)\n")
            
        except IOError as e:
            messagebox.showerror("File Error", f"Cannot create file:\n{out_path}\n\n{e}")
            return
        
        # Set logging state
        self.saving = True
        self.log_start_time = time.time()
        
        # Clear existing data
        self.clear_data(silent=True)
        
        self.status_var.set(f"Logging to: {out_path.name}")

    def stop_logging(self):
        """Stop logging data."""
        if not self.saving:
            messagebox.showinfo("Info", "Data logging is not active.")
            return
        
        # Close file
        if self.save_file:
            try:
                self.save_file.close()
            except:
                pass
            self.save_file = None
        
        # Reset state
        self.saving = False
        self.log_start_time = None
        
        self.status_var.set("Logging stopped.")

    def clear_data(self, silent: bool = False):
        """Clear all data buffers and plots."""
        self.time_data.clear()
        self.freq_data.clear()
        self.res_data.clear()
        
        self.line_freq.set_data([], [])
        self.line_res.set_data([], [])
        
        self.ax_freq.relim()
        self.ax_freq.autoscale_view()
        self.ax_res.relim()
        self.ax_res.autoscale_view()
        
        self.canvas.draw_idle()
        
        self.plot_status_var.set("No data.")
        
        if not silent:
            self.status_var.set("Data cleared.")

    # ---------- Snapshot functions ----------
    def take_snapshot(self):
        """Copy current data to snapshot viewer."""
        if not self.time_data:
            messagebox.showinfo("Info", "No data available to snapshot.")
            return
        
        # Clear snapshot axes
        self.snap_ax_freq.clear()
        self.snap_ax_res.clear()
        
        # Plot data
        self.snap_ax_freq.plot(self.time_data, self.freq_data, color=LINE_COLOR_FREQ, lw=1.2)
        self.snap_ax_freq.set_ylabel("Frequency (Hz)", fontsize=8)
        self.snap_ax_freq.grid(True, alpha=0.3, linewidth=0.5)
        
        self.snap_ax_res.plot(self.time_data, self.res_data, color=LINE_COLOR_RES, lw=1.2)
        self.snap_ax_res.set_ylabel("Resistance (Ω)", fontsize=8)
        self.snap_ax_res.set_xlabel("Time (s)", fontsize=8)
        self.snap_ax_res.grid(True, alpha=0.3, linewidth=0.5)
        
        # Copy axis limits from main plot
        freq_xlim = self.ax_freq.get_xlim()
        freq_ylim = self.ax_freq.get_ylim()
        res_xlim = self.ax_res.get_xlim()
        res_ylim = self.ax_res.get_ylim()
        
        self.snap_ax_freq.set_xlim(freq_xlim)
        self.snap_ax_freq.set_ylim(freq_ylim)
        self.snap_ax_res.set_xlim(res_xlim)
        self.snap_ax_res.set_ylim(res_ylim)
        
        # Update entry fields
        self.snap_freq_xmin.delete(0, tk.END); self.snap_freq_xmin.insert(0, f"{freq_xlim[0]:.4f}")
        self.snap_freq_xmax.delete(0, tk.END); self.snap_freq_xmax.insert(0, f"{freq_xlim[1]:.4f}")
        self.snap_freq_ymin.delete(0, tk.END); self.snap_freq_ymin.insert(0, f"{freq_ylim[0]:.4f}")
        self.snap_freq_ymax.delete(0, tk.END); self.snap_freq_ymax.insert(0, f"{freq_ylim[1]:.4f}")
        
        self.snap_res_xmin.delete(0, tk.END); self.snap_res_xmin.insert(0, f"{res_xlim[0]:.4f}")
        self.snap_res_xmax.delete(0, tk.END); self.snap_res_xmax.insert(0, f"{res_xlim[1]:.4f}")
        self.snap_res_ymin.delete(0, tk.END); self.snap_res_ymin.insert(0, f"{res_ylim[0]:.4f}")
        self.snap_res_ymax.delete(0, tk.END); self.snap_res_ymax.insert(0, f"{res_ylim[1]:.4f}")
        
        self.snap_fig.tight_layout()
        self.snap_canvas.draw()
        
        self.status_var.set("Snapshot taken.")

    def apply_snapshot_range(self, axis_type: str):
        """Apply custom axis ranges to snapshot."""
        try:
            if axis_type == "freq":
                xmin = float(self.snap_freq_xmin.get())
                xmax = float(self.snap_freq_xmax.get())
                ymin = float(self.snap_freq_ymin.get())
                ymax = float(self.snap_freq_ymax.get())
                ax = self.snap_ax_freq
                data_y = np.array(self.freq_data)
            else:
                xmin = float(self.snap_res_xmin.get())
                xmax = float(self.snap_res_xmax.get())
                ymin = float(self.snap_res_ymin.get())
                ymax = float(self.snap_res_ymax.get())
                ax = self.snap_ax_res
                data_y = np.array(self.res_data)
        except ValueError:
            messagebox.showwarning("Invalid Input", "Please enter valid numbers for axis ranges.")
            return
        
        # Apply X limits
        if xmin < xmax:
            ax.set_xlim(xmin, xmax)
        
        # Apply Y limits (auto if min >= max)
        if ymin >= ymax:
            # Auto-scale Y based on visible X range
            data_x = np.array(self.time_data)
            mask = (data_x >= xmin) & (data_x <= xmax)
            if mask.any() and len(data_y) > 0:
                visible_y = data_y[mask]
                if len(visible_y) > 0:
                    y_min, y_max = visible_y.min(), visible_y.max()
                    pad = (y_max - y_min) * 0.05 if y_max > y_min else 0.1
                    ax.set_ylim(y_min - pad, y_max + pad)
        else:
            ax.set_ylim(ymin, ymax)
        
        self.snap_canvas.draw()

    # ---------- Utility ----------
    def _update_info(self, text: str):
        """Update connection info text box."""
        self.info_text.config(state="normal")
        self.info_text.delete(1.0, tk.END)
        self.info_text.insert(1.0, text)
        self.info_text.config(state="disabled")

    # ---------- Event handlers ----------
    def destroy(self):
        """Handle window close event."""
        # Stop timer
        self._stop_timer()
        
        # Stop logging
        if self.saving:
            self.stop_logging()
        
        # Disconnect device
        if self.qcm:
            self.qcm.disconnect()
        
        super().destroy()

# --------------------------- Main ---------------------------
if __name__ == "__main__":
    app = QCM200MonitorGUI()
    app.mainloop()