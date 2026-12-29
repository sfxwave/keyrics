"""keyrics: your keyboard as a music visualiser."""
import argparse
import shutil
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

from . import APP, WINDOWS, __version__, lyrics, settings
from .audio import Cava, Hits, Shaper
from .keyboard import MODES, Keyboard, candidates
from .player import Singer, playing

if WINDOWS:
    from . import windows
    from .windows import Loopback as Cava  # noqa: F811

RULES = "/etc/udev/rules.d/70-keyrics.rules"
UNIT = Path.home() / ".config/systemd/user/keyrics.service"


def log(*a):
    print(*a, flush=True)


class Show:
    """Feeds one keyboard, or the preview, until it goes away or we are stopped."""

    def __init__(self, kb, quiet=False, asked_to_stop=lambda: False):
        self.kb, self.asked_to_stop = kb, asked_to_stop
        self.log = (lambda *a: None) if quiet else log
        self.mode = 0
        self.cava = self.singer = None
        self.read_settings()

    def read_settings(self):
        self.stamp = settings.changed_at()
        self.settings = settings.load()
        self.shape, self.hits = Shaper(self.settings), Hits(self.settings["ripple_rate"])
        self.kb.look(self.settings)

    def switch(self, mode):
        """Run only what this mode needs: nothing at all while the keyboard shows something else."""
        self.mode = mode
        self.log("showing", MODES[mode])
        self.stop()
        if mode == 1:
            self.cava = Cava()
        if mode:
            self.singer = Singer(lambda: self.settings, self.log)

    def stop(self):
        if self.cava:
            self.cava.close()
        if self.singer:
            self.singer.close()
        self.cava = self.singer = None

    def run(self):
        checked = 0.0
        try:
            while True:
                now = time.monotonic()
                if now - checked > 1:
                    checked = now
                    if self.asked_to_stop():
                        return
                    if settings.changed_at() != self.stamp:
                        self.read_settings()
                    mode = self.kb.status()
                    if mode is not None and mode != self.mode:
                        self.switch(mode)
                self.step()
        finally:
            self.stop()

    def step(self):
        if self.cava:
            try:
                frame = self.cava.read()
            except EOFError:
                self.log("cava stopped, starting it again")
                self.cava.close()
                time.sleep(1)
                self.cava = Cava()
                return
            if frame:
                self.kb.bars(self.shape(frame))
                hit = self.hits(frame)
                if hit and self.settings["ripples"]:
                    self.kb.ripple(*hit)
        else:
            time.sleep(0.01 if self.mode else 0.25)
        if self.singer and (self.mode == 2 or self.settings["words"]):
            event = self.singer.word()
            if event:
                kind, ms, text = event
                if kind == "clear":
                    self.kb.forget_word()
                elif codes := lyrics.keycodes(text):
                    self.kb.word(ms, codes)
        if hasattr(self.kb, "draw"):
            song = self.singer.song if self.singer else None
            self.kb.draw(f"{song[0]} - {song[1]}" if song else "play some music")


def missing(*names):
    return [] if WINDOWS else [n for n in names if not shutil.which(n)]  # on Windows pip brings everything


def cmd_run(args):
    need("cava", "playerctl")
    asked_to_stop = windows.OnlyOne().asked_to_stop if WINDOWS else lambda: False
    told = None
    while not asked_to_stop():
        try:
            kb = Keyboard.find()
            state = "no keyboard with keyrics found, still looking"
        except PermissionError:
            kb, state = None, "found a keyboard but can't open it: run `keyrics setup`"
        if not kb:
            if told != state:
                log(state)
                told = state
            time.sleep(3)
            continue
        log("connected to", kb.name)
        told = None
        try:
            Show(kb, asked_to_stop=asked_to_stop).run()
        except OSError as e:
            log("keyboard gone:", e)
        finally:
            kb.close()
        time.sleep(1)


def need(*names):
    if lost := missing(*names):
        sys.exit(f"Please install {' and '.join(lost)} first, with your package manager.")


def cmd_preview(args):
    need("cava", "playerctl")
    from .preview import Preview
    view = Preview(2 if args.mode == "lyrics" else 1)
    try:
        Show(view, quiet=True).run()
    finally:
        view.close()


def connected():
    try:
        kb = Keyboard.find()
    except PermissionError:
        sys.exit("Found a keyboard but can't open it. Run: keyrics setup")
    return kb or sys.exit("No keyboard with keyrics firmware found. Try `keyrics preview` to see it without one.")


def cmd_on(args):
    connected().show(2 if args.mode == "lyrics" else 1)


def cmd_off(args):
    connected().show(0)


def cmd_status(args):
    kb = connected()
    print(f"{kb.name}: {MODES[kb.status()]} (firmware version {kb.version})")


def cmd_song(args):
    need("playerctl")
    p = playing() or sys.exit("Nothing is playing.")
    print(f"{p['artist']} - {p['title']}")
    words = lyrics.find(p["artist"], p["title"], p["album"], p["length"], bool(settings.load()["online"]))
    if words is None:
        sys.exit("Couldn't reach lrclib.net.")
    print(f"{len(words)} timed words" if words else "No timed lyrics for this song. You can add them at https://lrclib.net")


def cmd_set(args):
    if args.name and args.name not in settings.SETTINGS:
        sys.exit(f"No setting called {args.name}. `keyrics set` lists them.")
    if args.value is not None:
        try:
            settings.save(args.name, args.value)
        except ValueError:
            sys.exit(f"{args.value} isn't a number.")
    values = settings.load()
    for name, (default, low, high, what) in settings.SETTINGS.items():
        if args.name in (None, name):
            print(f"{name:13} {values[name]:<6} {what} ({low} to {high}, normally {default})")


def allow(boards):
    """The command that lets this user open these keyboards."""
    rules = "\n".join(sorted({'KERNEL=="hidraw*", ATTRS{idVendor}=="%s", ATTRS{idProduct}=="%s", TAG+="uaccess"' % tuple(i.split(":"))
                              for _, _, i in boards}))
    return f"sudo tee {RULES} <<'EOF'\n{rules}\nEOF\nsudo udevadm control --reload && sudo udevadm trigger"


def cmd_gui(args):
    from .gui import serve
    serve(not args.no_browser)


def cmd_setup(args):
    if args.remove and WINDOWS:
        windows.forget_login()
        print("keyrics no longer starts by itself.")
        return
    if args.remove:
        subprocess.run(["systemctl", "--user", "disable", "--now", UNIT.name], stderr=subprocess.DEVNULL)
        UNIT.unlink(missing_ok=True)
        print("keyrics no longer starts by itself.")
        if Path(RULES).exists():
            print(f"To take back its access to the keyboard: sudo rm {RULES}")
        return
    need("cava", "playerctl")
    boards = candidates()
    if not boards:
        sys.exit("No QMK keyboard with raw HID found. Is it plugged in, by cable, with keyrics firmware on it?")
    try:
        kb = Keyboard.find()
    except PermissionError:
        sys.exit("Your user may not talk to the keyboard yet. Run this once, then `keyrics setup` again:\n\n" + allow(boards))
    if not kb:
        names = ", ".join(sorted({name for _, name, _ in boards}))
        sys.exit(f"Found {names}, but without keyrics in the firmware. See the README for how to build it.")
    print("Found", kb.name)
    kb.close()
    if WINDOWS:
        windows.start_at_login()
        print("keyrics is running and starts when you log in. Now try: keyrics on")
        return
    program = shutil.which("keyrics")
    command = f'"{program}"' if program else f'"{sys.executable}" -m keyrics'
    UNIT.parent.mkdir(parents=True, exist_ok=True)
    UNIT.write_text(f"""[Unit]
Description=keyrics: music and lyrics on the keyboard

[Service]
ExecStart={command} run
Environment="PATH={':'.join(dict.fromkeys(str(Path(shutil.which(n)).parent) for n in ('cava', 'playerctl')))}:/usr/local/bin:/usr/bin:/bin"
Restart=on-failure
RestartSec=5

[Install]
WantedBy=default.target
""")
    subprocess.run(["systemctl", "--user", "daemon-reload"], check=True)
    subprocess.run(["systemctl", "--user", "enable", UNIT.name], check=True)
    subprocess.run(["systemctl", "--user", "restart", UNIT.name], check=True)
    print("keyrics is running and starts when you log in. Now try: keyrics on")


def main(argv=None):
    parser = argparse.ArgumentParser(prog="keyrics", description="Your keyboard as a music visualiser.")
    parser.add_argument("--version", action="version", version=__version__)
    sub = parser.add_subparsers(dest="command", required=True, metavar="command")

    def add(name, run, help_):
        p = sub.add_parser(name, help=help_, description=help_)
        p.set_defaults(run=run)
        return p

    for name, run, help_ in (("preview", cmd_preview, "show the keyboard in this terminal, no special firmware needed"),
                             ("on", cmd_on, "light the keyboard up")):
        add(name, run, help_).add_argument("mode", nargs="?", choices=("bars", "lyrics"), default="bars")
    add("off", cmd_off, "back to the keyboard's own lighting")
    add("status", cmd_status, "what the keyboard is showing")
    add("song", cmd_song, "check that the playing song has timed lyrics")
    p = add("set", cmd_set, "show or change the settings")
    p.add_argument("name", nargs="?")
    p.add_argument("value", nargs="?")
    add("setup", cmd_setup, "check everything and start keyrics at login").add_argument("--remove", action="store_true", help="undo it")
    add("gui", cmd_gui, "set everything up in your browser, step by step").add_argument("--no-browser", action="store_true", help="only print the link")
    add("run", cmd_run, "feed the keyboard (setup does this for you)")
    if argv is None and APP and len(sys.argv) == 1:
        argv = ["gui"]  # opened with a double click
    args = parser.parse_args(argv)
    if threading.current_thread() is threading.main_thread():
        if WINDOWS:
            windows.console()
        signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    try:
        args.run(args)
    except KeyboardInterrupt:
        pass
