"""Recognises the bobber's plop in a stream of audio."""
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
