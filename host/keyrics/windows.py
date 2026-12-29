"""The Windows side: the sound that is playing, the song, the keyboard and starting at login."""
import ctypes
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import winreg
from datetime import datetime, timezone
from pathlib import Path

from . import APP

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
HOME = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "Programs" / "keyrics" / "keyrics.exe"  # where the app lives
STOP_EVENT = "Local\\keyrics-stop"


class Loopback:
    """Hears what the default speakers play. Same interface as audio.Cava."""

    def __init__(self):
        self.new = threading.Condition()
        self.frame = None
        self.stopped = False
        self.thread = threading.Thread(target=self._listen, daemon=True)
        self.thread.start()

    def _listen(self):
        import warnings

        import soundcard

        from .spectrum import HOP, RATE, Spectrum
        warnings.filterwarnings("ignore", category=soundcard.SoundcardRuntimeWarning)
        spectrum = Spectrum()
        while not self.stopped:
            try:
                speaker = soundcard.default_speaker().id
                source = soundcard.get_microphone(speaker, include_loopback=True)
                with source.recorder(samplerate=RATE, channels=1, blocksize=HOP) as recorder:
                    checked = time.monotonic()
                    while not self.stopped:
                        levels = spectrum(recorder.record(HOP)[:, 0])
                        with self.new:
                            self.frame = levels
                            self.new.notify()
                        if time.monotonic() - checked > 2:
                            checked = time.monotonic()
                            if soundcard.default_speaker().id != speaker:
                                break  # headphones plugged in, for example
            except Exception:  # no speakers, or they were just unplugged
                time.sleep(1)

    def read(self, wait=0.25):
        with self.new:
            if self.frame is None:
                self.new.wait(wait)
            frame, self.frame = self.frame, None
        return frame

    def close(self):
        self.stopped = True
        self.thread.join(2)


_manager = None


def playing():
    """The song Windows shows in its media controls. -> dict or None"""
    global _manager
    from winrt.windows.media.control import GlobalSystemMediaTransportControlsSessionManager as Manager
    try:
        _manager = _manager or Manager.request_async().get()
        current = _manager.get_current_session()
        sessions = ([current] if current else []) + list(_manager.get_sessions())
    except OSError:
        _manager = None
        return None
    players = []
    for s in sessions:
        try:
            players.append(describe(s.source_app_user_model_id, s.get_playback_info(), s.get_timeline_properties(),
                                    s.try_get_media_properties_async().get()))
        except OSError:  # the player closed meanwhile
            continue
    players = [p for p in players if p and p["title"]]
    return max(players, key=lambda p: p["status"] == "Playing", default=None)


def describe(app, info, timeline, song, now=None):
    if not (info and timeline and song):
        return None
    is_playing = info.playback_status == 4
    length = (timeline.end_time - timeline.start_time).total_seconds()
    position = (timeline.position - timeline.start_time).total_seconds()
    if is_playing and timeline.last_updated_time.year > 2000:
        # players report the position only now and then, with the time they did
        since = ((now or datetime.now(timezone.utc)) - timeline.last_updated_time).total_seconds()
        position += max(0, since) * (info.playback_rate or 1)
    if length > 0:
        position = min(position, length)
    artist, album = song.artist, song.album_title
    if not album and " \u2014 " in artist:  # Apple Music puts both in one
        artist, album = artist.split(" \u2014 ", 1)
    return dict(name=app, status="Playing" if is_playing else "Paused", position=position, length=max(0, length),
                artist=artist, title=song.title, album=album)


def candidates():
    import hid
    return [(d["path"], d["product_string"] or "keyboard", "%04x:%04x" % (d["vendor_id"], d["product_id"]))
            for d in hid.enumerate() if (d["usage_page"], d["usage"]) == (0xFF60, 0x61)]


def usb_ids():
    """{"vendor:product"} of everything plugged in, keyboards in flashing mode too."""
    setup, size = ctypes.windll.cfgmgr32, ctypes.c_ulong()
    present = 0x100 | 0x1  # only what is there now, only the USB branch
    if setup.CM_Get_Device_ID_List_SizeW(ctypes.byref(size), "USB", present):
        return set()
    names = ctypes.create_unicode_buffer(size.value)
    if setup.CM_Get_Device_ID_ListW("USB", names, size, present):
        return set()
    found = re.findall(r"VID_([0-9A-F]{4})&PID_([0-9A-F]{4})", names[:], re.I)
    return {f"{vid}:{pid}".lower() for vid, pid in found}


class Port:
    """Same interface as keyboard.Port."""

    def __init__(self, path):
        import hid
        self.device = hid.device()
        self.device.open_path(path)
        self.device.set_nonblocking(1)

    def write(self, data):
        if self.device.write(data) < 0:
            raise OSError("the keyboard doesn't answer")

    def read(self, wait=0.0):
        try:
            return bytes(self.device.read(32, max(1, int(wait * 1000))) if wait else self.device.read(32))
        except ValueError as e:
            raise OSError(str(e)) from e

    def close(self):
        self.device.close()


def console():
    """Colours and all letters, in older consoles too."""
    kernel = ctypes.windll.kernel32
    kernel.GetStdHandle.restype = ctypes.c_void_p
    out, mode = ctypes.c_void_p(kernel.GetStdHandle(-11)), ctypes.c_ulong()
    if kernel.GetConsoleMode(out, ctypes.byref(mode)):
        kernel.SetConsoleMode(out, mode.value | 4)
    for stream in (sys.stdout, sys.stderr):
        if stream:
            getattr(stream, "reconfigure", dict)(encoding="utf-8", errors="replace")


def _kernel():
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateEventW.restype = kernel.OpenEventW.restype = ctypes.c_void_p
    kernel.CreateEventW.argtypes = ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_wchar_p
    kernel.OpenEventW.argtypes = ctypes.c_ulong, ctypes.c_int, ctypes.c_wchar_p
    kernel.SetEvent.argtypes = kernel.CloseHandle.argtypes = (ctypes.c_void_p,)
    kernel.WaitForSingleObject.argtypes = ctypes.c_void_p, ctypes.c_ulong
    return kernel


class OnlyOne:
    """Held by `keyrics run`: a second one won't start, and stop_running() can end it."""

    def __init__(self):
        self.kernel = _kernel()
        self.event = self.kernel.CreateEventW(None, True, False, STOP_EVENT)
        if ctypes.get_last_error() == 183:  # it exists already
            self.kernel.CloseHandle(self.event)
            sys.exit("keyrics is already running.")

    def asked_to_stop(self):
        return self.kernel.WaitForSingleObject(self.event, 0) == 0


def stop_running():
    """End a running `keyrics run`. -> False if it's still there after 10 s"""
    kernel = _kernel()
    for _ in range(100):
        event = kernel.OpenEventW(0x0002, False, STOP_EVENT)
        if not event:
            return True
        kernel.SetEvent(event)
        kernel.CloseHandle(event)
        time.sleep(0.1)
    return False


def start_at_login():
    if not stop_running():
        sys.exit("An older keyrics is still running. Sign out and in again, then try once more.")
    if APP:
        command = [str(HOME), "run"]
        if Path(sys.executable).resolve() != HOME.resolve():  # so it still starts when the download is deleted
            HOME.parent.mkdir(parents=True, exist_ok=True)
            for _ in range(20):
                try:
                    shutil.copyfile(sys.executable, HOME)
                    break
                except PermissionError:  # the one that just stopped is still closing
                    time.sleep(0.25)
            else:
                sys.exit("Couldn't replace the older keyrics. Sign out and in again, then try once more.")
    else:
        quiet = Path(sys.executable).with_name("pythonw.exe")  # Python without a console window
        command = [str(quiet if quiet.exists() else sys.executable), "-m", "keyrics", "run"]
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
        winreg.SetValueEx(key, "keyrics", 0, winreg.REG_SZ, subprocess.list2cmdline(command))
    # the app unpacks itself afresh instead of borrowing files from this one, which may close first
    subprocess.Popen(command, env={**os.environ, "PYINSTALLER_RESET_ENVIRONMENT": "1"}, creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP,
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def forget_login():
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
            winreg.DeleteValue(key, "keyrics")
    except FileNotFoundError:
        pass
    stop_running()
