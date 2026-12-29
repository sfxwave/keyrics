"""Bar levels from cava (https://github.com/karlstav/cava), shaped so they move with the music."""
import os
import select
import subprocess
import tempfile
from collections import deque

BANDS = 15
FPS = 60
CONFIG = f"""[general]
bars = {BANDS}
framerate = {FPS}
autosens = 1
lower_cutoff_freq = 40
higher_cutoff_freq = 12000
[output]
method = raw
raw_target = /dev/stdout
data_format = binary
bit_format = 8bit
channels = mono
mono_option = average
[smoothing]
noise_reduction = 55
"""


class Cava:
    def __init__(self):
        with tempfile.NamedTemporaryFile("w", suffix=".conf", prefix="keyrics-", delete=False) as f:
            f.write(CONFIG)
        self.config = f.name
        self.buffer = b""
        self.process = subprocess.Popen(["cava", "-p", self.config], stdin=subprocess.DEVNULL,
                                        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, bufsize=0)

    def read(self, wait=0.25):
        """The newest frame, None if there is none yet. Raises EOFError when cava has stopped."""
        fd = self.process.stdout.fileno()
        if select.select([fd], [], [], wait)[0]:
            data = os.read(fd, 4096)
            if not data:
                raise EOFError("cava stopped")
            self.buffer += data
        whole = len(self.buffer) // BANDS * BANDS
        if not whole:
            return None
        frame, self.buffer = self.buffer[whole - BANDS:whole], self.buffer[whole:]
        return frame

    def close(self):
        self.process.terminate()
        try:
            self.process.wait(2)
        except subprocess.TimeoutExpired:
            self.process.kill()
            self.process.wait()
        self.process.stdout.close()
        try:
            os.unlink(self.config)
        except OSError:
            pass


class Shaper:
    """cava's levels -> the bars: constant background sound removed, bass lifted, gain and gamma."""
    # bass keeps its full level, because a held bass note is part of the beat
    STEADY_SHARE = [0, 0, 0, 0.35, 0.7] + [1.0] * (BANDS - 5)

    def __init__(self, s):
        self.steady = s["steady"] / 100
        self.bass = [1 + (s["bass"] - 1) * w for w in (1.0, 0.6, 0.25)] + [1.0] * (BANDS - 3)
        self.curve = [min(255, round((i / 255) ** s["gamma"] * 255 * s["gain"])) for i in range(256)]
        self.base = None

    def __call__(self, frame):
        if self.base is None:
            self.base = [float(v) for v in frame]
        out = []
        for i, v in enumerate(frame):
            self.base[i] += (v - self.base[i]) * (0.3 if v < self.base[i] else 0.03)
            cut = self.base[i] * self.steady * self.STEADY_SHARE[i]
            v = 0 if v <= cut else (v - cut) * 255 / (255 - cut)
            out.append(self.curve[min(255, int(v * self.bass[i] + 0.5))])
        out[0] = out[1] = max(out[:2])  # the left column is mostly wide keys: make the bass two wide
        return out


class Hits:
    """Finds the biggest hits: a jump in level well above the last 1.5 s and among the top few of the last 10 s."""

    def __init__(self, rate):
        self.rate = rate
        self.recent = deque(maxlen=int(FPS * 1.5))
        self.peaks = deque()
        self.previous = None
        self.frame = self.wait = 0

    def __call__(self, frame):
        """-> (column, strength 0-255) or None"""
        self.frame += 1
        previous, self.previous = self.previous, frame
        if previous is None:
            return None
        rises = [max(0, a - b) for a, b in zip(frame, previous)]
        jump, limit = sum(rises), None
        if len(self.recent) > FPS // 2:
            middle = sorted(self.recent)[len(self.recent) // 2]
            wobble = sorted(abs(x - middle) for x in self.recent)[len(self.recent) // 2]
            limit = middle + 2.2 * max(wobble, 8) + 25
        self.recent.append(jump)
        self.wait -= 1
        if limit is None or jump <= limit or self.wait > 0:
            return None
        self.wait = int(FPS * 0.14)
        while self.peaks and self.frame - self.peaks[0][0] > 10 * FPS:
            self.peaks.popleft()
        self.peaks.append((self.frame, jump))
        seconds = (self.frame - self.peaks[0][0]) / FPS + 1
        allowed = max(1, round(self.rate * seconds))
        if sum(j > jump for _, j in self.peaks) >= allowed:
            return None
        self.wait = int(FPS * 0.3)
        weights = [r * r for r in rises]
        column = sum(i * w for i, w in enumerate(weights)) / sum(weights)
        return column, 140 + 115 * min(1, (jump - limit) / (limit + 1) + 0.35)
