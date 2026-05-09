# -*- coding: utf-8 -*-
"""Shared visual system for the QCM200 monitor."""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk

import matplotlib as mpl


NAV_H = 48
CTRL_W = 450
WINDOW_SIZE = "1480x900"
WINDOW_MIN = (1180, 760)

# Tesla-inspired design tokens, translated from the DataProcess webapp CSS.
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

# Backward-compatible aliases used by plotting/acquisition code.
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


def configure_matplotlib() -> None:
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


def setup_ttk_style(root: tk.Tk) -> ttk.Style:
    style = ttk.Style(root)
    try:
        style.theme_use("clam")
    except tk.TclError:
        pass

    root.option_add("*Font", FONT_BODY)
    root.option_add("*TCombobox*Listbox.font", FONT_BODY)

    style.configure(".", font=FONT_BODY, background=C_BG, foreground=C_GRAPHITE)
    style.configure("App.TFrame", background=C_BG)
    style.configure("Nav.TFrame", background=C_WHITE)
    style.configure("Shell.TFrame", background=C_BG)
    style.configure("Sidebar.TFrame", background=C_WHITE)
    style.configure("Card.TFrame", background=C_WHITE)
    style.configure("CardAsh.TFrame", background=C_ASH)
    style.configure("Toolbar.TFrame", background=C_WHITE)

    style.configure("TLabel", background=C_BG, foreground=C_GRAPHITE)
    style.configure("NavBrand.TLabel", background=C_WHITE, foreground=C_CARBON, font=FONT_NAV_BRAND)
    style.configure("NavItem.TLabel", background=C_WHITE, foreground=C_PEWTER, font=FONT_NAV, padding=(9, 4))
    style.configure("NavActive.TLabel", background=C_ASH, foreground=C_BLUE, font=("Helvetica Neue", 9, "bold"), padding=(9, 4))
    style.configure("Card.TLabel", background=C_WHITE, foreground=C_GRAPHITE, font=FONT_BODY)
    style.configure("CardTitle.TLabel", background=C_WHITE, foreground=C_CARBON, font=FONT_CARD_TITLE)
    style.configure("Muted.TLabel", background=C_WHITE, foreground=C_PEWTER, font=FONT_SMALL)
    style.configure("Silver.TLabel", background=C_WHITE, foreground=C_SILVER, font=FONT_SMALL)
    style.configure("SidebarMuted.TLabel", background=C_WHITE, foreground=C_PEWTER, font=FONT_SMALL)
    style.configure("Title.TLabel", background=C_BG, foreground=C_CARBON, font=FONT_TITLE)
    style.configure("Subtitle.TLabel", background=C_BG, foreground=C_PEWTER, font=FONT_SUBTITLE)
    style.configure("Section.TLabel", background=C_WHITE, foreground=C_SILVER, font=FONT_SECTION)
    style.configure("SectionAsh.TLabel", background=C_ASH, foreground=C_PEWTER, font=FONT_SECTION)
    style.configure("Metric.TLabel", background=C_WHITE, foreground=C_CARBON, font=FONT_METRIC)
    style.configure("MetricBlue.TLabel", background=C_WHITE, foreground=C_BLUE, font=FONT_METRIC)
    style.configure("MetricRed.TLabel", background=C_WHITE, foreground=C_DANGER, font=FONT_METRIC)
    style.configure("MetricName.TLabel", background=C_WHITE, foreground=C_SILVER, font=FONT_SECTION)
    style.configure("MetricUnit.TLabel", background=C_WHITE, foreground=C_PEWTER, font=FONT_SMALL)
    style.configure("Mono.TLabel", background=C_WHITE, foreground=C_PEWTER, font=FONT_MONO)
    style.configure("Status.TLabel", background=C_WHITE, foreground=C_SILVER, font=FONT_SMALL)

    style.configure(
        "TEntry",
        fieldbackground=C_WHITE,
        foreground=C_CARBON,
        bordercolor=C_PALE,
        lightcolor=C_PALE,
        darkcolor=C_PALE,
        insertcolor=C_CARBON,
        padding=(8, 5),
    )
    style.map(
        "TEntry",
        bordercolor=[("focus", C_BLUE)],
        lightcolor=[("focus", C_BLUE)],
        darkcolor=[("focus", C_BLUE)],
    )
    style.configure(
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
    style.map(
        "TCombobox",
        bordercolor=[("focus", C_BLUE)],
        lightcolor=[("focus", C_BLUE)],
        darkcolor=[("focus", C_BLUE)],
        fieldbackground=[("readonly", C_WHITE)],
        foreground=[("readonly", C_CARBON)],
    )

    style.configure(
        "Primary.TButton",
        background=C_BLUE,
        foreground=C_WHITE,
        borderwidth=0,
        focusthickness=0,
        padding=(16, 7),
        font=("Helvetica Neue", 10),
    )
    style.map(
        "Primary.TButton",
        background=[("active", C_BLUE_HOVER), ("disabled", C_PALE)],
        foreground=[("disabled", C_WHITE)],
    )
    style.configure(
        "Secondary.TButton",
        background=C_WHITE,
        foreground=C_GRAPHITE,
        borderwidth=1,
        bordercolor=C_PALE,
        focusthickness=0,
        padding=(12, 6),
        font=("Helvetica Neue", 9),
    )
    style.map(
        "Secondary.TButton",
        background=[("active", C_ASH), ("disabled", C_WHITE)],
        foreground=[("disabled", C_SILVER)],
        bordercolor=[("active", C_PEWTER), ("disabled", C_CLOUD)],
    )
    style.configure(
        "Danger.TButton",
        background=C_WHITE,
        foreground="#8F3030",
        borderwidth=1,
        bordercolor="#E8CACA",
        focusthickness=0,
        padding=(12, 6),
        font=("Helvetica Neue", 9, "bold"),
    )
    style.map(
        "Danger.TButton",
        background=[("active", "#FFF4F4"), ("disabled", C_WHITE)],
        foreground=[("active", "#7A2323"), ("disabled", C_SILVER)],
        bordercolor=[("active", "#D7AAAA"), ("disabled", C_CLOUD)],
    )
    style.configure(
        "Ghost.TButton",
        background=C_WHITE,
        foreground=C_GRAPHITE,
        borderwidth=1,
        bordercolor="#D7DCE6",
        focusthickness=0,
        padding=(10, 5),
        font=("Helvetica Neue", 9, "bold"),
    )
    style.map(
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
        style.configure(name, background=bg, foreground=fg, font=("Helvetica Neue", 8, "bold"), padding=(7, 2))

    return style


def polish_toolbar(toolbar: tk.Widget) -> None:
    try:
        toolbar.configure(background=C_WHITE)
        for child in toolbar.winfo_children():
            child.configure(background=C_WHITE)
            try:
                child.configure(relief="flat", bd=0)
            except tk.TclError:
                pass
    except tk.TclError:
        pass


def style_axis(ax: object) -> None:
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
