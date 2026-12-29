"""Find a keyboard running keyrics and talk to it over raw HID (the protocol is in keyrics/keyrics.h)."""
import os
import select
import time
from pathlib import Path

from . import WINDOWS
from .protocol import COMMAND, REPORT_SIZE, Cmd, Mode

MODES = {m.value: m.name.lower() for m in Mode}
RAW_HID = b"\x06\x60\xff\x09\x61"  # QMK's raw HID usage page and usage
OLDEST = 6  # first firmware version with everything used here


def byte(v):
    return max(0, min(255, int(v)))


def candidates():
    """[(device path, name, "vendor:product")] of every keyboard with QMK raw HID."""
    found = []
    for h in sorted(Path("/sys/class/hidraw").glob("hidraw*")):
        try:
            if not (h / "device/report_descriptor").read_bytes().startswith(RAW_HID):
                continue
            info = dict(l.split("=", 1) for l in (h / "device/uevent").read_text().splitlines() if "=" in l)
        except OSError:
            continue
        _, vendor, product = info.get("HID_ID", "0:0:0").split(":")
        name = " ".join(dict.fromkeys(info.get("HID_NAME", "keyboard").split()))  # "Keychron Keychron Q2"
        found.append((f"/dev/{h.name}", name, f"{vendor[-4:]}:{product[-4:]}".lower()))
    return found


class Port:
    """Raw HID reports to and from one keyboard. Raises OSError when it's gone."""

    def __init__(self, path):
        self.fd = os.open(path, os.O_RDWR | os.O_NONBLOCK)

    def write(self, data):
        os.write(self.fd, data)

    def read(self, wait=0.0):
        """The next report, or nothing if none came in time."""
        return os.read(self.fd, 32) if select.select([self.fd], [], [], wait)[0] else b""

    def close(self):
        os.close(self.fd)


if WINDOWS:
    from .windows import Port, candidates  # noqa: F811


class Keyboard:
    def __init__(self, path, name=""):
        self.path, self.name = path, name
        self.port = Port(path)
        self.silent = False
        self.version = 0

    @classmethod
    def find(cls):
        """The first keyboard that answers, or None. Raises PermissionError if one is there but closed to us."""
        denied = None
        for path, name, _ in candidates():
            try:
                kb = cls(path, name)
            except PermissionError as e:
                denied = e
                continue
            except OSError:
                continue
            try:
                if kb.status() is not None and kb.version >= OLDEST:
                    return kb
            except OSError:
                pass
            kb.close()
        if denied:
            raise denied
        return None

    def close(self):
        self.port.close()

    def send(self, *data):
        self.port.write(bytes([0, *data]).ljust(1 + REPORT_SIZE, b"\0"))

    def ask(self, *data):
        """Send a command that gets a reply. -> the mode the keyboard is in, or None."""
        while self.port.read():
            pass
        self.send(COMMAND, *data)
        end = time.monotonic() + 0.4
        while time.monotonic() < end:
            reply = self.port.read(0.1)
            if len(reply) >= 4 and reply[0] == COMMAND and reply[1] == data[0]:
                self.version = reply[3]
                return reply[2] if reply[2] in MODES else 0
            if reply and reply[0] == 0xFF:  # VIA: unknown command, so no keyrics here
                return None
        return None

    def status(self):
        return self.ask(Cmd.STATUS)

    def show(self, mode):
        return self.ask(Cmd.SHOW, mode) if mode else self.ask(Cmd.HIDE)

    def bars(self, levels):
        # One empty frame is enough: after 1.5 s without news the keyboard plays its own idle wave.
        silent = not any(levels)
        if not (silent and self.silent):
            self.send(COMMAND, Cmd.LEVELS, *levels)
        self.silent = silent

    def word(self, ms, keycodes):
        keycodes = list(keycodes)[:24]
        ms = max(1, min(65535, int(ms)))
        self.send(COMMAND, Cmd.WORD, ms >> 8, ms & 255, len(keycodes), *keycodes)

    def forget_word(self):
        self.send(COMMAND, Cmd.FORGET_WORD)

    def ripple(self, column, strength):
        self.send(COMMAND, Cmd.RIPPLE, byte(column * 16), byte(strength), 0, 8, 36)

    def look(self, s):
        self.send(COMMAND, Cmd.LOOK, byte(s["white"]), byte(s["floor"]), 1, byte(s["spread"]))
        self.send(COMMAND, Cmd.WORDS_OVER_BARS, byte(s["words"]), byte(s["words_colour"]), 120)
