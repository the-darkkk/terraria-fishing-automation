"""Captures what Windows is playing."""
import queue

import numpy as np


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
