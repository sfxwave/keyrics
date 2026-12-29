"""Settings: ~/.config/keyrics/config.json, or %APPDATA%\\keyrics\\config.json on Windows, read again whenever it changes."""
import json
import os
from pathlib import Path

from . import WINDOWS

PATH = Path(os.environ.get("APPDATA" if WINDOWS else "XDG_CONFIG_HOME") or Path.home() / ".config") / "keyrics" / "config.json"

# name: (default, lowest, highest, what it does)
SETTINGS = {
    "gain": (1.15, 0.2, 3.0, "taller bars"),
    "gamma": (0.8, 0.3, 2.0, "below 1 lifts quiet sounds"),
    "steady": (100, 0, 100, "how much constant background sound is ignored, in %"),
    "bass": (1.6, 1.0, 3.0, "extra bass"),
    "spread": (6, 0, 40, "colour change from one column to the next"),
    "white": (0, 0, 255, "how far loud bars turn white"),
    "floor": (0, 0, 255, "glow behind the bars"),
    "ripples": (1, 0, 1, "rings on the biggest hits"),
    "ripple_rate": (0.4, 0.05, 4.0, "about how many rings a second at most"),
    "words": (1, 0, 1, "show sung words over the bars as well"),
    "words_colour": (60, 0, 255, "colour of those words, as a shift from the bars"),
    "offset_ms": (0, -5000, 5000, "above 0 shows words later"),
    "online": (1, 0, 1, "look lyrics up on lrclib.net"),
}


def load():
    values = {k: v[0] for k, v in SETTINGS.items()}
    try:
        saved = json.loads(PATH.read_text())
        values.update({k: clean(k, v) for k, v in saved.items() if k in SETTINGS})
    except (OSError, ValueError, TypeError, AttributeError):
        pass
    return values


def clean(name, value):
    default, low, high, _ = SETTINGS[name]
    value = max(low, min(high, float(value)))
    return value if isinstance(default, float) else round(value)


def save(name, value):
    try:
        saved = json.loads(PATH.read_text())
    except (OSError, ValueError):
        saved = {}
    saved[name] = clean(name, value)
    PATH.parent.mkdir(parents=True, exist_ok=True)
    temp = PATH.with_suffix(".tmp")
    temp.write_text(json.dumps(saved, indent=2) + "\n")
    temp.replace(PATH)


def changed_at():
    try:
        return PATH.stat().st_mtime
    except OSError:
        return 0
