"""Talks to Windows: hotkeys, mouse clicks and the state of the game window."""
import ctypes
import random
import time
from ctypes import wintypes
from pathlib import PureWindowsPath

D3D_FULL_SCREEN = 3             # QUNS_RUNNING_D3D_FULL_SCREEN


class Game:
    def __init__(self, titles, processes, keys):
        self.user32 = ctypes.WinDLL("user32")
        self.user32.GetForegroundWindow.restype = wintypes.HWND
        self.user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        self.user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.c_void_p]
        self.kernel32 = ctypes.WinDLL("kernel32")
        self.kernel32.OpenProcess.restype = wintypes.HANDLE
        self.kernel32.QueryFullProcessImageNameW.argtypes = [
            wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.c_void_p]
        self.kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        self.titles = tuple(titles)
        self.processes = {p.lower() for p in processes}
        self.down = {}
        for key in keys:                # forget presses from before the script started
            self.user32.GetAsyncKeyState(key)

    def title(self, window=None):
        """Title of a window, by default the active one."""
        buf = ctypes.create_unicode_buffer(256)
        self.user32.GetWindowTextW(window or self.user32.GetForegroundWindow(), buf, 256)
        return buf.value

    def process_name(self, pid):
        handle = self.kernel32.OpenProcess(0x1000, False, pid)      # limited information
        if not handle:
            return ""
        buf, size = ctypes.create_unicode_buffer(1024), wintypes.DWORD(1024)
        self.kernel32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size))
        self.kernel32.CloseHandle(handle)
        return PureWindowsPath(buf.value).name.lower()

    def find_pid(self):
        """Process id of the running game, or None. Needs both the title and the .exe to match."""
        found = []

        @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        def visit(window, _):
            if self.title(window).startswith(self.titles):
                pid = wintypes.DWORD()
                self.user32.GetWindowThreadProcessId(window, ctypes.byref(pid))
                if self.process_name(pid.value) in self.processes:
                    found.append(pid.value)
            return not found

        self.user32.EnumWindows(visit, 0)
        return found[0] if found else None

    def focused(self):
        return self.title().startswith(self.titles)

    def exclusive(self):
        """True if a game owns the screen, so no other window can be drawn over it."""
        state = ctypes.c_int()
        ctypes.windll.shell32.SHQueryUserNotificationState(ctypes.byref(state))
        return state.value == D3D_FULL_SCREEN

    def pressed(self, key):
        """True once per key press, including a tap that ended between two calls."""
        state = self.user32.GetAsyncKeyState(key)
        was, self.down[key] = self.down.get(key, False), bool(state & 0x8000)
        return bool(state & 0x8001) and not was

    def click(self):
        self.user32.mouse_event(0x0002, 0, 0, 0, 0)     # left down
        try:
            time.sleep(random.uniform(0.05, 0.09))      # long enough for the game to see it
        finally:
            self.user32.mouse_event(0x0004, 0, 0, 0, 0) # left up
