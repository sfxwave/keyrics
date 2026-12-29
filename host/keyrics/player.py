"""Follow whatever is playing (through playerctl, or the media controls on Windows) and know which word is being sung."""
import bisect
import subprocess
import threading
import time

from . import WINDOWS, lyrics

FIELDS = ("playerName", "status", "position", "artist", "title", "album", "mpris:length")
FORMAT = "\t".join("{{%s}}" % f for f in FIELDS)


def playing():
    """The player to follow, one that is playing if there is one. -> dict or None"""
    try:
        out = subprocess.run(["playerctl", "-a", "metadata", "--format", FORMAT], capture_output=True, text=True, timeout=2).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    players = []
    for line in out.splitlines():
        parts = line.split("\t")
        if len(parts) != len(FIELDS) or not parts[4]:
            continue
        p = dict(zip(("name", "status", "position", "artist", "title", "album", "length"), parts))
        try:
            p["position"], p["length"] = int(p["position"] or 0) / 1e6, int(p["length"] or 0) / 1e6
        except ValueError:
            continue
        players.append(p)
    return max(players, key=lambda p: p["status"] == "Playing", default=None)


if WINDOWS:
    from .windows import playing  # noqa: F811


class Singer:
    """Watches the player in the background. word() says what to light up now."""

    def __init__(self, settings, log=lambda *a: None):
        self.settings, self.log = settings, log
        self.lock = threading.Lock()
        self.song = None
        self.words, self.starts = [], []
        self.retry = 0.0
        self.is_playing = False
        self.position = self.at = 0.0
        self.jumped = False
        self.last = None
        self.stopped = threading.Event()
        threading.Thread(target=self._watch, daemon=True).start()

    def close(self):
        self.stopped.set()

    def _now(self):
        return self.position + (time.monotonic() - self.at if self.is_playing else 0)

    def _watch(self):
        while not self.stopped.is_set():
            p = playing()
            self.update(p)
            self.stopped.wait(0.4)

    def update(self, p):
        song = (p["artist"], p["title"], p["album"], p["length"]) if p else None
        now = time.monotonic()
        with self.lock:
            changed = song != self.song
            if changed:
                self.song, self.words, self.starts, self.jumped = song, [], [], True
            if p:
                is_playing = p["status"] == "Playing"
                off = p["position"] - self._now()
                if changed or is_playing != self.is_playing or abs(off) > 0.35:
                    self.jumped = True
                    self.position = p["position"]
                else:
                    self.position = self._now() + off * 0.15  # players report late: drift towards them
                self.at, self.is_playing = now, is_playing
            else:
                self.is_playing = False
        if song and (changed or self.retry and now > self.retry):
            words = lyrics.find(*song, online=bool(self.settings()["online"]))
            self.retry = 0 if words is not None else time.monotonic() + 20
            with self.lock:
                self.words = words or []
                self.starts = [w[0] for w in self.words]
            self.log(f"{song[0]} - {song[1]}: " + ("can't reach lrclib.net, trying again soon" if words is None else f"{len(words)} words"))

    def word(self):
        """-> ("clear", 0, "") after a jump, ("word", ms left, text) when a new word starts, else None"""
        with self.lock:
            if self.jumped:
                self.jumped, self.last = False, None
                return "clear", 0, ""
            if not self.is_playing or not self.words:
                return None
            t = self._now() - self.settings()["offset_ms"] / 1000
            i = bisect.bisect_right(self.starts, t) - 1
            if i < 0 or i == self.last:
                return None
            self.last = i
            _, end, text = self.words[i]
            return ("word", (end - t) * 1000 + 60, text) if t < end else None
