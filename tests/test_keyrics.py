import ctypes
import hashlib
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "host"))
from keyrics import WINDOWS, flash, gui, keyboard, layout, lyrics, protocol, settings  # noqa: E402
from keyrics.audio import BANDS, Hits, Shaper  # noqa: E402
from keyrics.player import Singer  # noqa: E402

DEFAULTS = {k: v[0] for k, v in settings.SETTINGS.items()}


class Firmware(unittest.TestCase):
    """The effect code that runs on the keyboard, compiled for this computer."""

    @classmethod
    def setUpClass(cls):
        lib = os.path.join(tempfile.mkdtemp(), "fw.so")
        subprocess.run([shutil.which("cc") or "gcc", "-std=gnu11", "-Wall", "-Werror", "-shared", "-fPIC", "-o", lib, str(HERE / "firmware.c")], check=True)
        cls.fw = ctypes.CDLL(lib)
        cls.fw.draw.restype = ctypes.POINTER(ctypes.c_uint8 * 384)

    def board(self, points):
        self.fw.board(bytes(v for p in points for v in p), len(points))
        self.n = len(points)

    def lit(self, lyrics_mode=0, step=16):
        out = self.fw.draw(lyrics_mode, step).contents
        return [max(out[3 * i:3 * i + 3]) for i in range(self.n)]

    def test_q2(self):
        self.board(json.loads((HERE / "q2-leds.json").read_text()))
        self.fw.look(0, 6)
        self.fw.levels(bytes([255] * BANDS))
        self.assertEqual(min(self.lit()), 255)  # full bars reach every key
        self.assertEqual(self.fw.rows(), 5)     # though some keys sit a little lower than their row
        self.assertEqual([self.fw.row_of(i) for i in (0, 15, 30, 44, 56, 57, 66)], [4, 3, 2, 1, 1, 0, 0])
        for _ in range(60):
            self.fw.levels(bytes(BANDS))
            now = self.lit()
        self.assertEqual(max(now), 0)           # and silence clears them all

    def test_other_shapes(self):
        for n_rows in (4, 6):
            points = [(x * 14, y * 64 // (n_rows - 1)) for y in range(n_rows) for x in range(16)]
            self.board(points)
            self.fw.levels(bytes([128] * BANDS))
            lit = self.lit()
            self.assertEqual(self.fw.rows(), n_rows)
            half = n_rows // 2
            self.assertFalse(any(lit[:(half - 1) * 16]))
            self.assertTrue(all(lit[-half * 16:]))

    def test_word_lights_its_letters_in_order_then_fades(self):
        self.board(json.loads((HERE / "q2-leds.json").read_text()))
        self.lit(1)
        self.fw.word(bytes([20, 21, 255]), 3, 400)  # 255: a letter this keyboard doesn't have
        first = self.lit(1)
        self.assertEqual((first[20], first[21] < 60), (255, True))
        self.assertEqual(self.lit(1, 100)[21], 255)
        self.lit(1, 400)
        self.assertLess(max(self.lit(1, 1500)), 60)


class Protocol(unittest.TestCase):
    def test_header_and_host_agree(self):
        header = (HERE.parent / "keyrics/keyrics.h").read_text("utf-8")
        numbers = {n: int(v, 0) for n, v in re.findall(r"^(?:#define|   ) *(KR_\w+) *=? *(\w+)", header, re.M)}
        self.assertEqual({n[7:]: v for n, v in numbers.items() if n.startswith("KR_CMD_")}, {c.name: c.value for c in protocol.Cmd})
        self.assertEqual({n[8:]: v for n, v in numbers.items() if n.startswith("KR_SHOW_")}, {m.name: m.value for m in protocol.Mode})
        self.assertEqual((numbers["KR_COMMAND"], numbers["KR_REPORT_SIZE"], numbers["KR_BANDS"]), (protocol.COMMAND, protocol.REPORT_SIZE, BANDS))


class Lyrics(unittest.TestCase):
    def test_line_timing_is_shared_out(self):
        words = lyrics.parse_lrc("[ar:x]\n[00:10.00]one three\n[00:12.00]\n[00:20.5]end", 22)
        self.assertEqual([w[2] for w in words], ["one", "three", "end"])
        self.assertEqual(words[0][0], 10)
        self.assertAlmostEqual(words[1][1], 11.2)
        self.assertLess(words[0][1] - words[0][0], words[1][1] - words[1][0])

    def test_word_timing_is_kept(self):
        words = lyrics.parse_lrc("[00:01.00]<00:01.00>key <00:01.50>board<00:02.25>")
        self.assertEqual(words, [(1.0, 1.5, "key"), (1.5, 2.1, "board")])

    def test_lyricsfile(self):
        text = ("version: '1.0'\nmetadata:\n  title: a\nlines:\n- text: say it\n  start_ms: 1000\n  end_ms: 2000\n  words:\n"
                "  - text: 'say '\n    start_ms: 1000\n  - text: \"it's\"\n    start_ms: 1400\n    end_ms: 1900\n"
                "- text: no words here\n  start_ms: 3000\n  end_ms: 4000\n")
        self.assertEqual(lyrics.parse_lyricsfile(text), [(1.0, 1.4, "say"), (1.4, 1.9, "it's")])

    def test_keycodes(self):
        self.assertEqual(lyrics.keycodes("Az\u00e9 10!"), [0x04, 0x1D, 0x08, 0x1E, 0x27])

    def test_offline_is_not_remembered_as_no_lyrics(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(lyrics, "CACHE", Path(d) / "c"), mock.patch.object(lyrics, "OWN", Path(d)):
            with mock.patch.object(lyrics, "look_up", side_effect=OSError):
                self.assertIsNone(lyrics.find("a", "b"))
            with mock.patch.object(lyrics, "look_up", return_value={"syncedLyrics": "[00:01.00]hi"}) as ask:
                self.assertEqual(len(lyrics.find("a", "b")), 1)
                self.assertEqual(len(lyrics.find("a", "b")), 1)
                self.assertEqual(ask.call_count, 1)
            self.assertEqual(lyrics.find("x", "y", online=False), [])


class Host(unittest.TestCase):
    def test_constant_sound_fades_but_bass_stays(self):
        shape = Shaper(DEFAULTS)
        for _ in range(300):
            out = shape(bytes([120] * BANDS))
        self.assertGreater(out[0], 120)
        self.assertLess(max(out[5:]), 10)

    def test_only_big_hits_make_ripples(self):
        hits, found = Hits(0.4), []
        for i in range(1200):
            hit = hits(bytes([200 if i % 120 == 60 and b < 3 else 10 for b in range(BANDS)]))
            if hit:
                found.append(hit)
        self.assertTrue(1 <= len(found) <= 10, len(found))
        self.assertLess(found[0][0], 2)

    def test_singer_follows_seeks(self):
        with mock.patch("keyrics.player.playing", return_value=None), \
                mock.patch.object(lyrics, "find", return_value=[(1.0, 1.5, "one"), (5.0, 5.5, "two")]):
            singer = Singer(lambda: DEFAULTS)
            singer.close()
            time.sleep(0.05)
            song = dict(name="p", status="Playing", artist="a", title="t", album="", length=9.0)
            singer.update({**song, "position": 1.1})
            self.assertEqual(singer.word()[0], "clear")
            kind, ms, text = singer.word()
            self.assertEqual((kind, text), ("word", "one"))
            self.assertTrue(300 < ms < 500, ms)
            self.assertIsNone(singer.word())
            singer.update({**song, "position": 5.1})
            self.assertEqual(singer.word()[0], "clear")
            self.assertEqual(singer.word()[2], "two")
            singer.update({**song, "position": 5.2, "status": "Paused"})
            self.assertEqual(singer.word()[0], "clear")
            self.assertIsNone(singer.word())

    def test_reports_fit(self):
        sent = []
        kb = keyboard.Keyboard.__new__(keyboard.Keyboard)
        kb.port, kb.silent = mock.Mock(write=sent.append), False
        kb.word(99999, range(4, 40))
        kb.look(DEFAULTS)
        kb.ripple(14, 300)
        for _ in range(3):
            kb.bars([0] * BANDS)
        self.assertTrue(all(len(s) == 33 for s in sent))
        self.assertEqual(sent[0][1:6], bytes([0xF0, 5, 255, 255, 24]))
        self.assertEqual(len(sent), 5)  # silence is sent once, or the idle wave would never start


class FakeVia:
    """A keyboard with VIA. Another program's replies arrive in between, as they do for real."""
    def __init__(self, keys, protocol, shape):
        self.keys, self.protocol, (self.rows, self.cols) = list(keys), protocol, shape
        self.replies = []

    def write(self, report):
        d = bytearray(report[1:])
        self.replies.append(bytes([0xF0, 2]) + bytes(30))
        if d[0] == 0x01:
            d[1:3] = self.protocol.to_bytes(2, "big")
        elif d[0] == 0x11:
            d[1] = len(self.keys) // (self.rows * self.cols)
        elif d[0] == 0x12:
            raw, at = b"".join(k.to_bytes(2, "big") for k in self.keys), d[1] << 8 | d[2]
            d[4:4 + d[3]] = raw[at:at + d[3]]
        elif d[0] == 0x05:
            self.keys[(d[1] * self.rows + d[2]) * self.cols + d[3]] = d[4] << 8 | d[5]
        elif d[0] == 0x14:
            d[4:6] = (0x80 + d[3]).to_bytes(2, "big")
        self.replies.append(bytes(d))

    def read(self, wait=0):
        return self.replies.pop(0) if self.replies else b""

    def close(self):
        pass


class Layout(unittest.TestCase):
    def test_there_and_back(self):
        version = {"target": "t", "usb": "1234:5678", "rows": 5, "cols": 15, "knobs": 1}
        stock = [4 + i % 90 for i in range(150)]
        stock[3], stock[20], stock[149] = 0x7E02, 0x7828, 0x5221  # the maker's own key, a lighting key, a layer key
        old, new = FakeVia(stock, 0x0C, (5, 15)), FakeVia([0x2A] * 150, 0x0D, (5, 15))
        with tempfile.TemporaryDirectory() as d, mock.patch.object(layout, "FOLDER", Path(d) / "l"), \
                mock.patch.object(layout, "candidates", return_value=[("p", "n", "1234:5678")]), mock.patch.object(layout, "Port") as port:
            port.return_value = old
            layout.save(version)
            port.return_value = new
            self.assertEqual(layout.restore(version), 2)
            self.assertEqual([i for i in range(150) if new.keys[i] != stock[i]], [3, 20])
            with self.assertRaises(layout.Refused):
                layout.restore({**version, "target": "other"})
            port.return_value = FakeVia([0] * 150, 0x0D, (5, 15))
            with self.assertRaises(layout.Refused):
                layout.save(version)


class Flash(unittest.TestCase):
    """dfu-util is played by run() here. Nothing may be written unless every check passed."""
    VERSION = {"target": "a/b", "usb": "3434:0111", "chip": flash.CHIP, "boot": "stm32-dfu", "file": "a_b_keyrics.bin"}
    MARK = bytes.fromhex("34341101")

    def go(self, on_board=None, download=None, sums=None, devices=1, reads=True):
        download = download or b"new" + self.MARK
        sums = sums or hashlib.sha256(download).hexdigest() + "  a_b_keyrics.bin\n"
        written = []

        def dfu(*args, ask=False):
            if "-U" in args:
                if reads:
                    Path(args[-1]).write_bytes((on_board if on_board is not None else b"old" + self.MARK).ljust(flash.SIZE, b"\xff"))
                return ""
            written.append(Path(args[-1]).read_bytes())
            return "File downloaded successfully"
        with tempfile.TemporaryDirectory() as d, mock.patch.multiple(
                flash, FOLDER=Path(d), dfu=dfu, possible=lambda v: True, waiting=lambda: devices,
                fetch=lambda name: sums.encode() if name == "SHA256SUMS" else download):
            try:
                return flash.flash(self.VERSION).name.startswith("a_b_original_"), written
            except flash.Refused:
                return False, written

    def test_flashes_after_saving_the_old_one(self):
        self.assertEqual(self.go(), (True, [b"new" + self.MARK]))

    def test_refuses_and_writes_nothing(self):
        for name, trouble in {"another keyboard": {"on_board": b"other"}, "damaged download": {"sums": "0" * 64 + "  a_b_keyrics.bin\n"},
                              "wrong download": {"download": b"for another board"}, "not in the list": {"sums": "0" * 64 + "  x.bin\n"},
                              "two devices": {"devices": 2}, "none": {"devices": 0}, "can't read": {"reads": False}}.items():
            with self.subTest(name):
                self.assertEqual(self.go(**trouble), (False, []))

    def test_only_the_chip_we_know(self):
        with mock.patch.object(flash.shutil, "which", return_value="/usr/bin/dfu-util"):
            for b in gui.BOARDS:
                for v in b["versions"]:
                    self.assertEqual(flash.possible(v), not WINDOWS and v["chip"] == "STM32L432")


class Gui(unittest.TestCase):
    def test_boards(self):
        targets = [v["target"] for b in gui.BOARDS for v in b["versions"]]
        self.assertEqual(len(targets), len(set(targets)))
        self.assertGreaterEqual(len(gui.BOARDS), 50)
        for b in gui.BOARDS:
            self.assertTrue(b["enter"])
            for v in b["versions"]:
                self.assertRegex(v["usb"], "^[0-9a-f]{4}:[0-9a-f]{4}$")
                same = [w for w in b["versions"] if w["usb"] == v["usb"]]
                self.assertEqual(len({w["label"] for w in same}), len(same), f"{b['name']}: nobody could tell these apart")

    def test_page_remembers_the_keyboard_in_flashing_mode(self):
        w = gui.Watch()
        self.assertIsNone(w.look({}, True), "it was in flashing mode from the start")
        w.look({"a:1": "Desk", "b:2": "Mine"}, False)
        self.assertIsNone(w.look({"a:1": "Desk"}, False), "unplugged")
        self.assertEqual(w.look({"a:1": "Desk"}, True), ("b:2", "Mine"))
        self.assertEqual(w.look({}, True), ("b:2", "Mine"), "unplugging another one changes nothing")
        w.look({"c:3": "Third"}, False)
        self.assertEqual(w.look({}, True), ("c:3", "Third"), "the last one that went away")
        w.forget()
        self.assertIsNone(w.look({}, True))

    @unittest.skipIf(WINDOWS, "Linux only")
    def test_page_sees_other_programs_on_the_keyboard(self):
        with tempfile.NamedTemporaryFile() as f:
            code = "import sys,time; f=open(sys.argv[1]); print(1,flush=True); time.sleep(20)"
            script = Path(f.name + "_rival.py")
            script.write_text(code)
            p = subprocess.Popen([sys.executable, str(script), f.name], stdout=subprocess.PIPE)
            try:
                p.stdout.readline()
                self.assertEqual(gui.others(f.name), [script.name])
            finally:
                p.kill()
                p.communicate()
                script.unlink()
            self.assertEqual(gui.others(f.name), [])

    def test_lookalikes_are_all_offered(self):
        (board, versions), = gui.plugged_in({"320f:5044", "1234:5678"})
        self.assertEqual({gui.BOARDS[board]["versions"][v]["boot"] for v in versions}, {"stm32-dfu", "wb32-dfu"})


@unittest.skipUnless(importlib.util.find_spec("numpy"), "only Windows needs numpy")
class Sound(unittest.TestCase):
    def test_a_tone_lifts_its_own_bar(self):
        import numpy as np
        from keyrics.spectrum import HOP, RATE, Spectrum
        for hz, bar in ((60, 1), (1000, 8), (8000, 13)):
            hear, wave = Spectrum(), np.sin(2 * np.pi * hz * np.arange(RATE * 2) / RATE).astype(np.float32) * 0.3
            for i in range(0, len(wave), HOP):
                levels = hear(wave[i:i + HOP])
            self.assertEqual(levels.index(max(levels)), bar)
            for _ in range(120):
                levels = hear(np.zeros(HOP, np.float32))
            self.assertEqual(max(levels), 0)


@unittest.skipUnless(WINDOWS, "Windows only")
class Windows(unittest.TestCase):
    def test_song_position_moves_on_between_reports(self):
        from datetime import datetime, timedelta, timezone
        from types import SimpleNamespace as N
        from keyrics import windows
        now, s = datetime.now(timezone.utc), lambda n: timedelta(seconds=n)
        times = N(start_time=s(0), end_time=s(200), position=s(10), last_updated_time=now - s(5))
        song = N(artist="A \u2014 B", title="t", album_title="")
        p = windows.describe("app", N(playback_status=4, playback_rate=None), times, song, now)
        self.assertEqual((p["position"], p["artist"], p["album"]), (15, "A", "B"))
        self.assertEqual(windows.describe("app", N(playback_status=5, playback_rate=None), times, song, now)["position"], 10)

    def test_everything_loads(self):
        from keyrics import windows
        windows.playing()
        windows.candidates()
        self.assertTrue(windows.usb_ids() is not None)
        import soundcard  # noqa: F401

    def test_the_app_moves_in_and_starts(self):
        from keyrics import windows
        with tempfile.TemporaryDirectory() as d, mock.patch.object(windows, "APP", True), \
                mock.patch.object(windows, "HOME", Path(d) / "new" / "keyrics.exe"), mock.patch.object(windows, "RUN_KEY", r"Software\keyrics-test"), \
                mock.patch.object(windows.subprocess, "Popen") as start:
            windows.start_at_login()
            self.assertEqual((Path(d) / "new" / "keyrics.exe").stat().st_size, Path(sys.executable).stat().st_size)
            self.assertEqual(start.call_args.args[0], [str(windows.HOME), "run"])
            windows.forget_login()

    def test_only_one_runs(self):
        from keyrics import windows
        first = windows.OnlyOne()
        with self.assertRaises(SystemExit):
            windows.OnlyOne()
        first.kernel.CloseHandle(first.event)
        self.assertTrue(windows.stop_running())


if __name__ == "__main__":
    unittest.main()
