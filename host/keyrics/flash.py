"""The Flash button. Only for the chip in most Keychron boards, on Linux, with dfu-util.
The old firmware is read off the keyboard first: that is the way back, and proof that this is the right keyboard."""
import hashlib
import shutil
import subprocess
import time
import urllib.request
from pathlib import Path

from . import WINDOWS, __version__, settings

FOLDER = settings.PATH.parent / "firmware"
RELEASE = f"https://github.com/sfxwave/keyrics/releases/download/v{__version__}/"
CHIP, SIZE, START = "STM32L432", 128 * 1024, "0x08000000"
BOOTLOADER = "0483:df11"


class Refused(Exception):
    """Something to tell the user."""


def possible(version):
    return not WINDOWS and version["chip"] == CHIP and version["boot"] == "stm32-dfu" and bool(shutil.which("dfu-util"))


def fetch(name):
    with urllib.request.urlopen(RELEASE + name, timeout=30) as r:
        return r.read(2 * SIZE)


def is_for(firmware, version):
    """A firmware contains the USB ID it shows, vendor and product, low byte first."""
    vendor, product = (bytes.fromhex(x)[::-1] for x in version["usb"].split(":"))
    return vendor + product in firmware


def download(version):
    try:
        sums = dict(reversed(line.split(maxsplit=1)) for line in fetch("SHA256SUMS").decode().splitlines())
        firmware = fetch(version["file"])
    except (OSError, ValueError) as e:
        raise Refused(f"Couldn't download the firmware, so nothing was changed. ({e})") from e
    if hashlib.sha256(firmware).hexdigest() != sums.get(version["file"]):
        raise Refused("The download was damaged, so nothing was changed. Please try again.")
    if len(firmware) > SIZE or not is_for(firmware, version):
        raise Refused("The download isn't for this keyboard, so nothing was changed. Please tell us about it.")
    FOLDER.mkdir(parents=True, exist_ok=True)
    path = FOLDER / version["file"]
    path.write_bytes(firmware)
    return path


def waiting():
    """How many devices are in this chip's flashing mode."""
    count = 0
    for d in Path("/sys/bus/usb/devices").glob("*/idVendor"):
        try:
            count += f"{d.read_text().strip()}:{(d.parent / 'idProduct').read_text().strip()}" == BOOTLOADER
        except OSError:
            pass
    return count


def dfu(*args, ask=False):
    command = ["dfu-util", "-a", "0", "-d", BOOTLOADER, *args]
    if ask:  # the desktop asks for the password, we never see it
        command = ["pkexec", shutil.which("dfu-util"), *command[1:]]
    r = subprocess.run(command, capture_output=True, text=True, errors="replace", stdin=subprocess.DEVNULL)
    return r.stdout + r.stderr


def flash(version):
    """-> where the old firmware was saved"""
    if not possible(version):
        raise Refused("The Flash button doesn't know this keyboard. Please use the steps below it.")
    if waiting() != 1:
        raise Refused("Put the keyboard in flashing mode first." if not waiting() else
                      "More than one device is in flashing mode. Unplug the others first.")
    new = download(version)
    old = FOLDER / f"{version['target'].replace('/', '_')}_original_{time.strftime('%Y%m%d-%H%M%S')}.bin"
    read, ask = ("-s", f"{START}:{SIZE}", "-U", str(old)), False
    said = dfu(*read)
    if "Cannot open DFU device" in said and shutil.which("pkexec"):
        old.unlink(missing_ok=True)
        ask = True
        said = dfu(*read, ask=True)
    if not old.is_file() or old.stat().st_size != SIZE:
        raise Refused("Couldn't read the old firmware, so nothing was changed.\n\n" + said[-300:].strip())
    if not is_for(old.read_bytes(), version):
        raise Refused("What's on this keyboard isn't firmware for the version you chose, so nothing was changed. "
                      "Check the version in step 1. If an earlier flash was cut short, use the command below instead.")
    said = dfu("-s", f"{START}:leave", "-D", str(new), ask=ask)
    if "File downloaded successfully" not in said:
        raise Refused("Flashing didn't finish. Leave the keyboard plugged in and press Flash again.\n"
                      f"The old firmware is safe in {old}\n\n" + said[-300:].strip())
    return old
