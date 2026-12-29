#!/usr/bin/env python3
"""Write host/keyrics/boards.json, the keyboards `keyrics gui` knows, from QMK's own data.
    tools/boards.py ~/qmk_firmware            needs `pip install hjson`
    tools/boards.py --targets                 every firmware to build, one per line
Only add a board after ./build-firmware.sh works for it. Leave out names sold with several different chips inside
(RK61, GK61, K667...) unless the USB ID or the bootloader tells them apart: the wrong firmware can kill a keyboard."""
import json
import re
import sys
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "host/keyrics/boards.json"
ESC = "Unplug the keyboard. Hold Esc (the top left key) while you plug it back in, then let go after two seconds."
BUTTON = " If that does nothing, press the small button on the back of the circuit board instead."
SPACE = " If that does nothing, take off the space bar: there's a small button under it. "
GLORIOUS = ("Unplug the keyboard. With Glorious's own firmware, hold Space and B while you plug it back in. "
            "If it already runs QMK, hold Esc instead.")
ZSA = "Press the keyboard's small reset button with a paper clip. ZSA's app shows where it is on yours."
KEYCHRON = "https://www.keychron.com/pages/firmware"

# maker, the page with its own firmware, how to get into flashing mode, {name: folders in QMK}
MAKERS = [
    ("Keychron", KEYCHRON, ESC + SPACE.rstrip(), {
        **{f"Q{n}": [f"keychron/q{n}"] for n in (2, 3, 4, 5, 6, 7, 8, 9, 10, 12, 60, 65)},
        "Q1 (version 1)": ["keychron/q1v1"], "Q1 (version 2)": ["keychron/q1v2"],
        **{f"V{n}": [f"keychron/v{n}"] for n in (1, 2, 3, 4, 5, 6, 7, 8, 10)},
        "C1 Pro": ["keychron/c1_pro"], "C2 Pro": ["keychron/c2_pro"], "S1": ["keychron/s1"]}),
    ("Glorious", "https://www.gloriousgaming.com/pages/software", GLORIOUS, {
        "GMMK Pro": ["gmmk/pro"], "GMMK 2 65%": ["gmmk/gmmk2/p65"], "GMMK 2 96%": ["gmmk/gmmk2/p96"]}),
    ("MonsGeek", "https://www.monsgeek.com/download/", ESC, {"M1": ["monsgeek/m1"], "M3": ["monsgeek/m3"], "M5": ["monsgeek/m5"]}),
    ("Akko", "https://en.akkogear.com/download/", ESC, {"5087": ["akko/5087"], "5108": ["akko/5108"]}),
    ("Drop", None, ESC + " Or tap the button under the space bar twice, quickly.", {
        "ALT v2": ["drop/alt/v2"], "CTRL v2": ["drop/ctrl/v2"], "SHIFT v2": ["drop/shift/v2"]}),
    ("Drop", None, ESC + " Or hold the button under the space bar.", {"Sense75": ["drop/sense75"]}),
    ("ZSA", "https://configure.zsa.io", ZSA, {
        "Moonlander": ["zsa/moonlander"], "Voyager": ["zsa/voyager"], "Planck EZ Glow": ["zsa/planck_ez/glow"]}),
    ("foostan", None, "Hold the boot button next to the cable socket on the half you want to flash, and plug that half in. Flash both halves.", {
        "Corne v4.0": ["crkbd/rev4_0/standard"], "Corne v4.1": ["crkbd/rev4_1/standard"]}),
    ("Keebio", "https://docs.keeb.io", "Hold the top left key while you plug in that half, or hold the button on the back of its circuit board "
     "for a second. Flash both halves.", {"Iris rev. 8": ["keebio/iris/rev8"], "Iris CE": ["keebio/iris_ce/rev1"]}),
    ("splitkb.com", "https://docs.splitkb.com", "Tap the reset button above the USB socket twice. Flash both halves.", {
        "Halcyon Kyria": ["splitkb/halcyon/kyria/rev4"]}),
    ("DZTECH", None, ESC + BUTTON, {"DZ60RGB": ["dztech/dz60rgb"], "DZ65RGB": ["dztech/dz65rgb"]}),
    ("KBDfans", None, ESC + BUTTON, {"KBD67 MKII RGB": ["kbdfans/kbd67/mkiirgb"], "Odin RGB": ["kbdfans/odin/rgb"]}),
    ("NovelKeys", None, ESC + BUTTON, {"NK65": ["novelkeys/nk65"], "NK87": ["novelkeys/nk87"]}),
    ("IDOBAO", None, ESC + BUTTON, {"ID67": ["idobao/id67"], "ID75 v2": ["idobao/id75/v2"], "ID80 v3": ["idobao/id80/v3/ansi"], "ID87 v2": ["idobao/id87/v2"]}),
    ("MelGeek", None, ESC + BUTTON, {"Mojo75": ["melgeek/mojo75/rev1"]}),
    ("System76", None, ESC, {"Launch": ["system76/launch_1"]}),
]
WORDS = {"ansi": "ANSI (wide, flat Enter)", "iso": "ISO (tall Enter)", "jis": "JIS (Japanese)", "encoder": "with a knob"}
SKIP = set((Path(__file__).parent / "does-not-build.txt").read_text().split())


def label(path):
    out = []
    for part in re.split("[/_]", path):
        if part in WORDS:
            out.append(WORDS[part])
        elif m := re.fullmatch(r"(?:rev|v)(\d+)", part):
            out.append("version " + m[1])
        elif part.isdigit() and out:
            out[-1] += "." + part
    return ", ".join(out)


def data(root, folder):
    import hjson
    info, path = {}, root
    for part in folder.relative_to(root).parts:
        path = path / part
        for name in ("info.json", "keyboard.json"):
            if (path / name).exists():
                new = hjson.loads((path / name).read_text())
                usb = {**info.get("usb", {}), **new.get("usb", {})}
                info.update(new)
                info["usb"] = usb
    return info


def main():
    if sys.argv[1] == "--targets":
        print(*(v["target"] for b in json.loads(OUT.read_text()) for v in b["versions"]), sep="\n")
        return
    root = Path(sys.argv[1]).expanduser() / "keyboards"
    boards = []
    for maker, stock, enter, models in MAKERS:
        for name, folders in models.items():
            versions = []
            for f in folders:
                for k in sorted((root / f).rglob("keyboard.json")):
                    target = str(k.parent.relative_to(root))
                    info = data(root, k.parent)
                    if target in SKIP or "rgb_matrix" not in info or info["bootloader"] == "lufa-ms":  # steps not checked yet
                        continue
                    usb = info["usb"]
                    versions.append({"target": target, "usb": f"{usb['vid'][2:]}:{usb['pid'][2:]}".lower(), "boot": info["bootloader"],
                                     "chip": info["processor"], "label": label(target.removeprefix(f)),
                                     "file": target.replace("/", "_") + "_keyrics." + ("uf2" if info["bootloader"] in ("rp2040", "tinyuf2") else
                                                                                         "hex" if info["bootloader"] in ("atmel-dfu", "halfkay") else "bin")})
            if versions:
                boards.append({"name": f"{maker} {name}", "stock": stock, "enter": enter, "versions": versions})
    OUT.write_text("[\n" + ",\n".join(json.dumps(b) for b in boards) + "\n]\n")
    print(len(boards), "keyboards,", sum(len(b["versions"]) for b in boards), "versions")


main()
