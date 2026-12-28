"""A small status panel on top of the game. Mouse clicks go through it."""
import ctypes
import time
import tkinter as tk
from ctypes import wintypes

BACKGROUND = "#14181f"
GREEN, YELLOW, RED, BLUE = "#6ee787", "#f2cc60", "#ff7b72", "#79c0ff"

GWL_EXSTYLE = -20
# layered | click-through | no taskbar button | never takes focus
EX_STYLE = 0x00080000 | 0x00000020 | 0x00000080 | 0x08000000
HWND_TOPMOST = -1
KEEP_PLACE = 0x0001 | 0x0002 | 0x0010       # no resize, no move, no activation


class Osd:
    """No thread of its own: call show() regularly from the main loop."""

    WIDTH, HEIGHT = 440, 78

    def __init__(self, opacity, top):
        self.user32 = ctypes.WinDLL("user32")
        self.user32.GetForegroundWindow.restype = wintypes.HWND
        self.user32.SetForegroundWindow.argtypes = [wintypes.HWND]
        active = self.user32.GetForegroundWindow()

        self.root = tk.Tk()
        self.root.withdraw()
        self.root.overrideredirect(True)
        x = (self.root.winfo_screenwidth() - self.WIDTH) // 2
        self.root.geometry(f"{self.WIDTH}x{self.HEIGHT}+{x}+{top}")
        self.root.configure(bg=BACKGROUND)
        self.root.attributes("-alpha", opacity, "-topmost", True)
        self.lines = []
        for font, color in ((("Segoe UI", 12, "bold"), GREEN), (("Segoe UI", 10), "#ffffff"),
                            (("Segoe UI", 9), "#9aa4b2")):
            label = tk.Label(self.root, font=font, fg=color, bg=BACKGROUND, pady=0, bd=0)
            label.pack(fill="x", pady=(3, 0))
            self.lines.append(label)
        self.root.update_idletasks()

        self.user32.GetParent.argtypes = [wintypes.HWND]
        self.user32.GetParent.restype = wintypes.HWND
        self.user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND] + [ctypes.c_int] * 4 + [wintypes.UINT]
        self.user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
        self.user32.SetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.LONG]
        self.hwnd = self.user32.GetParent(self.root.winfo_id())
        style = self.user32.GetWindowLongW(self.hwnd, GWL_EXSTYLE)
        self.user32.SetWindowLongW(self.hwnd, GWL_EXSTYLE, style | EX_STYLE)
        self.root.deiconify()
        self.root.update()
        self.user32.SetForegroundWindow(active)     # Tk takes focus while opening; give it back
        self.shown = None
        self.raised = 0.0

    def show(self, color, *lines):
        """Show up to three lines of text; the first one is the coloured heading."""
        if (color, lines) != self.shown:
            self.shown = color, lines
            for label, text in zip(self.lines, lines):
                label.config(text=text)
            self.lines[0].config(fg=color)
        if time.monotonic() - self.raised > 1:      # the game may have come up over us
            self.raised = time.monotonic()
            self.user32.SetWindowPos(self.hwnd, HWND_TOPMOST, 0, 0, 0, 0, KEEP_PLACE)
        self.root.update()

    def close(self):
        self.root.destroy()


class NoOsd:
    """Stands in for the panel when it is switched off."""

    def show(self, color, *lines):
        pass

    def close(self):
        pass
