import ctypes
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "host"))
from keyrics import keyboard, lyrics, settings  # noqa: E402
from keyrics.audio import BANDS, Hits, Shaper  # noqa: E402
from keyrics.player import Singer  # noqa: E402

DEFAULTS = {k: v[0] for k, v in settings.SETTINGS.items()}


class Firmware(unittest.TestCase):
    """The effect code that runs on the keyboard, compiled for this computer."""

    @classmethod
    def setUpClass(cls):
        lib = os.path.join(tempfile.mkdtemp(), "fw.so")
        subprocess.run(["cc", "-std=gnu11", "-Wall", "-Werror", "-shared", "-fPIC", "-o", lib, str(HERE / "firmware.c")], check=True)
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
        kb.fd, kb.silent = 1, False
        with mock.patch("os.write", lambda fd, data: sent.append(data)):
            kb.word(99999, range(4, 40))
            kb.look(DEFAULTS)
            kb.ripple(14, 300)
            for _ in range(3):
                kb.bars([0] * BANDS)
        self.assertTrue(all(len(s) == 33 for s in sent))
        self.assertEqual(sent[0][1:6], bytes([0xF0, 5, 255, 255, 24]))
        self.assertEqual(len(sent), 5)  # silence is sent once, or the idle wave would never start


if __name__ == "__main__":
    unittest.main()
