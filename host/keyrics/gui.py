"""`keyrics gui`: a page in your browser that knows your keyboard and walks you through the setup.
It is served to this computer only, and flashes nothing until you press Flash."""
import contextlib
import io
import json
import secrets
import shutil
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import APP, WINDOWS, __version__, flash, layout
from .keyboard import MODES, Keyboard, candidates

HERE = Path(__file__).parent
BOARDS = json.loads((HERE / "boards.json").read_text("utf-8"))
# keyboards in flashing mode show up under the ID of their chip instead of their own
BOOTLOADERS = {"0483:df11": "stm32-dfu", "342d:dfa0": "wb32-dfu", "03eb:2ff4": "atmel-dfu", "03eb:2045": "lufa-ms",
               "2e8a:0003": "rp2040", "16c0:0478": "halfkay", "3297:0791": "custom"}
BUSY = threading.Lock()  # one thing at a time
ACTIONS = {"start": ["setup"], "bars": ["on"], "lyrics": ["on", "lyrics"], "off": ["off"], "song": ["song"]}


def usb_ids():
    """{"vendor:product"} of everything plugged in."""
    if WINDOWS:
        from .windows import usb_ids
        return usb_ids()
    ids = set()
    for d in Path("/sys/bus/usb/devices").glob("*/idVendor"):
        try:
            ids.add(f"{d.read_text().strip()}:{(d.parent / 'idProduct').read_text().strip()}")
        except OSError:
            pass
    return ids


def plugged_in(ids):
    """-> [(board number, [version numbers with that USB ID])]"""
    found = [(i, [j for j, v in enumerate(b["versions"]) if v["usb"] in ids]) for i, b in enumerate(BOARDS)]
    return [f for f in found if f[1]]


def state():
    ids = usb_ids()
    out = {"found": plugged_in(ids), "saved": [v["target"] for b in BOARDS for v in b["versions"] if v["usb"] in ids and layout.saved(v)],
           "boot": sorted({BOOTLOADERS[i] for i in ids if i in BOOTLOADERS}), "ready": None,
           "missing": [] if WINDOWS else [n for n in ("cava", "playerctl") if not shutil.which(n)]}
    try:
        kb = Keyboard.find()
        if kb:
            try:
                out["ready"] = {"name": kb.name, "mode": MODES[kb.status() or 0]}
            finally:
                kb.close()
    except PermissionError:
        out["locked"] = True
    except OSError:
        pass
    return out


def act(name):
    """Do what `keyrics <name>` does. -> what it says"""
    from .cli import main
    said, ok = io.StringIO(), True
    with BUSY, contextlib.redirect_stdout(said):
        try:
            main(ACTIONS[name])
        except SystemExit as e:
            ok = not e.code
            if isinstance(e.code, str):
                print(e.code)
        except Exception as e:
            ok = False
            print("That didn't work:", e)
    return {"ok": ok, "text": said.getvalue().strip()}


def keyboard_job(name, target):
    """Save or restore the layout of this version of a keyboard, or flash it."""
    version = next((v for b in BOARDS for v in b["versions"] if v["target"] == target), None)
    if not version:
        return {"ok": False, "text": "Choose your keyboard and version first."}
    try:
        with BUSY:
            if name == "save":
                return {"ok": True, "text": f"Saved to {layout.save(version)}"}
            if name == "flash":
                old = flash.flash(version)
                return {"ok": True, "text": f"Done. The keyboard comes back by itself in a moment.\nIts old firmware is saved in {old}"}
            left = layout.restore(version)
        return {"ok": True, "text": "Your layout is back." + (
            f" {left} special keys, such as lighting or the maker's own, stayed as the new firmware has them. You can set those in VIA." if left else "")}
    except (layout.Refused, flash.Refused) as e:
        return {"ok": False, "text": str(e)}
    except PermissionError:
        from .cli import allow
        mine = [c for c in candidates() if c[2] == version["usb"]]
        return {"ok": False, "text": "Your user may not talk to the keyboard yet. Run this in a terminal, then try again:\n\n" + allow(mine)}
    except (OSError, ValueError, KeyError) as e:
        return {"ok": False, "text": f"That didn't work: {e}"}


class Page(BaseHTTPRequestHandler):
    def do_GET(self):
        if not self.allowed():
            return
        if self.path.startswith("/state"):
            self.answer(state())
        elif self.path.startswith("/?"):
            facts = {"boards": BOARDS, "windows": WINDOWS, "version": __version__, "key": self.server.key,
                     "flashable": [v["target"] for b in BOARDS for v in b["versions"] if flash.possible(v)]}
            page = (HERE / "gui.html").read_text("utf-8").replace("/*FACTS*/null", json.dumps(facts).replace("<", "\\u003c"))
            self.send(200, "text/html; charset=utf-8", page.encode())
        else:
            self.send(404, "text/plain", b"")

    def do_POST(self):
        if not self.allowed():
            return
        name = self.path.partition("?")[0].removeprefix("/do/")
        if name in ("save", "restore", "flash"):
            size = min(200, int(self.headers.get("Content-Length") or 0))
            return self.answer(keyboard_job(name, self.rfile.read(size).decode("utf-8", "replace")))
        if name not in ACTIONS:
            return self.send(404, "text/plain", b"")
        self.answer(act(name))

    def allowed(self):
        """Other websites and other users of this computer don't know the key."""
        ok = (secrets.compare_digest(self.path.partition("?")[2].encode(), self.server.key.encode())
              and self.headers.get("Host") == f"127.0.0.1:{self.server.server_port}")
        if not ok:
            self.send(403, "text/plain", b"Please use the link that keyrics gui printed.")
        self.server.seen = time.monotonic()
        return ok

    def answer(self, data):
        self.send(200, "application/json", json.dumps(data).encode())

    def send(self, code, kind, body):
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


def serve(open_browser=True):
    server = ThreadingHTTPServer(("127.0.0.1", 0), Page)
    server.daemon_threads = True
    server.key, server.seen = secrets.token_urlsafe(16), time.monotonic()
    link = f"http://127.0.0.1:{server.server_port}/?{server.key}"
    print(f"keyrics setup is open in your browser. If it isn't, go to:\n{link}\n\nPress Ctrl+C here when you're done.", flush=True)
    if open_browser:
        threading.Thread(target=webbrowser.open, args=(link,), daemon=True).start()
    if APP:  # there's no terminal to close, so stop once the page has been gone for a while
        threading.Thread(target=server.serve_forever, daemon=True).start()
        while time.monotonic() - server.seen < 300:
            time.sleep(5)
    else:
        server.serve_forever()
