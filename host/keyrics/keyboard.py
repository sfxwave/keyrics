"""Find a keyboard running keyrics and talk to it over raw HID (the protocol is in keyrics/keyrics.c)."""
import os
import select
import time
from pathlib import Path

CMD = 0xF0
MODES = {0: "off", 1: "bars", 2: "lyrics"}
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
        found.append((f"/dev/{h.name}", info.get("HID_NAME", "keyboard"), f"{vendor[-4:]}:{product[-4:]}".lower()))
    return found


class Keyboard:
    def __init__(self, path, name=""):
        self.path, self.name = path, name
        self.fd = os.open(path, os.O_RDWR | os.O_NONBLOCK)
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
        os.close(self.fd)

    def send(self, *data):
        os.write(self.fd, bytes([0, *data]).ljust(33, b"\0"))

    def ask(self, *data):
        """Send a command that gets a reply. -> the mode the keyboard is in, or None."""
        while select.select([self.fd], [], [], 0)[0]:
            os.read(self.fd, 32)
        self.send(CMD, *data)
        end = time.monotonic() + 0.4
        while time.monotonic() < end:
            if not select.select([self.fd], [], [], 0.1)[0]:
                continue
            reply = os.read(self.fd, 32)
            if len(reply) >= 4 and reply[0] == CMD and reply[1] == data[0]:
                self.version = reply[3]
                return reply[2] if reply[2] in MODES else 0
            if reply and reply[0] == 0xFF:  # VIA: unknown command, so no keyrics here
                return None
        return None

    def status(self):
        return self.ask(0x02)

    def show(self, mode):
        return self.ask(0x03, mode) if mode else self.ask(0x04)

    def bars(self, levels):
        # One empty frame is enough: after 1.5 s without news the keyboard plays its own idle wave.
        silent = not any(levels)
        if not (silent and self.silent):
            self.send(CMD, 0x01, *levels)
        self.silent = silent

    def word(self, ms, keycodes):
        keycodes = list(keycodes)[:24]
        ms = max(1, min(65535, int(ms)))
        self.send(CMD, 0x05, ms >> 8, ms & 255, len(keycodes), *keycodes)

    def forget_word(self):
        self.send(CMD, 0x06)

    def ripple(self, column, strength):
        self.send(CMD, 0x11, byte(column * 16), byte(strength), 0, 8, 36)

    def look(self, s):
        self.send(CMD, 0x10, byte(s["white"]), byte(s["floor"]), 1, byte(s["spread"]))
        self.send(CMD, 0x12, byte(s["words"]), byte(s["words_colour"]), 120)
