"""Talks to Windows: hotkeys, mouse clicks and the state of the game window."""
import ctypes
import random
import time

START, QUIT = 0x74, 0x75        # F5, F6 (virtual-key codes)
D3D_FULL_SCREEN = 3             # QUNS_RUNNING_D3D_FULL_SCREEN


class Game:
    def __init__(self, titles=()):
        self.user32 = ctypes.windll.user32
        self.titles = tuple(titles)
        self.down = {}
        for key in (START, QUIT):       # forget presses from before the script started
            self.user32.GetAsyncKeyState(key)

    def title(self):
        """Title of the active window."""
        buf = ctypes.create_unicode_buffer(256)
        self.user32.GetWindowTextW(self.user32.GetForegroundWindow(), buf, 256)
        return buf.value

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
