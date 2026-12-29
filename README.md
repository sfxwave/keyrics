<p align="center"><img src="assets/keyrics.gif" alt="keyrics: a keyboard whose keys show music bars, and light up the letters of each sung word" width="100%"></p>

**keyrics turns your keyboard into the stage.** Bars jump to whatever your computer
is playing, and the letters of every word light up on their keys as it's sung.

It works on QMK keyboards with per-key RGB, with a small program on Linux.

- **Any music player.** Spotify, a browser tab, mpv: if Linux can see it playing, keyrics can.
- **Lyrics find themselves.** They come from [LRCLIB](https://lrclib.net), word by word where it has them.
- **Your board, your layout.** Rows, columns and letters are read from your own keyboard and keymap.
- **It stays a keyboard.** Your keymap, VIA and other lighting effects still work.

## Try it now, without flashing anything

You need Linux, Python 3.11+, [cava](https://github.com/karlstav/cava) and `playerctl`. Your package manager has the last two.

```sh
pipx install git+https://github.com/sfxwave/keyrics
keyrics preview          # or: keyrics preview lyrics
```

That draws a keyboard in your terminal and plays along with your music.

## Put it on your keyboard

You need a keyboard that [QMK supports](https://github.com/qmk/qmk_firmware/tree/master/keyboards), with per-key RGB.

> [!IMPORTANT]
> This replaces your keyboard's firmware. First save your layout to a file in VIA or Vial, and get your
> maker's original firmware and its instructions for entering the bootloader. That's your way back.

1. Set up QMK once, following [its guide](https://docs.qmk.fm/newbs_getting_started).
2. Build the firmware. `qmk list-keyboards` shows the name of yours:

   ```sh
   git clone https://github.com/sfxwave/keyrics && cd keyrics
   ./build-firmware.sh keychron/q2/ansi_encoder
   ```

   It starts from your board's default keymap. Add the name of your own keymap at the end to use that instead.
   It only builds: the last line it prints is the command that flashes.
3. Flash it, then let keyrics check everything and start by itself from now on:

   ```sh
   keyrics setup
   keyrics on             # or: keyrics on lyrics
   ```

**Already have your own QMK userspace?** Add this repository as a module instead:

```sh
git submodule add https://github.com/sfxwave/keyrics modules/sfxwave
```

```json
{ "modules": ["sfxwave/keyrics"] }
```

Put `KR_BARS` and `KR_LYRC` in your keymap to switch from the keyboard itself.

## Use

| | |
|---|---|
| `keyrics on` / `keyrics on lyrics` | bars, or only the words |
| `keyrics off` | back to your keyboard's own lighting |
| `keyrics song` | does this song have timed lyrics? |
| `keyrics set` | every setting, such as `keyrics set offset_ms 200` if words come too early |
| `keyrics setup --remove` | stop it starting by itself |

Colour, brightness and fade speed follow your keyboard's normal RGB controls.

**No lyrics for a song?** Add them to [LRCLIB](https://lrclib.net) for everyone, or save your own as
`~/.local/share/keyrics/lyrics/Artist - Title.lrc`.

## What has been tested

| | |
|---|---|
| Runs on a real keyboard | An earlier version of this firmware, on a Keychron Q2. **This module version has not been flashed to a keyboard yet.** |
| Builds | Keychron Q2 and Q3, GMMK Pro, Corne (crkbd rev4.1), Iris rev8 |
| Not supported | Split keyboards light up only on the half with the cable. Windows and macOS. Wireless modes. |

If you try another board, please say how it went in an [issue](https://github.com/sfxwave/keyrics/issues).

## Privacy

The artist, title, album and length of songs you play go to lrclib.net to find lyrics, and results are kept in
`~/.cache/keyrics`. `keyrics set online 0` turns that off. Sound never leaves your computer.

## How it works

The computer sends 32-byte raw HID reports: 15 bar levels 60 times a second, and each word as it's sung. The keyboard
draws everything itself. The commands are listed in [`keyrics/keyrics.c`](keyrics/keyrics.c), so other programs can
use them too. The picture above was drawn on a computer by the same effect code that runs on the keyboard.

GPL-2.0-or-later, like QMK.
