"""Timed words for a song: your own .lrc files first, then lrclib.net, kept on disk."""
import hashlib
import json
import os
import re
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from . import WINDOWS, __version__

CACHE = Path(os.environ.get("LOCALAPPDATA" if WINDOWS else "XDG_CACHE_HOME") or Path.home() / ".cache") / "keyrics"
OWN = Path(os.environ.get("APPDATA" if WINDOWS else "XDG_DATA_HOME") or Path.home() / ".local/share") / "keyrics" / "lyrics"
API = "https://lrclib.net/api/"

LINE = re.compile(r"\[(\d+):(\d+(?:\.\d+)?)\]")
WORD = re.compile(r"<(\d+):(\d+(?:\.\d+)?)>")


def spread(start, end, words):
    """Line timing only: share the line out by word length, at most 0.6 s a word."""
    weights = [len(w) + 2 for w in words]
    length = min(max(end - start, 0.1 * len(words)), 0.6 * len(words))
    out = []
    for w, weight in zip(words, weights):
        step = length * weight / sum(weights)
        out.append((start, start + step, w))
        start += step
    return out


def parse_lrc(text, duration=0):
    """LRC, with or without <mm:ss.xx> word times -> [(start, end, word)] in seconds."""
    lines = []
    for raw in text.splitlines():
        stamps, rest = [], raw.strip()
        while (m := LINE.match(rest)):
            stamps.append(int(m[1]) * 60 + float(m[2]))
            rest = rest[m.end():].lstrip()
        lines += [(t, rest) for t in stamps]
    lines.sort(key=lambda l: l[0])
    out = []
    for i, (start, body) in enumerate(lines):
        end = lines[i + 1][0] if i + 1 < len(lines) else max(duration, start + 4)
        parts = WORD.split(body)
        if len(parts) == 1:
            out += spread(start, end, body.split()) if body.split() else []
            continue
        timed = [(start, parts[0])] if parts[0].strip() else []
        timed += [(int(parts[k]) * 60 + float(parts[k + 1]), parts[k + 2]) for k in range(1, len(parts), 3)]
        for k, (t, words) in enumerate(timed):
            if words.split():
                out += spread(t, timed[k + 1][0] if k + 1 < len(timed) else end, words.split())
    return sorted(out)


def parse_lyricsfile(text):
    """LRCLIB's word-timed format. Only the few YAML lines needed here are read."""
    out, line_end, word, in_words = [], 0, None, False
    starts = []
    for raw in text.splitlines():
        key, _, value = raw.strip().removeprefix("- ").partition(":")
        value = value.strip()
        if raw.startswith("- "):
            in_words, line_end = False, 0
        if key == "words" and not value:
            in_words = True
        elif key == "end_ms" and value.isdigit():
            if in_words and starts:
                starts[-1][1] = int(value)
            else:
                line_end = int(value)
        elif in_words and key == "text":
            word = unquote(value)
        elif in_words and key == "start_ms" and value.isdigit() and word:
            starts.append([int(value), line_end, word.strip()])
            word = None
    starts.sort(key=lambda w: w[0])
    for i, (start, end, text_) in enumerate(starts):
        following = starts[i + 1][0] if i + 1 < len(starts) else start + 600
        end = min(end or following, following)
        if text_:
            out.append((start / 1000, max(end, start + 80) / 1000, text_))
    return out


def unquote(v):
    if len(v) > 1 and v[0] == v[-1] == '"':
        try:
            return json.loads(v)
        except ValueError:
            return v[1:-1]
    return v[1:-1].replace("''", "'") if len(v) > 1 and v[0] == v[-1] == "'" else v


def words_from(record):
    """An LRCLIB record -> words. Empty for an instrumental or a song without timing."""
    return (parse_lyricsfile(record.get("lyricsfile") or "")
            or parse_lrc(record.get("syncedLyrics") or "", record.get("duration") or 0))


def fetch(path, **query):
    url = API + path + "?" + urllib.parse.urlencode(query)
    request = urllib.request.Request(url, headers={"User-Agent": f"keyrics/{__version__} (https://github.com/sfxwave/keyrics)"})
    with urllib.request.urlopen(request, timeout=10) as r:
        return json.load(r)


def look_up(artist, title, album, length):
    """Ask LRCLIB. -> its record, or {} if it doesn't know the song. Raises OSError when offline."""
    try:
        record = fetch("get", artist_name=artist, track_name=title, album_name=album, duration=round(length))
        if record.get("syncedLyrics") or record.get("lyricsfile") or record.get("instrumental"):
            return record
    except urllib.error.HTTPError as e:
        if e.code != 404:
            raise
    near = [r for r in fetch("search", artist_name=artist, track_name=title)
            if (r.get("syncedLyrics") or r.get("lyricsfile")) and (not length or abs((r.get("duration") or 0) - length) <= 3)]
    return near[0] if near else {}


def find(artist, title, album="", length=0, online=True):
    """-> words, or None if they couldn't be looked up now (offline)."""
    own = OWN / (re.sub(r'[<>:"/\\|?*]' if WINDOWS else "/", "_", f"{artist} - {title}") + ".lrc")
    if own.is_file():
        return parse_lrc(own.read_text("utf-8", errors="replace"), length)
    key = json.dumps([artist, title, album, round(length)]).lower()
    cached = CACHE / (hashlib.sha256(key.encode()).hexdigest()[:32] + ".json")
    try:
        return words_from(json.loads(cached.read_text()))
    except (OSError, ValueError):
        pass
    if not online or not title:
        return []
    try:
        record = look_up(artist, title, album, length)
    except (OSError, ValueError):
        return None
    CACHE.mkdir(parents=True, exist_ok=True)
    keep = {k: record.get(k) for k in ("syncedLyrics", "lyricsfile", "duration")}
    cached.write_text(json.dumps(keep))
    return words_from(keep)


def keycodes(word):
    """The keys of a word's letters and digits, as HID keycodes. Accents are dropped."""
    out = []
    for c in unicodedata.normalize("NFKD", word.replace("\u2019", "'")).lower():
        if "a" <= c <= "z":
            out.append(0x04 + ord(c) - ord("a"))
        elif "0" <= c <= "9":
            out.append(0x27 if c == "0" else 0x1E + ord(c) - ord("1"))
        elif c in "'-":
            out.append(0x34 if c == "'" else 0x2D)
    return out
