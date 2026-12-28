"""Captures the sound of one program only, through WASAPI process loopback.

PyAudioWPatch can only record a whole output device, so this calls Windows directly.
Needs Windows 10 version 2004 or newer.
"""
import ctypes
import queue
import threading
import time
from ctypes import POINTER, byref, c_int, c_long, c_uint32, c_uint64, c_void_p, wintypes

import numpy as np

RATE, CHANNELS = 48000, 2
WAIT = 0.15             # seconds to wait for sound before reporting silence
RECHECK = 2.0           # seconds between checks that the program is still the same one

LOOPBACK, EVENT_CALLBACK, AUTO_CONVERT = 0x00020000, 0x00040000, 0x80000000
SILENT = 0x2            # AUDCLNT_BUFFERFLAGS_SILENT

ole32 = ctypes.WinDLL("ole32")
kernel32 = ctypes.WinDLL("kernel32")
kernel32.CreateEventW.restype = wintypes.HANDLE
kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
kernel32.CloseHandle.argtypes = [wintypes.HANDLE]


class GUID(ctypes.Structure):
    _fields_ = [("data", ctypes.c_ubyte * 16)]

    def __init__(self, text):
        super().__init__()
        ole32.CLSIDFromString(ctypes.c_wchar_p(text), byref(self))


IID_UNKNOWN = GUID("{00000000-0000-0000-C000-000000000046}")
IID_AGILE = GUID("{94EA2B94-E9CC-49E0-C0FF-EE64CA8F5B90}")
IID_HANDLER = GUID("{41D949AB-9862-444A-80F6-C261334DA5EB}")
IID_AUDIO_CLIENT = GUID("{1CB9AD4C-DBFA-4C32-B178-C2F568A703B2}")
IID_CAPTURE_CLIENT = GUID("{C8ADBD64-E71E-48A0-A4DE-185C395CD317}")


class ActivationParams(ctypes.Structure):
    _fields_ = [("type", c_uint32), ("pid", c_uint32), ("mode", c_uint32)]


class PropVariant(ctypes.Structure):    # only the "blob" variety
    _fields_ = [("vt", ctypes.c_uint16), ("reserved", ctypes.c_uint16 * 3),
                ("size", c_uint32), ("data", c_void_p)]


class WaveFormat(ctypes.Structure):
    _pack_ = 1
    _layout_ = "ms"
    _fields_ = [("tag", ctypes.c_uint16), ("channels", ctypes.c_uint16), ("rate", c_uint32),
                ("bytes_per_second", c_uint32), ("block", ctypes.c_uint16),
                ("bits", ctypes.c_uint16), ("extra", ctypes.c_uint16)]


def check(result, what):
    if result < 0:
        raise OSError(f"{what} failed (0x{result & 0xFFFFFFFF:08X})")


def call(obj, index, types, *args):
    """Call method number `index` of a COM object."""
    table = ctypes.cast(obj, POINTER(POINTER(c_void_p))).contents
    return ctypes.WINFUNCTYPE(c_long, c_void_p, *types)(table[index])(obj, *args)


def release(obj):
    if obj:
        call(obj, 2, [])


class CompletionHandler:
    """The minimal COM object Windows calls back when the capture is ready."""

    def __init__(self):
        self.done = threading.Event()
        known = [bytes(i.data) for i in (IID_UNKNOWN, IID_AGILE, IID_HANDLER)]

        def query(this, iid, out):
            found = ctypes.string_at(iid, 16) in known
            out[0] = this if found else None
            return 0 if found else -2147467262      # E_NOINTERFACE

        def completed(this, operation):
            self.done.set()
            return 0

        count = ctypes.WINFUNCTYPE(ctypes.c_ulong, c_void_p)
        # kept on self: Windows holds bare pointers to all of this
        self.methods = (
            ctypes.WINFUNCTYPE(c_long, c_void_p, c_void_p, POINTER(c_void_p))(query),
            count(lambda this: 1), count(lambda this: 1),
            ctypes.WINFUNCTYPE(c_long, c_void_p, c_void_p)(completed))
        self.table = (c_void_p * 4)(*[ctypes.cast(m, c_void_p).value for m in self.methods])
        self.object = c_void_p(ctypes.addressof(self.table))
        self.pointer = c_void_p(ctypes.addressof(self.object))


class ProcessCapture:
    """An open recording of one process and its children."""

    def __init__(self, pid):
        self.client = self.capture = None
        self.event = kernel32.CreateEventW(None, False, False, None)
        try:
            self.open(pid)
        except Exception:
            self.close()
            raise

    def open(self, pid):
        params = ActivationParams(1, pid, 0)            # process loopback, include children
        variant = PropVariant(vt=65, size=ctypes.sizeof(params), data=ctypes.addressof(params))
        self.handler = CompletionHandler()
        operation = c_void_p()
        activate = ctypes.WinDLL("mmdevapi").ActivateAudioInterfaceAsync
        activate.argtypes = [ctypes.c_wchar_p, c_void_p, c_void_p, c_void_p, c_void_p]
        activate.restype = c_long
        check(activate("VAD\\Process_Loopback", byref(IID_AUDIO_CLIENT), byref(variant),
                       self.handler.pointer, byref(operation)), "starting process capture")
        try:
            if not self.handler.done.wait(5):
                raise OSError("Windows did not answer the capture request")
            result, client = c_long(), c_void_p()
            check(call(operation, 3, [c_void_p, c_void_p], byref(result), byref(client)), "activation")
            check(result.value, "activation")
        finally:
            release(operation)
        self.client = client

        block = CHANNELS * 4
        wave = WaveFormat(3, CHANNELS, RATE, RATE * block, block, 32, 0)    # 3 = float
        check(call(client, 3, [c_int, wintypes.DWORD, ctypes.c_longlong, ctypes.c_longlong, c_void_p, c_void_p],
                   0, LOOPBACK | EVENT_CALLBACK | AUTO_CONVERT, 10_000_000, 0, byref(wave), None),
              "Initialize")
        check(call(client, 13, [wintypes.HANDLE], self.event), "SetEventHandle")
        capture = c_void_p()
        check(call(client, 14, [c_void_p, c_void_p], byref(IID_CAPTURE_CLIENT), byref(capture)), "GetService")
        self.capture = capture
        check(call(client, 10, []), "Start")

    def packets(self):
        """Everything recorded since the last call, as a list of arrays."""
        out = []
        while True:
            size = c_uint32()
            check(call(self.capture, 5, [c_void_p], byref(size)), "GetNextPacketSize")
            if not size.value:
                return out
            data, frames, flags, a, b = c_void_p(), c_uint32(), wintypes.DWORD(), c_uint64(), c_uint64()
            check(call(self.capture, 3, [c_void_p] * 5, byref(data), byref(frames), byref(flags),
                       byref(a), byref(b)), "GetBuffer")
            if not frames.value:
                return out
            if flags.value & SILENT:
                out.append(np.zeros((frames.value, CHANNELS)))
            else:
                raw = ctypes.string_at(data, frames.value * CHANNELS * 4)
                out.append(np.frombuffer(raw, np.float32).reshape(-1, CHANNELS).astype(float))
            check(call(self.capture, 4, [c_uint32], frames.value), "ReleaseBuffer")

    def read(self):
        """Wait for sound and return it; an empty list means nothing was played."""
        chunks = self.packets()
        if not chunks:
            kernel32.WaitForSingleObject(self.event, int(WAIT * 1000))
            chunks = self.packets()
        return chunks

    def close(self):
        if self.client:
            call(self.client, 11, [])
        release(self.capture)
        release(self.client)
        self.capture = self.client = None
        if self.event:
            kernel32.CloseHandle(self.event)
            self.event = None


class GameAudio:
    """Same interface as audio.Loopback, but hears only the game.

    Copes with the game not running yet, being closed or being restarted. Windows keeps
    only about 30 ms of this sound, less than a mouse click takes, so a thread collects it.
    """

    rate = RATE

    def __init__(self, find_pid, log=print):
        self.find_pid, self.log = find_pid, log
        self.pid = self.capture = self.message = None
        self.queue = queue.Queue()
        self.stopping = threading.Event()
        self.thread = threading.Thread(target=self.work, daemon=True)
        self.thread.start()

    def say(self, message):
        if message != self.message:
            self.message = message
            self.log(message)

    def refresh(self):
        """Follow the game: start recording it, or a new copy of it."""
        pid = self.find_pid()
        if pid != self.pid or pid is None:
            self.drop()
            self.pid = pid
        if pid is None:
            self.say("waiting for the game to start")
        elif not self.capture:
            self.capture = ProcessCapture(pid)
            self.say(f"listening to the game only (process {pid})")

    def drop(self):
        if self.capture:
            self.capture.close()
            self.capture = None

    def work(self):
        ole32.CoInitializeEx(None, 0)
        check_at = 0.0
        while not self.stopping.is_set():
            try:
                if time.monotonic() >= check_at:
                    check_at = time.monotonic() + RECHECK
                    self.refresh()
                if self.capture:
                    for chunk in self.capture.read():
                        self.queue.put(chunk)
                else:
                    self.stopping.wait(WAIT)
            except OSError as error:    # old Windows, or the output device was unplugged
                self.say(f'cannot hear the game, retrying: {error}. '
                         'If this stays, set source = "all" in config.toml')
                self.drop()
        self.drop()
        ole32.CoUninitialize()

    def read(self):
        try:
            chunks = [self.queue.get(timeout=WAIT)]
        except queue.Empty:
            return np.zeros((int(RATE * WAIT), CHANNELS))
        while not self.queue.empty():
            chunks.append(self.queue.get())
        return np.concatenate(chunks)

    def close(self):
        self.stopping.set()
        self.thread.join(2)
