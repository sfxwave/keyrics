"""The keyboard drawn in the terminal, for trying keyrics without flashing anything."""
import colorsys
import shutil
import sys
import time

from .audio import BANDS
from .lyrics import keycodes

ROWS = [
    [("Esc", 1, 0x29), *[(c, 1, 0) for c in "1234567890-="], ("Bksp", 2, 0), ("Del", 1, 0)],
    [("Tab", 1.5, 0), *[(c, 1, 0) for c in "QWERTYUIOP[]"], ("\\", 1.5, 0), ("PgUp", 1, 0)],
    [("Caps", 1.75, 0), *[(c, 1, 0) for c in "ASDFGHJKL;'"], ("Enter", 2.25, 0), ("PgDn", 1, 0)],
    [("Shift", 2.25, 0), *[(c, 1, 0) for c in "ZXCVBNM,./"], ("Shift", 1.75, 0), ("\u2191", 1, 0), ("End", 1, 0)],
    [("Ctrl", 1.25, 0), ("Win", 1.25, 0), ("Alt", 1.25, 0), ("", 6.25, 0), ("Alt", 1, 0), ("Fn", 1, 0), ("Ctrl", 1, 0),
     ("\u2190", 1, 0), ("\u2193", 1, 0), ("\u2192", 1, 0)],
]


class Preview:
    """Stands in for Keyboard."""
    name = "preview"
    CELL = 5  # terminal columns for a 1u key

    def __init__(self, mode=1):
        self.mode = mode
        self.levels = [0] * BANDS
        self.shown = [0.0] * BANDS
        self.glow = {}
        self.letters, self.word_at, self.word_s, self.count = [], 0, 0, 0
        self.settings = {}
        self.at = self.drawn = time.monotonic()
        sys.stdout.write("\x1b[?1049h\x1b[?25l")

    def close(self):
        sys.stdout.write("\x1b[?25h\x1b[?1049l")
        sys.stdout.flush()

    def status(self):
        return self.mode

    def look(self, settings):
        self.settings = settings

    def bars(self, levels):
        self.levels = levels

    def ripple(self, column, strength):
        pass

    def word(self, ms, codes):
        self.letters, self.word_at, self.word_s = codes, time.monotonic(), ms / 1000
        self.count += 1

    def forget_word(self):
        self.letters, self.glow = [], {}

    def draw(self, title=""):
        now = time.monotonic()
        if now - self.drawn < 1 / 30:
            return
        dt, self.drawn = now - self.drawn, now
        self.shown = [max(l, s - 760 * dt) for l, s in zip(self.levels, self.shown)]
        self.glow = {k: (g - dt / 0.8, hue) for k, (g, hue) in self.glow.items() if g > dt / 0.8}
        if now - self.word_at < self.word_s:
            step = min(0.07, self.word_s / max(1, len(self.letters)))
            for i, code in enumerate(self.letters):
                if now - self.word_at >= i * step:
                    self.glow[code] = (1.0, self.count % 5 * 14)
        size = shutil.get_terminal_size()
        out = ["\x1b[H\x1b[2K keyrics preview   ", title[:max(0, size.columns - 40)], "   (Ctrl+C to stop)\r\n\r\n"]
        for r, row in enumerate(ROWS):
            for line in range(2):
                x = 0.0
                out.append(" ")
                for label, width, _ in row:
                    start, end = round(x * self.CELL), round((x + width) * self.CELL)
                    codes = keycodes(label) if len(label) == 1 else []
                    colour = self.colour((x + width / 2) / 16, len(ROWS) - 1 - r, codes[0] if codes else None)
                    text = label if line == 0 else ""
                    ink = "0;0;0" if sum(colour) > 330 else "150;150;150"
                    out.append("\x1b[48;2;%d;%d;%dm\x1b[38;2;%sm%s\x1b[0m " % (*colour, ink, text.center(end - start - 1)))
                    x += width
                out.append("\x1b[K\r\n")
            out.append("\x1b[K\r\n")
        sys.stdout.write("".join(out) + "\x1b[J")
        sys.stdout.flush()

    def colour(self, x, row, code):
        base, column = 170, min(BANDS - 1, int(x * BANDS))
        glow, hue = self.glow.get(code, (0, 0))
        if self.mode == 2:
            return rgb(base + hue, 1 - 0.27 * glow, 0.08 + 0.92 * glow)
        fill = max(0.0, min(1.0, self.shown[column] / 255 * len(ROWS) - row))
        fill = 1 - (1 - fill) ** 2
        bar = rgb(base + column * self.settings.get("spread", 6) + row * 14, 1, 0.07 + 0.93 * fill)
        if not self.settings.get("words", 1) or not glow:
            return bar
        word = rgb(base + self.settings.get("words_colour", 60) + hue / 2, 0.47 * (1 - 0.35 * glow), 1)
        return tuple(int(b + (w - b) * glow) for b, w in zip(bar, word))


def rgb(hue, saturation, value):
    return tuple(int(v * 255) for v in colorsys.hsv_to_rgb(hue % 256 / 256, saturation, value))
