# -*- coding: utf-8 -*-
"""Detached snapshot viewer for QCM200 data."""

from __future__ import annotations

from pathlib import Path
from typing import Callable, Optional, Tuple
import time

import numpy as np

import tkinter as tk
from tkinter import ttk, filedialog, messagebox

import matplotlib.pyplot as plt
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg, NavigationToolbar2Tk

from qcm_memory import AppMemory
from qcm_theme import (
    C_BG,
    C_BORDER,
    C_CLOUD,
    C_FREQ,
    C_RES,
    C_SURFACE,
    C_WHITE,
    polish_toolbar,
    style_axis,
)


class SnapshotViewer:
    """Owns the detached snapshot window and its axis controls."""

    def __init__(
        self,
        parent: tk.Tk,
        memory: AppMemory,
        status_var: tk.StringVar,
        on_memory_changed: Callable[[], None],
        get_live_data: Callable[[], tuple[list[float], list[float], list[float]]],
    ):
        self.parent = parent
        self.memory = memory
        self.status_var = status_var
        self.on_memory_changed = on_memory_changed
        self.get_live_data = get_live_data

        self.time_data: list[float] = []
        self.freq_data: list[float] = []
        self.res_data: list[float] = []

        self.window: Optional[tk.Toplevel] = None
        self.fig: Optional[plt.Figure] = None
        self.ax_freq: Optional[plt.Axes] = None
        self.ax_res: Optional[plt.Axes] = None
        self.canvas: Optional[FigureCanvasTkAgg] = None

    def show(self, time_data: list[float], freq_data: list[float], res_data: list[float]) -> None:
        if not time_data:
            messagebox.showinfo("Info", "No data available to snapshot.")
            return

        self.time_data = list(time_data)
        self.freq_data = list(freq_data)
        self.res_data = list(res_data)
        self._ensure_window()
        self._plot()
        self.status_var.set("Snapshot taken.")

    def show_current(self) -> None:
        self.show(*self.get_live_data())

    def close(self) -> None:
        if self.window is not None:
            try:
                self.window.destroy()
            except tk.TclError:
                pass
        self.window = None
        self.fig = None
        self.ax_freq = None
        self.ax_res = None
        self.canvas = None

    def _ensure_window(self) -> None:
        if self.window is not None and self.window.winfo_exists():
            self.window.lift()
            return

        win = tk.Toplevel(self.parent)
        win.title("QCM200 Snapshot Viewer")
        win.geometry("1220x720")
        win.minsize(1040, 620)
        win.configure(bg=C_BG)
        win.protocol("WM_DELETE_WINDOW", self.close)
        self.window = win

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
        ttk.Button(head, text="Save PNG", style="Ghost.TButton", command=self.save_png).grid(row=0, column=1, sticky="e")

        toolbar_frame = ttk.Frame(plot_body, style="Toolbar.TFrame", padding=(8, 0, 8, 6))
        toolbar_frame.grid(row=1, column=0, sticky="ew")

        plot_frame = ttk.Frame(plot_body, style="Card.TFrame", padding=(10, 0, 10, 10))
        plot_frame.grid(row=2, column=0, sticky="nsew")
        plot_frame.grid_rowconfigure(0, weight=1)
        plot_frame.grid_columnconfigure(0, weight=1)

        self.fig = plt.Figure(figsize=(7.2, 4.9), dpi=100, facecolor=C_SURFACE)
        self.ax_freq, self.ax_res = self.fig.subplots(2, 1, sharex=False)
        self.canvas = FigureCanvasTkAgg(self.fig, master=plot_frame)
        self.canvas.get_tk_widget().grid(row=0, column=0, sticky="nsew")

        toolbar = NavigationToolbar2Tk(self.canvas, toolbar_frame, pack_toolbar=False)
        toolbar.update()
        toolbar.pack(side="left", fill="x")
        polish_toolbar(toolbar)

        ctrl_card, ctrl_body = self._card(win)
        ctrl_card.grid(row=0, column=1, sticky="nsew", padx=(8, 14), pady=14)
        self._section_title(
            ctrl_body,
            "Axis Controls",
            "Set X/Y ranges. Leave Y min >= Y max to auto-scale Y within the visible X range.",
        )
        self._build_axis_controls(ctrl_body)

    def _build_axis_controls(self, parent: tk.Widget) -> None:
        freq_box = ttk.Frame(parent, style="Card.TFrame")
        freq_box.pack(fill="x", pady=(0, 14))
        ttk.Label(freq_box, text="Frequency", style="Section.TLabel").pack(anchor="w", pady=(0, 8))
        self.freq_xmin, self.freq_xmax, self.freq_ymin, self.freq_ymax = self._axis_entries(freq_box)
        ttk.Button(
            freq_box,
            text="Apply Frequency Range",
            style="Secondary.TButton",
            command=lambda: self.apply_range("freq"),
        ).pack(fill="x", pady=(8, 0))

        tk.Frame(parent, bg=C_BORDER, height=1).pack(fill="x", pady=(0, 14))

        res_box = ttk.Frame(parent, style="Card.TFrame")
        res_box.pack(fill="x", pady=(0, 14))
        ttk.Label(res_box, text="Resistance", style="Section.TLabel").pack(anchor="w", pady=(0, 8))
        self.res_xmin, self.res_xmax, self.res_ymin, self.res_ymax = self._axis_entries(res_box)
        ttk.Button(
            res_box,
            text="Apply Resistance Range",
            style="Secondary.TButton",
            command=lambda: self.apply_range("res"),
        ).pack(fill="x", pady=(8, 0))

        ttk.Button(parent, text="Reset Snapshot Autoscale", style="Primary.TButton", command=self.reset_autoscale).pack(fill="x", pady=(10, 8))
        ttk.Button(parent, text="Take New Snapshot", style="Secondary.TButton", command=self.show_current).pack(fill="x")

    def _plot(self) -> None:
        if not (self.fig and self.ax_freq and self.ax_res and self.canvas):
            return

        x = np.asarray(self.time_data, dtype=float)
        f = np.asarray(self.freq_data, dtype=float)
        r = np.asarray(self.res_data, dtype=float)

        self.ax_freq.clear()
        self.ax_res.clear()
        style_axis(self.ax_freq)
        style_axis(self.ax_res)

        self.ax_freq.plot(x, f, color=C_FREQ, lw=1.6, label="Frequency")
        self.ax_res.plot(x, r, color=C_RES, lw=1.6, label="Resistance")

        self.ax_freq.set_ylabel("Frequency (Hz)")
        self.ax_res.set_ylabel("Resistance (Ω)")
        self.ax_freq.set_xlabel("Time (s)")
        self.ax_res.set_xlabel("Time (s)")
        self.ax_freq.legend(loc="upper right", frameon=False, fontsize=9)
        self.ax_res.legend(loc="upper right", frameon=False, fontsize=9)

        self.reset_autoscale(draw=False)
        self.fig.subplots_adjust(left=0.09, right=0.985, top=0.955, bottom=0.10, hspace=0.30)
        self.canvas.draw_idle()

    def reset_autoscale(self, draw: bool = True) -> None:
        if not (self.ax_freq and self.ax_res):
            return

        x = np.asarray(self.time_data, dtype=float)
        f = np.asarray(self.freq_data, dtype=float)
        r = np.asarray(self.res_data, dtype=float)

        xlim = _finite_limits(x, default_span=1.0)
        flim = _finite_limits(f, default_span=0.1)
        rlim = _finite_limits(r, default_span=0.1)

        if xlim:
            self.ax_freq.set_xlim(*xlim)
            self.ax_res.set_xlim(*xlim)
        if flim:
            self.ax_freq.set_ylim(*flim)
        if rlim:
            self.ax_res.set_ylim(*rlim)

        self._fill_entries()
        if draw and self.canvas:
            self.canvas.draw_idle()

    def apply_range(self, axis_type: str) -> None:
        if not (self.ax_freq and self.ax_res and self.canvas):
            return

        if axis_type == "freq":
            entries = (self.freq_xmin, self.freq_xmax, self.freq_ymin, self.freq_ymax)
            ax = self.ax_freq
            data_y = np.asarray(self.freq_data, dtype=float)
        else:
            entries = (self.res_xmin, self.res_xmax, self.res_ymin, self.res_ymax)
            ax = self.ax_res
            data_y = np.asarray(self.res_data, dtype=float)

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
            data_x = np.asarray(self.time_data, dtype=float)
            mask = (data_x >= xmin) & (data_x <= xmax) & np.isfinite(data_y)
            visible_y = data_y[mask]
            if visible_y.size > 0:
                ylim = _finite_limits(visible_y, default_span=0.1)
                if ylim:
                    ax.set_ylim(*ylim)
                    entries[2].delete(0, tk.END)
                    entries[2].insert(0, f"{ylim[0]:.6g}")
                    entries[3].delete(0, tk.END)
                    entries[3].insert(0, f"{ylim[1]:.6g}")

        self.canvas.draw_idle()

    def save_png(self) -> None:
        if not self.fig:
            return
        initial = time.strftime("qcm200_snapshot_%Y%m%d_%H%M%S.png")
        fname = filedialog.asksaveasfilename(
            title="Save Snapshot PNG",
            initialdir=self.memory.snapshot_dir,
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
            self.fig.savefig(out_path, dpi=200, bbox_inches="tight", facecolor=C_SURFACE)
            self.memory.remember_snapshot(out_path)
            self.on_memory_changed()
            self.status_var.set(f"Snapshot saved: {out_path.name}")
        except IOError as e:
            messagebox.showerror("Save Error", f"Could not save snapshot:\n{out_path}\n\n{e}")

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
            ttk.Label(parent, text=subtitle, style="Muted.TLabel", wraplength=330).pack(anchor="w", pady=(5, 10))
        else:
            ttk.Frame(parent, height=7, style="Card.TFrame").pack(fill="x")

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

    def _fill_entries(self) -> None:
        if not (self.ax_freq and self.ax_res):
            return

        def put(entry: ttk.Entry, value: float) -> None:
            entry.delete(0, tk.END)
            entry.insert(0, f"{value:.6g}")

        fx0, fx1 = self.ax_freq.get_xlim()
        fy0, fy1 = self.ax_freq.get_ylim()
        rx0, rx1 = self.ax_res.get_xlim()
        ry0, ry1 = self.ax_res.get_ylim()

        put(self.freq_xmin, fx0)
        put(self.freq_xmax, fx1)
        put(self.freq_ymin, fy0)
        put(self.freq_ymax, fy1)
        put(self.res_xmin, rx0)
        put(self.res_xmax, rx1)
        put(self.res_ymin, ry0)
        put(self.res_ymax, ry1)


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
