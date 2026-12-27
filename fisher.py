"""Terraria fishing bot that works by ear: it listens to what Windows is playing and clicks.

    python fisher.py listen          print every bobber "plop" it hears, never click
    python fisher.py run             fish (F8 = start/pause, F9 = quit)
    python fisher.py replay x.wav    run the detector over a recording

The bobber makes the same plop when it lands and when a fish bites, so after a cast
the first plop means "landed" and the next one means "bite".
"""
import argparse
import queue
import random
import sys
import time
from pathlib import Path

import numpy as np
from scipy import fft, signal
from scipy.io import wavfile

RATE = 12000            # everything is matched at this sample rate
BAND = (300, 3000)      # Hz, where the plop lives; drops bass and hiss
THRESHOLD = 0.70        # real plops score about 0.9, other sounds about 0.5 or less
MIN_RMS = 1e-4          # ignore near-silence
PITCHES = np.linspace(-0.2, 0.2, 33)   # octaves; the plop's pitch varies between plays
TEMPLATE = Path(__file__).with_name("plop.wav")


class Preprocessor:
    """Streaming: raw frames at the device rate -> band-passed mono at RATE."""

    def __init__(self, rate):
        self.step = rate / RATE
        self.sos = signal.butter(4, BAND, "band", fs=rate, output="sos")
        self.zi = np.zeros((self.sos.shape[0], 2))
        self.pos = 0.0          # next output sample, in input samples from `tail` start
        self.tail = np.zeros(0)

    def __call__(self, frames):
        mono = frames.mean(axis=1) if frames.ndim == 2 else frames
        y, self.zi = signal.sosfilt(self.sos, mono, zi=self.zi)
        y = np.concatenate([self.tail, y])
        at = np.arange(self.pos, len(y) - 1, self.step)
        if not len(at):
            self.tail = y
            return at
        out = np.interp(at, np.arange(len(y)), y)
        nxt = at[-1] + self.step
        keep = min(int(nxt), len(y))
        self.tail, self.pos = y[keep:], nxt - keep
        return out


class PlopDetector:
    """Normalized cross-correlation against the plop at several pitches.

    Normalized means volume does not matter, only the shape of the sound.
    """

    def __init__(self, rate):
        self.pre = Preprocessor(rate)
        _, plop = wavfile.read(TEMPLATE)
        plop = plop.astype(float)
        idx = np.arange(len(plop))
        bank = [np.interp(np.arange(0, len(plop) - 1, 2.0 ** p), idx, plop) for p in PITCHES]
        self.n = min(map(len, bank))        # equal lengths allow one matrix product
        bank = np.array([b[:self.n] - b[:self.n].mean() for b in bank])
        self.bank = bank / np.linalg.norm(bank, axis=1, keepdims=True)
        self.spectra = {}                   # FFT size -> spectrum of the bank
        self.buf = np.zeros(self.n - 1)
        self.seen = 0
        self.start = None                   # sample where the current plop began to match
        self.peak = 0.0

    def feed(self, frames):
        """Return [(time_in_seconds, score)] for plops completed in this chunk."""
        new = self.pre(frames)
        if not len(new):
            return []
        x = np.concatenate([self.buf, new])
        self.buf = x[-(self.n - 1):]
        size = fft.next_fast_len(max(len(x), 2048), real=True)
        if size not in self.spectra:
            self.spectra[size] = np.conj(fft.rfft(self.bank, size))
        corr = fft.irfft(fft.rfft(x, size) * self.spectra[size], size)
        best = corr[:, :len(new)].max(axis=0)
        total = np.cumsum(np.concatenate([[0.0], x * x]))
        energy = total[self.n:] - total[:-self.n]
        scores = np.where(energy > self.n * MIN_RMS ** 2,
                          best / np.sqrt(np.maximum(energy, 1e-12)), 0.0)
        # A plop is reported 40 ms after it starts to match, with its peak score, and
        # nothing more is reported until 250 ms after it started.
        hits = []
        for i in np.flatnonzero(scores > THRESHOLD):
            at = self.seen + int(i)
            if self.start is None or at - self.start > 0.25 * RATE:
                self.start, self.peak, self.reported = at, 0.0, False
            self.peak = max(self.peak, float(scores[i]))
        self.seen += len(new)
        if self.start is not None and not self.reported and self.seen - self.start >= 0.04 * RATE:
            hits.append((self.start / RATE, self.peak))
            self.reported = True
        return hits


class Fisher:
    """Decides when to click. No audio or Windows code here, so it can be tested anywhere."""

    LAND_TIMEOUT = 3.0      # no landing plop: the cast failed, or the click reeled in instead
    SETTLE = 0.7            # ignore plops right after landing (bobber bouncing)
    BITE_TIMEOUT = 90.0
    MAX_FAILS = 10          # casts in a row with no landing
    MAX_DRY = 3             # casts in a row with no bite (out of bait?)

    def __init__(self, log=print):
        self.log = log
        self.catches = 0
        self.reset(0.0)

    def reset(self, now):
        self.fails = self.dry = 0
        self.go("cast", now + 0.5)

    def go(self, state, until):
        self.state, self.until = state, until

    def step(self, now, plop):
        """Return True when it is time to click. Sets state to 'stopped' on giving up."""
        due = now >= self.until
        if self.state == "cast" and due:
            self.go("landing", now + self.LAND_TIMEOUT)
            return True
        if self.state == "landing":
            if plop:
                self.fails = 0
                self.landed = now
                self.log("bobber in water, waiting for a bite")
                self.go("waiting", now + self.BITE_TIMEOUT)
            elif due:
                self.fails += 1
                self.log("did not hear the bobber land, clicking again")
                self.go("cast", now)
                if self.fails >= self.MAX_FAILS:
                    self.log("stopping: cannot hear the bobber (sound on? aimed at water?)")
                    self.go("stopped", now)
        elif self.state == "waiting":
            if plop and now - self.landed > self.SETTLE:
                self.dry = 0
                self.go("reel", now + random.uniform(0.08, 0.25))
            elif due:
                self.dry += 1
                self.log("no bite for a long time, recasting")
                self.go("reel_empty", now)
        elif self.state in ("reel", "reel_empty") and due:
            if self.state == "reel":
                self.catches += 1
                self.log(f"bite #{self.catches}, reeling in")
            self.go("cast", now + random.uniform(1.2, 1.8))
            if self.dry >= self.MAX_DRY:
                self.log("stopping: no bites at all (out of bait?)")
                self.go("stopped", now)
            return True
        return False


class Loopback:
    """What the default Windows output device is playing, through WASAPI loopback."""

    def __init__(self):
        import pyaudiowpatch as pa
        self.queue = queue.Queue()
        self.pa = pa.PyAudio()
        dev = self.pa.get_default_wasapi_loopback()
        self.rate = int(dev["defaultSampleRate"])
        self.channels = dev["maxInputChannels"]

        def callback(data, count, info, status):
            self.queue.put(data)
            return None, pa.paContinue

        self.stream = self.pa.open(
            format=pa.paFloat32, channels=self.channels, rate=self.rate, input=True,
            input_device_index=dev["index"], frames_per_buffer=self.rate // 50,
            stream_callback=callback)
        print(f"listening to: {dev['name']} ({self.rate} Hz)")

    def read(self):
        try:
            chunks = [self.queue.get(timeout=0.15)]
        except queue.Empty:     # Windows sends nothing at all while nothing is playing
            return np.zeros((int(self.rate * 0.15), 1))
        while not self.queue.empty():
            chunks.append(self.queue.get())
        return np.frombuffer(b"".join(chunks), np.float32).reshape(-1, self.channels).astype(float)

    def close(self):
        self.stream.close()
        self.pa.terminate()


class Windows:
    F8, F9 = 0x77, 0x78

    def __init__(self, titles):
        import ctypes
        self.ctypes, self.user32 = ctypes, ctypes.windll.user32
        self.titles = tuple(titles)
        self.down = {}

    def title(self):
        buf = self.ctypes.create_unicode_buffer(256)
        self.user32.GetWindowTextW(self.user32.GetForegroundWindow(), buf, 256)
        return buf.value

    def focused(self):
        return self.title().startswith(self.titles)

    def pressed(self, key):
        """True once per key press."""
        now = bool(self.user32.GetAsyncKeyState(key) & 0x8000)
        was, self.down[key] = self.down.get(key, False), now
        return now and not was

    def click(self):
        self.user32.mouse_event(0x0002, 0, 0, 0, 0)     # left down
        try:
            time.sleep(random.uniform(0.05, 0.09))      # long enough for the game to see it
        finally:
            self.user32.mouse_event(0x0004, 0, 0, 0, 0) # left up


def stamp(msg):
    print(time.strftime("%H:%M:%S"), msg, flush=True)


def listen():
    audio = Loopback()
    detector = PlopDetector(audio.rate)
    print("cast and fish by hand; each plop should show up here. Ctrl+C to quit")
    try:
        while True:
            for _, score in detector.feed(audio.read()):
                stamp(f"plop (score {score:.2f})")
    finally:
        audio.close()


def run(titles):
    win = Windows(titles)
    audio = Loopback()
    detector = PlopDetector(audio.rate)
    fisher = Fisher(stamp)
    active = False
    print("hold the rod, aim at the water. F8 = start/pause, F9 = quit")
    try:
        while True:
            plop = bool(detector.feed(audio.read()))
            now = time.monotonic()
            if win.pressed(win.F9):
                break
            if win.pressed(win.F8):
                active = not active
                stamp("started" if active else "paused")
                fisher.reset(now)
            if not active:
                continue
            if not win.focused():
                stamp(f"paused: the active window is {win.title()!r}, not Terraria. "
                      "Press F8 in the game to resume")
                active = False
                continue
            if fisher.step(now, plop):
                win.click()
            if fisher.state == "stopped":
                active = False
    finally:
        audio.close()
        stamp(f"done, reeled in {fisher.catches} bites")


def replay(path):
    rate, audio = wavfile.read(path)
    if audio.dtype.kind == "i":
        audio = audio / np.iinfo(audio.dtype).max
    detector = PlopDetector(rate)
    chunk = rate // 50
    for i in range(0, len(audio), chunk):
        for t, score in detector.feed(audio[i:i + chunk]):
            print(f"{t:7.2f}s  plop (score {score:.2f})")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("listen")
    sub.add_parser("run").add_argument(
        "--title", action="append", help="start of the game's window title, if not recognised")
    sub.add_parser("replay").add_argument("file")
    args = ap.parse_args()
    try:
        if args.cmd == "replay":
            replay(args.file)
        elif sys.platform != "win32":
            sys.exit("listen and run need Windows")
        elif args.cmd == "listen":
            listen()
        else:
            run(args.title or ["Terraria:", "tModLoader"])
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
