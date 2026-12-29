"""Save the keyboard's own key layout before flashing, and put it back afterwards, over VIA's protocol."""
import json
import time

from . import settings
from .keyboard import Port, candidates

FOLDER = settings.PATH.parent / "layouts"


class Refused(Exception):
    """Something to tell the user."""


class Via:
    def __init__(self, path):
        self.port = Port(path)

    def ask(self, *data):
        """Other programs share this connection, so wait for the reply that repeats our question."""
        self.port.write(bytes([0, *data]).ljust(33, b"\0"))
        end = time.monotonic() + 1
        repeated = 1 if data[0] in (0x01, 0x11) else 4
        while time.monotonic() < end:
            reply = self.port.read(0.2)
            if reply[:repeated] == bytes(data[:repeated]).ljust(repeated, b"\0"):
                return reply
        raise Refused("The keyboard didn't answer. Its firmware may not support VIA.")

    def version(self):
        reply = self.ask(0x01)
        return reply[1] << 8 | reply[2]

    def keys(self, count):
        out = b""
        while len(out) < count * 2:
            size = min(28, count * 2 - len(out))
            out += self.ask(0x12, len(out) >> 8, len(out) & 255, size)[4:4 + size]
        return [out[i] << 8 | out[i + 1] for i in range(0, len(out), 2)]


def same_meaning(code, old, new):
    """Does this key number mean the same in both firmwares? QMK renumbered some over the years."""
    if old == new and code < 0x7E00:
        return True  # from 0x7E00 on, every maker has keys of its own
    basic = code & 0xFF <= 0xBE or 0xE0 <= code & 0xFF <= 0xE7
    if code < 0x2000 or 0x4000 <= code < 0x5000:  # plain keys, with Shift and so on, and layer when held
        return basic
    return min(old, new) >= 0x0C and code < 0x7000


def connect(usb):
    for path, _, found in candidates():
        if found == usb:
            return Via(path)
    raise Refused("Plug the keyboard in with its cable first.")


def shape(version):
    return version["rows"], version["cols"], version["knobs"]


def saved(version):
    """The newest backup of this keyboard, or None."""
    return max(FOLDER.glob(version["usb"].replace(":", "-") + "_*.json"), default=None)


def save(version):
    rows, cols, knobs = shape(version)
    via = connect(version["usb"])
    try:
        protocol, layers = via.version(), via.ask(0x11)[1]
        if protocol < 9 or not 0 < layers <= 32:
            raise Refused("This keyboard's firmware is too old for that. Save your layout in VIA instead.")
        data = {"target": version["target"], "protocol": protocol, "layers": layers, "keys": via.keys(layers * rows * cols)}
        data["knobs"] = [] if protocol < 10 else [[layer, knob, turn, int.from_bytes(via.ask(0x14, layer, knob, turn)[4:6], "big")]
                                                  for layer in range(layers) for knob in range(knobs) for turn in (0, 1)]
    finally:
        via.port.close()
    if len(set(data["keys"])) < 10:
        raise Refused("The layout came back empty. Save it in VIA instead.")
    FOLDER.mkdir(parents=True, exist_ok=True)
    path = FOLDER / f"{version['usb'].replace(':', '-')}_{time.strftime('%Y%m%d-%H%M%S')}.json"
    path.write_text(json.dumps(data))
    return path


def restore(version):
    """-> how many keys were left as the new firmware has them"""
    rows, cols, _ = shape(version)
    path = saved(version)
    if not path:
        raise Refused("There is no saved layout for this keyboard.")
    old = json.loads(path.read_text())
    if len(old["keys"]) != old["layers"] * rows * cols or old["target"] != version["target"]:
        raise Refused("The saved layout is from another version of this keyboard.")
    via = connect(version["usb"])
    try:
        protocol, layers = via.version(), min(old["layers"], via.ask(0x11)[1])
        now, wanted, left = via.keys(layers * rows * cols), {}, 0
        for i, code in enumerate(old["keys"][:layers * rows * cols]):
            if code != now[i]:
                if same_meaning(code, old["protocol"], protocol):
                    wanted[i] = code
                else:
                    left += 1
        for i, code in wanted.items():
            via.ask(0x05, i // (rows * cols), i // cols % rows, i % cols, code >> 8, code & 255)
        for layer, knob, turn, code in old["knobs"]:
            if layer < layers and same_meaning(code, old["protocol"], protocol):
                via.ask(0x15, layer, knob, turn, code >> 8, code & 255)
        now = via.keys(layers * rows * cols)
    finally:
        via.port.close()
    if any(now[i] != code for i, code in wanted.items()):
        raise Refused("Some keys didn't take the change. Please try again.")
    return left
