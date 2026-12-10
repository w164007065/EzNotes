# PeekRead

**A borderless floating reader — turns your local EPUB / TXT into a quiet block of text on screen.**

Windows · single portable file · fully local, no network access

[简体中文](README.md) · **English**

![Screenshot](preview.png)

> Illustration: the text layer floats above your working window — no title bar, no taskbar entry, no focus stealing.

---

## Download: three steps (no computer skills needed)

**① Click to download** → [**PeekRead.exe**](../../raw/main/PeekRead.exe) (about 15 MB, a single file)

**② Double-click it**
- If Windows shows the blue "Windows protected your PC" dialog: click **More info** → **Run anyway**. Any self-compiled binary without a paid code-signing certificate triggers this; it is normal.
- Antivirus software may raise a false positive (a common issue with EXE packers). Choose "Allow" or add it to your trusted list.

**③ Look for the tray icon**
- It may be folded into the `^` overflow arrow. **Right-click** it → **Open book...** → select your EPUB / TXT file.
- No books yet? See [Works with Tomato-Novel-Downloader](#works-with-tomato-novel-downloader).
- To change font size, background colour or hotkeys, right-click the same icon — everything is in that menu.
- To quit: right-click the icon → **Exit**.

> No installation, no registry writes, no taskbar slot. To remove it completely, just delete `PeekRead.exe` (settings live in `peekread.json` in the same folder — delete that as well for a fresh state).

---

## Why "borderless floating"

Most reading tools open a new window or a new tab, which in essence **competes with what you are doing for screen space**. PeekRead takes a different approach: it is just a borderless block of text.

- **Doesn't get in the way of work**: no title bar, no border, no taskbar entry, no interrupted input focus. While writing documents, reading code or sharing your screen in a meeting, it can sit in a corner — glance at it when needed, and it is almost invisible when not.
- **Doesn't get in the way of your desktop**: four background modes by default (light / night / paper / transparent). In transparent mode only the text floats on your desktop. Window size, row count and font size can all be dragged by hand, so it fits into any spare area.
- **Doesn't interrupt**: no notifications, no forced always-on-top (can be turned off), no registry writes, no content ever uploaded.

It is not a tool for "hiding a novel" — it makes reading **a region that does not disturb your work**, which is the only way it stays useful in the long run.

## Features

- **EPUB / TXT**: EPUB supports embedded images (JPEG / PNG / WebP / first frame of GIF); TXT auto-detects UTF-8 / GBK and splits chapters on "第X章" (Chapter X) headings
- **Three-way drag resizing**: drag the left/right edges to change text width, the top/bottom edges to change row count, the bottom-right corner to scale font size proportionally — none of them moves your reading position
- **Progress is never lost**: stored as "character offset inside the chapter", so changing font size, width, row count, or closing and reopening always returns to the same line
- **Chinese line-breaking rules**: closing punctuation never starts a line and opening punctuation never ends one, so you never get "a line with a single punctuation mark"
- **Table of contents**: a scrolling list of 10 rows per screen, grouped and collapsible every 50 chapters — click a group header to expand/collapse
- **Fully keyboard-driven**: page turning, chapter switching, moving, scaling, background switching, locking and hiding are all rebindable hotkeys
- **Boss key**: hide/show instantly (default `` ` ``)
- **Library**: 5 books per screen, wheel to page, single click to open, long-press for multi-select batch pin/delete
- **Lightweight**: about 15 MB in one file, no runtime dependencies, a single JSON config
- **Chinese / English UI**: menus, library, chapter list and hints switch between Chinese and English with one click (book content itself is never translated)

## Interface language (中文 / English)

Right-click the tray icon → **Language** → choose **中文** or **English**. The choice is written to the config immediately (the `lang` field in `peekread.json`) and persists across restarts; any open library or chapter-list window closes and reopens in the new language.

Translation only applies to interface text (menus, buttons, counters, hints) and **never to book content or chapter titles** — those are the author's words and should stay as written. The default is Chinese on first run.

## Run from source / build your own EXE

If you want to modify the code or compile it yourself:

### Run from source

```bash
pip install -r requirements.txt
python peekread.py
```

### Build a single-file EXE

```bash
build_exe.bat
```

The output is `dist/PeekRead.exe`. Move it anywhere you like (if `peekread.ico` sits in the same folder it is used as the external icon, otherwise the built-in icon is used).

## Usage

### Default hotkeys

| Hotkey | Action |
|---|---|
| `` ` `` (the key below Esc) | Boss key: hide / show |
| `Ctrl+E` / `Ctrl+Q` | Next page / previous page |
| `Ctrl+PageDown` / `Ctrl+PageUp` | Next chapter / previous chapter |
| Mouse wheel | Turn page |
| `Ctrl+Alt+Arrow keys` | Move the window (tap for 3 px, hold to accelerate) |
| `Ctrl+Alt+Shift+↑` / `↓` | Increase / decrease font size |
| `Ctrl+Alt+=` / `Ctrl+Alt+-` | Increase / decrease row count |
| `Ctrl+Alt+L` | Switch background |
| `Ctrl+Alt+P` | Lock / unlock position |
| `Ctrl+Alt+M` | Table of contents |
| `Ctrl+R` | **Preview the image on the current page**: pops this page's illustration out into a large floating window at original resolution; press again / `Esc` / right-click / double-click to close |
| `Ctrl+Alt+O` | Open book |
| `Ctrl+Alt+Q` | Save progress and quit |

Every hotkey can be rebound individually in the tray menu under "Hotkey settings"; changes are written to `peekread.json`. If a hotkey is already taken by another program, `peekread.log` records exactly which ones failed — just pick another.

### Image preview (Ctrl+R)

When the window is only a few rows tall, illustrations get squeezed very small. The preview key pops out the image from **the page you are currently on**:

- It opens at a golden-ratio size (about one third of the screen height) and **does not fill the screen right away**; scroll to zoom in for detail;
- **Left-drag** moves the floating window, the **wheel** zooms in/out around the window centre, and the arrow keys nudge it; once enlarged the window can be dragged off-screen so you can see parts hidden by the edge (a small grab area is kept, so it never gets lost);
- **Press the preview key again / `Esc` / right-click / double-click** to close;
- It only previews the image of the page you are on right now: turning the page, changing chapter or book, or pressing the boss key all close it automatically, so **a stale image from a previous page never appears**; on a text-only page the hotkey does nothing at all;
- When a page holds several images, the one with the largest area is used; the original image inside the EPUB is read, not a thumbnail.

### Mouse

| Action | Effect |
|---|---|
| Drag the middle | Move the window |
| Drag the left/right edges | Change text width (characters per line), font size unchanged |
| Drag the top/bottom edges | Change row count, snapping to whole rows |
| Drag the bottom-right corner | Scale everything proportionally: font size, width and height change together, images scale too |

When the window is unlocked, a faint dashed outline hints "this edge can be dragged"; the cursor changes to ↔ / ↕ / ⤡ near the edges.

### Tray menu

```
Previous page / Next page
Preview the image on this page (large window only if an image exists · press again to close · draggable / wheel to zoom)
Previous chapter / Next chapter / Table of contents...
Library...  ▸  History
Background  ▸  Transparent / Paper / Pure white / Night, Text outline, Text colour
Font  ▸  Microsoft YaHei / DengXian / SimHei / SimSun / KaiTi / FangSong / Source Han Sans / Noto Sans SC
Line spacing  ▸  1.00 – 2.10× (custom values supported)
Rows  ▸  Increase rows / Decrease rows / 2 / 3 / 4 / 5 / 6 / 8 / 10 / 12 rows
Font size  ▸  Increase / Decrease
Hotkey settings  ▸  Rebind each action / Restore defaults
Language  ▸  中文 / English
Lock position (cannot be dragged)
Always on top
Open book...
Hide / Exit
```

## Configuration file

`peekread.json` sits next to the executable. It is plain text and can be edited or backed up directly. Main fields:

| Field | Meaning |
|---|---|
| `x` / `y` | Window position (logical coordinates, converted per DPI) |
| `font` / `cols` / `rows` / `line_gap` | Font size, characters per line, row count, line spacing |
| `theme` / `text_color` / `stroke_on` | Background, text colour in transparent mode, text outline |
| `locked` / `ontop` | Whether the position is locked, whether always on top |
| `hotkeys` | Hotkey bound to each action |
| `books` | Reading position per book: `chap`, `page`, `anchor` (character offset inside the chapter, authoritative when restoring) |
| `library` / `history` | Library entries and recent reading |

Delete this file to restore all defaults (reading progress is cleared as well).

## FAQ

**Q: Why does progress survive window resizing?**
The reading position is stored as "the index of this chapter's first visible character", not "page number". Page numbers are a product of layout and change the moment the window changes; a character offset does not. After reflow the offset is mapped back to a page, so the same passage stays on screen whether you drag wider or narrower.

**Q: Are mobi / azw3 / pdf supported?**
Only EPUB and TXT for now. These two formats carry clean enough layout information to guarantee Chinese line-breaking rules and adaptive images; PDF would need an entirely different rendering pipeline and is not planned.

**Q: Will my boss or colleagues see it?**
PeekRead does not use any "disguise" tricks. If you really need to hide it temporarily, press the boss key `` ` `` and it vanishes; press again to bring it back, with progress intact. Whether and what to read at work is your own call — please follow your organisation's rules.

**Q: Images are not showing?**
Some EPUBs have non-standard image paths; unreachable images are skipped silently instead of raising an error. The exact file names appear in `peekread.log`.

## Works with Tomato-Novel-Downloader

PeekRead only *reads* — it **offers no download capability whatsoever**. It works best alongside this project:

- [**Tomato-Novel-Downloader**](https://github.com/AstonChenDev/Tomato-Novel-Downloader) — exports Fanqie (Tomato) novels to EPUB / TXT, with resumable downloads, search, a web UI and audiobook support. Export a book, then open the resulting file in PeekRead.

There is no coupling in usage: PeekRead does not know about that downloader and does not need it. Any EPUB / TXT produced by any tool will open.

> Please respect the upstream project's terms: downloaded content is for personal reading only — do not repost or redistribute it, and delete it when you are done. PeekRead takes no part in, and does not encourage, any use beyond personal reading.

## Credits

- Thanks to [**Tomato-Novel-Downloader**](https://github.com/AstonChenDev/Tomato-Novel-Downloader) ([@AstonChenDev](https://github.com/AstonChenDev)) and its upstream [fanqienovel-downloader](https://github.com/ying-ck/fanqienovel-downloader). That project turns Fanqie novels into clean EPUB / TXT files, which gives PeekRead something to read; this project **contains none of its code** and is an independent reading front end.
- Thanks to Python, [Pillow](https://python-pillow.org/) and the native Windows API — the whole program uses no GUI framework at all; the interface, layout and font rendering are drawn by hand.
- Thanks to everyone who filed issues, sent PRs and helped test.

## License

**Free and open, commercial use prohibited.**

You may use, modify and redistribute this software (including modified versions), provided you keep the attribution and **do not use it for any commercial purpose** (selling, paid distribution, bundling, inclusion in a paid product or service, or direct monetisation through ads / subscriptions / donations).

See [LICENSE](LICENSE) for the full terms. In short: personal use, tinkering and sharing with friends are all fine; making money from it is not.

## Contributing

Issues and PRs are welcome: bug reports, new ideas, code changes, documentation fixes and translations all count as contributions. Please read [CONTRIBUTING.md](CONTRIBUTING.md) before submitting.

If this tool made your reading a little quieter, a ⭐ is enough.
