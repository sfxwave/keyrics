<p align="center"><img src="assets/keyrics.gif" alt="keyrics: music bars moving across the keys of a keyboard, with sung words lighting up their letters" width="100%"></p>

**keyrics turns your keyboard into a music visualiser.** Bars move across your keys to whatever your
computer is playing, and big hits send ripples through them. If the song has lyrics, it can light up the words too.

It works on QMK keyboards with per-key RGB, with a small program on Linux or Windows.

- **Any music player.** Spotify, a browser tab, mpv: if your computer can see it playing, keyrics can.
- **Made to move.** Bass gets extra punch, constant background sound is ignored, and quiet songs fill the keys too.
- **Your board, your colours.** It fits itself to your rows and columns, and follows your keyboard's colour and brightness.
- **Lyrics if you want them.** The letters of each word light up as it's sung, over the bars or on their own.
  They come from [LRCLIB](https://lrclib.net). `keyrics set words 0` leaves just the bars.
- **It stays a keyboard.** Your keymap, VIA and other lighting effects still work.

<p align="center"><img src="assets/keycult-tkl.webp" alt="A real keyboard in the dark, with red, white, green and blue bars moving under its keys to the music" width="100%"><br>
<sub>On a real keyboard: <a href="https://github.com/Jubakuba">Jubakuba</a>'s aftermarket Keycult TKL, running keyrics from Windows.</sub></p>

## Try it now, without flashing anything

**Windows 10 or 11:** download [keyrics.exe](https://github.com/sfxwave/keyrics/releases/latest/download/keyrics.exe) and open it
to [set up your keyboard](#put-it-on-your-keyboard). Windows may warn about an unknown publisher, because the app isn't
signed: choose *More info*, then *Run anyway*. To try the preview below first, install
[Python](https://www.python.org/downloads/) 3.11 or newer instead, then in a terminal:

```sh
py -m pip install --user pipx
py -m pipx install https://github.com/sfxwave/keyrics/archive/refs/heads/main.zip
py -m pipx ensurepath        # then open a new terminal
```

**Linux:** install Python 3.11+, `pipx`, [cava](https://github.com/karlstav/cava) and `playerctl` with your package manager, then:

```sh
pipx install git+https://github.com/sfxwave/keyrics
```

Now play some music:

```sh
keyrics preview          # or: keyrics preview lyrics
```

That draws a keyboard in your terminal and plays along.

## Put it on your keyboard

Open the Windows app, or run:

```sh
keyrics gui
```

This opens a page in your browser that recognises your keyboard, saves your key layout, gives you the firmware, and
shows the steps for exactly that board. On Linux it can also flash most Keychron boards for you: it saves the old
firmware first, and stops if anything doesn't match. It knows 58 keyboards from Keychron, Glorious, MonsGeek, Akko, Drop, ZSA, NovelKeys and others.

> [!IMPORTANT]
> This replaces your keyboard's firmware. First save your layout to a file in VIA or Vial, and get your
> maker's original firmware and its instructions for entering the bootloader. That's your way back.

### Any other keyboard

You need one that [QMK supports](https://github.com/qmk/qmk_firmware/tree/master/keyboards), with per-key RGB.

1. Set up QMK once, following [its guide](https://docs.qmk.fm/newbs_getting_started). On Windows, use QMK MSYS for these steps.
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

Then turn it on in your keymap's `keymap.json`, the file next to your `keymap.c`. If there isn't one, make it with just this in it:

```json
{ "modules": ["sfxwave/keyrics"] }
```

If there is one already, add only the `"modules"` line to it.

Put `KR_BARS` and `KR_LYRC` in your keymap to switch from the keyboard itself.

## Use

| | |
|---|---|
| `keyrics gui` | set everything up, step by step |
| `keyrics on` / `keyrics on lyrics` | bars, or only the words |
| `keyrics off` | back to your keyboard's own lighting |
| `keyrics song` | does this song have timed lyrics? |
| `keyrics set` | every setting, such as `keyrics set offset_ms 200` if words come too early |
| `keyrics setup --remove` | stop it starting by itself |

Colour, brightness and fade speed follow your keyboard's normal RGB controls.

**No lyrics for a song?** Add them to [LRCLIB](https://lrclib.net) for everyone, or save your own as
`~/.local/share/keyrics/lyrics/Artist - Title.lrc`, or `%APPDATA%\keyrics\lyrics` on Windows.

## What has been tested

| | |
|---|---|
| Keychron Q2 (ANSI, knob), Linux | Bars, lyrics, typing and VIA all work |
| Aftermarket Keycult TKL, Windows | Bars keep up with the music, and carry on when you switch between speakers and headphones. Built and tested by [Jubakuba](https://github.com/Jubakuba) |
| Other keyboards | Everything in `keyrics gui` builds, but **only the two above have been tried for real**, so tell us about yours. |
| Lyrics on Windows | Nobody has told us how they do yet, so please report anything odd. |
| Flash button | New. Its checks are tested, but it has not flashed a real keyboard yet. |
| Not supported | Split keyboards light up only on the half with the cable. macOS. Wireless modes. |

If you try another board, please say how it went in an [issue](https://github.com/sfxwave/keyrics/issues).

## Privacy

The artist, title, album and length of songs you play go to lrclib.net to find lyrics, and results are kept in
`~/.cache/keyrics` (`%LOCALAPPDATA%\keyrics` on Windows). `keyrics set online 0` turns that off. Sound never leaves your computer.

## How it works

The computer sends 32-byte raw HID reports: 15 bar levels 60 times a second, and each word as it's sung. The keyboard
draws everything itself. The commands are in [`keyrics/keyrics.h`](keyrics/keyrics.h), which your own programs
can include to talk to the keyboard too. The picture above was drawn on a computer by the same effect code that runs on the keyboard.

GPL-2.0-or-later, like QMK.
