"""Bar levels straight from sound, for systems without cava. The method follows cava's, so bars move alike."""
import numpy as np

from .audio import BANDS, FPS

RATE = 48000
HOP = RATE // FPS
SIZE = 4096
LOW, HIGH = 40, 12000
SMOOTH = 0.55
GRAVITY = 1.54 / SMOOTH


class Spectrum:
    def __init__(self):
        self.sound = np.zeros(SIZE, np.float32)
        self.window = np.hanning(SIZE).astype(np.float32)
        edges = LOW * (HIGH / LOW) ** (np.arange(BANDS + 1) / BANDS)
        bins = np.round(edges * SIZE / RATE).astype(int)
        for i in range(1, len(bins)):
            bins[i] = max(bins[i], bins[i - 1] + 1)  # every bar gets a slice of its own
        self.bins, self.widths = bins, np.diff(bins)
        self.tilt = edges[:-1] ** 0.85  # music has less energy the higher it gets
        self.previous, self.peak, self.fall, self.memory = np.zeros((4, BANDS))
        self.sensitivity, self.finding = 1.0, True

    def __call__(self, sound):
        """HOP new mono samples -> 15 levels, 0-255"""
        self.sound = np.concatenate((self.sound[len(sound):], sound))[-SIZE:]
        silent = not np.any(np.abs(self.sound) > 1e-5)
        power = np.abs(np.fft.rfft(self.sound * self.window))
        out = np.add.reduceat(power, self.bins)[:-1] / self.widths * self.tilt * self.sensitivity * 1e-5
        falling = out < self.previous
        dropped = self.peak * (1 - self.fall ** 2 * GRAVITY)
        self.peak = np.where(falling, self.peak, out)
        self.fall = np.where(falling, self.fall + 0.028, 0)
        out = np.where(falling, np.maximum(dropped, 0), out)
        self.previous = out
        out = self.memory = self.memory * SMOOTH + out
        # louder or quieter music fills the same height
        if out.max() > 1:
            self.sensitivity *= 0.98
            self.finding = False
            out = self.memory = np.minimum(out, 1)
        elif not silent:
            self.sensitivity *= 1.1 if self.finding else 1.001
        return bytes((out * 255).astype(np.uint8))
