# Nokia 235 4G (2024), TA-1614: firmware research notes

Goal: dump the firmware, understand it, and eventually customize fonts, icons and sounds (see [PLAN.md](PLAN.md)).

Last updated: 2026-11-25. **Status: verified full NAND dump (main + OOB), resource container decoded, 1353 of 1356 images extracted to PNG.**
Nothing has been written to the phone. Every step so far has been read-only.

## The phone

| Property | Value |
|---|---|
| Model | Nokia 235 4G (2024), made by HMD |
| Model code | TA-1614 (EU / rest of AMEA & APAC variant) |
| SoC | Unisoc T107, part of the UMS9117 (T117) family for 4G feature phones. Cortex-A7. |
| Chip ID (from custom FDL1) | `0x98180001` |
| Flash | 128 MiB SPI-NAND, 2 KiB pages + 64 B spare, 128 KiB blocks, no bad blocks |
| NAND ECC | **Controller BCH**: per 1 KiB sector, 32 B spare = `ff` + 3 B tag + 21 B parity (likely BCH-12/GF(2¹⁴)). On-die ECC is **not** used. |
| OS | Unisoc MOCOR RTOS with the Series 30+ UI. UI resources live in an `sres0001` container. |
| Boot ROM | `SPRD3`, meaning **no secure boot** in the boot ROM |
| Boot chain | boot0 → boot1 → images, all DHTB with RSA-2048 signatures (sign_type 1 = key hash embedded) |
| Official firmware (.pac) | Not publicly available. Not needed. |

## How to talk to the phone

### Download mode

1. Unplug USB. For **reading**, the battery can be out. For **writing**, keep the battery **in**, but take it out and back in first so the phone is fully off. With the battery out, erasing a block that holds data browns out the USB-only supply and resets the phone (2026-11-25). Download mode works with the battery in.
2. Start `spd_dump` first, so it is already waiting when the phone appears.
3. **Hold `*`** and plug in USB. The phone shows up as `1782:4d00`.

Each `spd_dump` run needs a fresh replug.

If you see `ver expected` and the phone keeps connecting and disconnecting, either the battery is in or the key is wrong.

### Handshake test (sends nothing)

```sh
cd spreadtrum_flash_ilya
./spd_dump --verbose 1 --wait 300 fdl /nonexistent 0x6200
```

Expected output: `BSL_REP_VER: "SPRD3\0"`.

### Full raw dump: the correct method

```sh
./spd_dump --verbose 0 --wait 300 \
  fdl ../loaders/t117_fdl1_raw.bin 0x6200 \
  blk_size 0x840 read_flash 0xf0000001 0 0x8400000 ../dump/nand_raw_oob.bin \
  2>&1 | tee ../dump/nand_raw_log.txt
```

`0xf0000001` reads each page as 2048 B main data plus 64 B spare. Split the result into `nand_raw.bin` (main) and `nand_raw.oob` (spare) with a small script, the one inline in this session's history. Then verify:

```sh
python3 -I tools/dhtb.py dump/nand_raw.bin    # all 5 images must say "hash OK"
```

> ⚠️ **Don't use on-die ECC.** The stock PR #46 loader (`t117_fdl1_nand.bin`, feature `0xB0 = 0x10`) turns the chip's own ECC on. That ECC then "corrects" pages written with the controller's BCH, corrupting about 20% of them (`backup/nand_ondie_ecc_CORRUPT.bin`). Always use `t117_fdl1_raw.bin`.

### Building the loaders

The source is [PR #46](https://github.com/ilyakurdyukov/spreadtrum_flash/pull/46) (raw SPI-NAND reading, unmerged) in the worktree `spreadtrum_flash_pr46/`. It has two local changes:
- **`aeabi.s`** (and `aeabi` added to `SRCS`): `__aeabi_uread4`/`uwrite4`, which bare-metal clang doesn't provide.
- **`nand.c`**: `NAND_CFG_B0` sets the value written to feature register `0xB0`. The default `0x10` turns on-die ECC on; `0` reads raw.

```sh
cd spreadtrum_flash_pr46/t117_fdl
make clean
make CC="clang --target=armv7a-none-eabi -fuse-ld=lld -Wno-unused-command-line-argument" \
     OBJCOPY=llvm-objcopy EXTRA_CFLAGS=-DNAND_CFG_B0=0
cp t117_fdl1.bin ../../loaders/t117_fdl1_raw.bin
```

## NAND map

| Offset | Content |
|---|---|
| `0x0000000` / `0x0020000` | boot0 (DHTB, signed), two copies |
| `0x0040000` | boot1 (DHTB, signed) |
| `0x0080000`–`0x1980000` | various areas, unidentified so far: NV (IMEI, calibration), config, file systems |
| `0x19a0000` | ps / kernel image: DHTB, 11.9 MiB, signed, sign_type 1 |
| `0x27a0000` | MMI / app image: DHTB, 11.5 MiB, signed, sign_type 0. Contains the font engine (`spml_font*.c`). |
| `0x37a0000` | **`sres0001` resource container**, about 7 MiB. Not a DHTB image. |
| `0x5680000`–`0x8000000` | more small areas, unidentified so far (user data / file system?) |

## The `sres0001` resource container

Parsed by `tools/sres.py`, extracted by `tools/extract.py`:

- **Header:** magic, version `0x10400`, offset of `tres0001`, then tagged blobs `{tag, offset, size}`:
  - `logo` ×2: the boot logo, a 240×320 RLE BMP
  - `lang`: the 12 UI languages
  - `cscs`: 532 symbolic image names
- **`tres0001`:** a list of 58 module offsets. Each module header has 8 × `{offset, count, size}`, one per resource type:
  - 0: images
  - 1: animations (`SMOV`)
  - 3: strings, as per-language tables
  - 4: fonts (module 0 holds an 87 KB `sfon`/`latn` font)
- **Image table:** `{u32 table_off, u32 data_off}`, then `count` × `{u16 w, u16 h, u32 format, u32 size}`, then `count` × u32 data offsets (relative to the module).
- **Image formats:**

  | Magic | Count | Status |
  |---|---|---|
  | `BM` | 480 | ✅ Unisoc RLE BMP (compression `0x1003`, RGB565) |
  | `ABMP` | 341 | ✅ palette + alpha, raw bit-packed indices |
  | `ABMR` | 384 | ✅ palette + alpha, RLE |
  | `sabm` | 147 | ✅ raw BGRA, or a wrapper around ABMP/ABMR |
  | `SJPG` | 3 | ✅ JPEG scan without headers: standard Huffman tables, 4:2:2, the phone's own quantisation tables (5 quality levels at kernel `0xb083ec`/`0xb0852c`; header +8 = level) (`tools/sjpg.py`) |
  | `SGIF` | 1 | ✅ 12-byte header + standard GIF |

  The RLE BMP row stream is a series of tokens `[lit u8][run u8][lit × px][run color]`, with `00 00` marking the end of a row (`tools/sprd_bmp.py`).

  The `ABM?` format comes from the decoder in the kernel image (`alpha_res_decoder.c`, header parser at `0x80caa8ce`, raw path at `0x80caa4b4`, RLE rows at `0x80ca9980`). It is documented in `tools/sprd_abm.py`:
  - **Header:** BE w, h, A (opaque palette entries) and B (alpha palette entries), then top/left/bottom/right margins.
  - **Palette:** index 0 is transparent and isn't stored. Then (A+B−1) BE RGB565 colours, followed by B alpha bytes.
  - **ABMP pixel data:** indices LSB-first in big-endian u16 words.
  - **ABMR pixel data:** a u32 token-stream length, `[lit][run]` tokens, then indices LSB-first in **little-endian** u16 words.
- **Load addresses:** the kernel DHTB file loads at `0x80a05e00` (data at `0x80a06000`); the MMI DHTB loads at `0x88000000`.

## Files

| Path | What it is |
|---|---|
| `backup/` | **Read-only** reference copies plus `SHA256SUMS`. `nand_raw.bin` (main) and `nand_raw_oob.bin` (main + spare) are the good dumps. **Copy these off this machine.** They contain the IMEI and calibration data. |
| `dump/` | Working copies, logs and test reads |
| `extracted/` | Browsable extract. Open `extracted/gallery.html`. Has its own README. |
| `tools/sres.py` | `sres0001` parser |
| `tools/sprd_bmp.py` | RLE BMP decoder |
| `tools/extract.py` | Full extractor |
| `tools/dhtb.py` | DHTB hash checker |
| `tools/sprd_abm.py` | ABMP/ABMR/sabm decoder |
| `tools/sres_strings.py` | String table decoder |
| `tools/webapp/` | Theme Studio web app (server.py + static/) |
| `tools/nth_import.py`, `tools/imgfit.py` | S40 .nth theme importer; shared image resize/theme-folder helpers |
| `tools/s60page.py` | Shared Symbian S60 page frame + assets for the generated pages (gallery, discoveries) |
| `tools/discoveries.py` | Builds `extracted/discoveries.html`: apps, games, hidden menus, secret codes, online services, leftovers (API keys redacted) |
| `flashtest/` | First hardware write test, one script per step: build loader → read-only check → erase/rewrite unused block 636 → restore original MMIRes → theme → menu patch (+ undo). Original blocks cut from the backup, `verify.py` compares read-backs. |
| `tools/flash_plan.py` | Prints the spd_dump write/restore/verify commands for a build |
| `tools/sres_pack.py`, `tools/build_mmires.py` | Container rebuilder, and the theme builder (images, font, sounds → NAND pages + preview) |
| `tools/sfon.py`, `tools/ttf2sfon.py` | Phone font parser/encoder/TTF exporter, and the TTF/OTF → sfon converter |
| `tools/bch_find.py`, `tools/nand_ecc.py` | NAND BCH identification, and spare-area generator/checker |
| `loaders/` | `t117_fdl1.bin` (upstream, boot ROM and RAM only), `t117_fdl1_nand.bin` (on-die ECC, **don't use**), `t117_fdl1_raw.bin` (correct) |
| `spreadtrum_flash_ilya/` | spd_dump source and build |
| `spreadtrum_flash_pr46/` | PR #46 worktree with our changes |
| `spreadtrum_flash/` | TomKing062's fork, unused. Can be deleted. |

## Theme Studio (web app)

```sh
python3 -I tools/webapp/server.py        # then open http://127.0.0.1:8235/
```

A local web app (Python standard library, listens on 127.0.0.1 only). It has:
- browsing for every module's images and texts (12 languages)
- drag-and-drop replacement of icons and wallpaper, uploading a TTF/OTF font, and replacing sounds
- resize modes for images whose proportions don't match the slot: **zoomed in** (fill + crop), **stretched**, or **fit** (bars; black for wallpapers). There's a preview dialog on upload, and the mode can be switched later from the tile (originals are kept in `themes/<name>/originals/`)
- a **simulated 240×320 screen** (idle, main menu, settings list, text) built from the real resources, the theme's overrides and the *converted* font, in any of the 12 languages, controlled with the arrow keys
- build: MMIRes NAND pages + verification + the exact `spd_dump` flash commands
- **main-menu editor** (tab *Menu icons → Main menu*): hide apps (for example the games), reorder them, or add apps that aren't on the stock menu (Music, Calendar, Calculator, Recorder, Torch, Counters). This builds `mmi_block_330.bin`, a one-block patch of the MMI app, and adds its write and restore commands to `flash_commands.txt`. The grid and big-icon menu icons (76×76 and 160×160) are edited there too.
- the simulator follows photos of a stock phone: real 3×3 menu with the tinted selection ring, "no SIM" status icons, battery outline, ≡ / ← softkey icons, and the lock screen (clock, date, one line per SIM, Unlock)

Themes are stored in `themes/<name>/` (the same folder layout `build_mmires.py` uses). It never talks to the phone.

The interface is styled after Symbian S60:
- glossy status pane, tabs, list highlights and buttons
- **Options / Back** softkeys, with an S60-style options menu
- icons from **FatCow Farm-Fresh** (CC BY 3.0, fatcow.com; the 43 icons used are in `tools/webapp/static/vendor/fatcow/`, licence in its `readme-fatcow.txt`)
- **Nokia Sans** if it's installed locally. It's proprietary, so it isn't bundled; otherwise the interface falls back to Tahoma, Verdana or DejaVu Sans.

## Texts, colours and boot logo (Theme Studio)

- **Texts:** module → *Text* tab. Edit any of the 8,343 strings in the language selected above the simulator. Stored in `themes/<name>/texts.json`. The rebuilder appends edited strings to that language's pool and fixes the pool size (in words) and the offsets. With no edits, the rebuild is byte-identical.
- **Colours:** the *Colours* tab lists the 55 `COLOR_RES_*` UI colours (common module, type 6, RGB565), with name, stock value and a picker. Stored in `themes/<name>/colors.json`. The simulator uses the title, menu, softkey, idle-clock/date, list, highlight and text colours.
- **Boot logo:** a tile in *Status & idle* (with resize modes), plus the simulator's *Boot* screen. It's encoded as a Unisoc RLE BMP (`sprd_bmp.encode`, byte-identical on the stock logo) and written to both logo copies; the descriptor after each logo is regenerated.

## Importing Series 40 themes (.nth)

Put `.nth` files anywhere under `nth/`. Theme Studio's **S40 themes** tab lists them, with previews and what each contains. **Import as new theme** or **Apply to <current theme>** converts them. From the command line:

```sh
python3 -I tools/nth_import.py --list                      # what's in nth/
python3 -I tools/nth_import.py nth/…/AnimalLife.nth my-s40-theme
```

Both descriptor formats are supported: `theme_descriptor.xml` (THEME 2.0) and `theme.xml` (XML 3.0). What gets converted:

| S40 theme | Nokia 235 |
|---|---|
| menu items: messages, contacts, callregister, gallery, media (S40's camera hub → Camera, or Video if the theme also has a camera icon), camera, settings, organizer, applications (toolbox → Extras, or Games if the theme also has extras), extras, services/goto, simatk | the matching 235 main-menu icons (48×48, fit). Each import opens a **mapping dialog** where every S40 icon's target can be changed or skipped. |
| wallpaper (main display) | default wallpaper, module 39 #0 (zoomed in) |
| grid highlight | menu selection ring (76×76) |
| idle status-area background | status bar (240×32, stretched) |
| ringtone / msg_alert | kept in `themes/<name>/imported_tones/`, assigned to a slot under **Sounds** (AAC/AMR → MP3 via ffmpeg) |

Notes:
- For each icon the importer tries the grid icon, then the animated grid icon (first GIF frame), then the list icon.
- It skips transparent placeholders (many themes hide static icons behind an animated one).
- Things without a 235 equivalent are listed in the import report: push-to-talk, the menu background, Flash/M3G animations, softkey bars and colours.
- Imported images keep their originals, so the resize mode can be changed afterwards.

## Making a theme from the command line (offline; nothing is written to the phone yet)

1. Extract: `python3 -I tools/extract.py dump/nand_raw.bin extracted`, then browse `extracted/gallery.html`.
2. Make a theme folder that mirrors the extract. Copy any image you want to change, for example `extracted/resources/module_00/images/0123_48x48.png` → `mytheme/module_00/images/0123_48x48.png`, and edit it. It may have transparency, and it gets resized to the original size if needed.
3. Build:
   ```sh
   python3 -I tools/build_mmires.py dump/nand_raw.bin build/ --theme mytheme --font MyFont.ttf \
       --sound 0:4=my_ringtone.mp3        # optional; MODULE:INDEX from extracted/sounds/module_MM_III.*
   ```
4. Check `build/preview/gallery.html`. It's a full extract of the *built* partition, so it shows exactly what would be written. `build/report.txt` lists the changes and the verification.
5. `build/mmires_pages.bin` holds the raw NAND pages (data + BCH spare) for NAND `0x37a0000`. They're ready to write as soon as a write-capable loader exists (PLAN Phase 3; use a spare phone first).

## Write-capable loader (hardware-tested on block 636, 2026-11-25)

**Status:** hardware-verified. Block 636 (padding) was erased, rewritten and read back identical; then the whole original MMIRes (192 blocks, 26 MB) was written and verified with 0 differences, and the phone booted normally. Writing needs the **battery in**: with USB power only, the phone resets on the first erase of a block that holds data. The loader erases each block just before writing its first page (`write_data` with whole blocks; no long erase bursts). The scripts are in `flashtest/`.

Lesson learned: the boot ROM's way of running NANDC micro-programs (auto-DMA mode `[4] = 0x01000070`, wait on `[0]` bit 31) only works for page reads. Programs without data DMA (feature get/set, erase, status) hang the controller in that mode. The write path now copies the stock kernel driver (`nfc_drv.c`):
- clear `INT[0x10]` bits 8..11 before each start, then wait for bit 24 (done) or bit 27 (error → write 2 to `[0]`);
- feature get/set: `[4]=0x2`, `[8]=0x3000`, `[0xf8]=0x2`, with the result in `0x19c`;
- erase and busy-poll: `[4]=0x8102`, `[8]=0x3000`, `[0xf8]=0x3a`;
- status read: `[4]=0x8002`;
- page program (DMA): `[4]=0x01008178`, `[8]=0x0a1f33ff`, `[0xf8]=0x3a`.

Diagnostics: `read_flash 0xf4000000 0 0x100` (chip ID, features, last erase/program details); `flashtest/decode_diag.py` prints them. Chip ID reads `7f735858` (vendor not identified yet).

Earlier notes:

`spreadtrum_flash_pr46/t117_fdl` with `WITH_NAND_WRITE=1`. Modelled on the stock kernel NANDCTL micro-programs, found at kernel `0x80b11974` (erase) and `0x80b12126` (program):
- erase is `06 · d8 + row`
- program is `06 · 02 + col · 0x2000` (DMA main) `· 84 + col 0x800 · 0x4000` (DMA spare) `· 10 + row`, with a status poll

Before either, it unlocks the chip (feature `0xA0 = 0`) and sets `0xB0` (ECC) as configured.

Protocol (through stock `spd_dump` commands):
- `erase_flash 0xf3000000|block count` erases blocks.
- `write_data 0xf2000000|first_page 0 size file` with `blk_size 0x840` sends one raw 2,112-byte page (data + spare) per packet.

Safety:
- Compile-time **block range guard**: only blocks 445–636 (MMIRes) by default.
- Refuses blocks whose bad-block marker is set.
- Checks the E_FAIL and P_FAIL status bits.

Build (the sources pass a clang syntax check, but haven't been built here):
```sh
cd spreadtrum_flash_pr46/t117_fdl && make clean
make CC="clang --target=armv7a-none-eabi -fuse-ld=lld -Wno-unused-command-line-argument" OBJCOPY=llvm-objcopy \
     EXTRA_CFLAGS="-DNAND_CFG_B0=0 -DWITH_NAND_WRITE=1"
cp t117_fdl1.bin ../../loaders/t117_fdl1_write.bin
```
`python3 -I tools/flash_plan.py build/mmires_pages.bin backup/nand_raw_oob.bin` prints the write, restore and verify commands. **First test on a spare phone: restore the stock partition, verify by read-back, then boot.**

## Partition table (from boot1, 2026-11-25)

boot1 at file offset `0x24408` holds 22 entries of `{u32 flags, u32 start_block, u32 num_blocks, u32 id}`, in 128 KiB blocks. Flag `0x0100` = raw static partition, `0x0001` = FTL-managed.

| Partition | NAND range | Size |
|---|---|---|
| boot0 | `0x0000000` | 0.25 MiB |
| boot1 | `0x0040000` | 0.25 MiB |
| other static partitions | `0x0080000`–`0x0fa0000` | |
| FTL (NV / file system) | `0x0fa0000`–`0x19a0000` | |
| ps / kernel | `0x19a0000` | 14 MiB |
| MMI app | `0x27a0000` | 16 MiB |
| **MMIRes** | **`0x37a0000`–`0x4fa0000`** | **24 MiB**, of which 7 MB is used |
| further partitions | `0x4fa0000`–`0x6e00000` | |
| user / FTL | `0x6e00000`– | rest of the flash |

## Resource container: complete layout (2026-11-25)

- The **`tres` header** has its module list at `+0x14`, not `+0x18`. **Module 0 is the COMMON module**, holding:
  - 1,264 shared images: main menu, status bar…
  - 66 sounds: 48 MIDI, 9 MP3, 7 WAV, 2 empty placeholders
  - 4,676 strings
  - 430 data items, a colour table and small records

  App modules are 1–59. ⚠️ Module numbers from earlier in the session (before this fix) are one lower.
- **Module:** a header of 8 × `{off, count, size}`, then the type blocks **back to back, 4-byte aligned**. Modules follow each other with no gaps, and the last one ends where the `logo`/`lang`/`cscs` blobs begin (each logo is followed by a 12-byte descriptor `{u16 w, u16 h, u32 1, u32 size}`).
- **Every offset inside a block is module-relative**, so a block that moves must be relocated:
  - type 0 (images) and type 1 (animations): `tbl, data, …, data offset list`
  - type 2 (sounds: `{kind 0=MIDI/5=WAV/6=MP3/11=empty, size, off}`) and type 5 (data): `{kind, size, off}`
  - type 3 (strings): per-language table pointers and string offsets
  - type 4 (fonts): `{0, tbl}` + per-language `{size, off}`
  - type 6 (colours) and type 7: no offsets
- **Padding bytes** of the stock resource tool: images `0xAD`, sounds `0xCD`, fonts `0xDD`.
- **`tools/sres_pack.py`** rebuilds the container **byte-identically**, also after re-serialising every image, sound and font block. A test replaced an image in module 0 and the font: of 11,042 resources, exactly the 13 intended ones changed, and everything else still decodes identically.
- **`sprd_abm.encode_abmp`** (PNG → ABMP) is lossless on all 1,897 stock ABM images. It has an exact palette, with automatic reduction above 4,096 colours.

## Strings and font (2026-11-25)

- **Strings (resource type 3):** one `{u32 table_off, u32 ?}` pair per language (12), then per language one u32 offset per string. A string is Latin-1 NUL-terminated, or `80 00 <u16le byte len> <UTF-16LE>` when it needs other characters (Turkish `ş ğ ı`, …). That gives 3,667 strings × 12 languages, all decoded (`tools/sres_strings.py`). They're extracted to `extracted/resources/module_NN/strings.tsv` and `strings_all.csv`, and they label the modules in the gallery.
- **Font (module 0, type 4): fully decoded, and a converter exists.** A single 87 KB `sfon` serves all 12 languages. It is **Noto Sans Regular** (an older 2.x build), subset to 1,360 characters with the original glyph IDs. The renderer is Unisoc's `spml` vector engine (loader at MMI `0x889849e8`). Format, all big-endian (`tools/sfon.py`):
  - **File header:** `"sfon"`, version 1, script `latn`, format 3, number of sub-fonts, unitsPerEm 1000, cmap offset (`0x2c`), four optional table offsets (all 0), sub-font record offsets.
  - **`cmap`:** a standard TrueType cmap (3,1 format 4), unchanged.
  - **Sub-font record:** a 0x22-byte header (`+0x10` default advance/32 = 19, `+0x1a` number of glyphs, `+0x20` number of segments). Then `seg_end[]`, `seg_start[]` and `seg_base[]` (u16, mapping glyph ID to a dense index), then `u32 glyph_offset[]`, counted from record + 0x20.
  - **Glyph:** `b0` flags (0x02 always set, 0x08 means an advance byte follows, 0x01 means composite), then `adv32` = floor(advance/32), defaulting to the record value.
    - *Simple glyphs:* a flags byte (07, or 03 when empty), u8 point count, u8 contour count, then **TrueType `glyf` flags, x deltas and y deltas** (zero deltas are written as short +0; the "same" shortcut is never used), then u8 contour ends. There is no bounding box and there are no instructions; a glyph has at most 255 points.
    - *Composite glyphs:* `00`, u8 component count, then **TrueType component records**, including scale and 2×2 transforms.
  - **Verified:** all 1,420 glyphs re-encode byte-exact, and the whole 87 KB file rebuilds byte-identical (`build_sfon`).
  - **`tools/ttf2sfon.py`** converts any TTF/OTF into this format. It keeps the stock character set and falls back to stock glyphs for characters the source font lacks. Tested with Fira Sans and Liberation Serif: both re-parse cleanly and render correctly. They come out larger (143–159 KB), because composites are decomposed; keeping composites is a possible optimisation.
  - **Still unknown:** the other record-header fields (probably vertical metrics), currently copied from the stock font. A bigger font also means the `sres` container has to be repacked.

## Integrity and write feasibility (2026-11-25)

- **Secure boot is ON (measured 2026-11-25, eFuse dump).** eFuse block 0 = `0x003fffc0`, so bits 6..21 are all ones with block 1 bit 1 clear. Blocks 3..10 hold a 256-bit key hash. Every stage applies this rule before it verifies the next image: boot ROM `0xffff2394`, boot0 `0x7b12`, boot1 `0x80103daa`, kernel `0x80b078ba`. So boot0 → boot1 → kernel → MMI app are all RSA-verified.
  - *Hardware proof:* any change to the MMI app image (even one letter in a debug string, with or without a recomputed SHA-256) makes the phone boot-loop at the HMD logo. Restoring the original blocks fixes it.
  - *Why our loader runs anyway:* ilyakurdyukov's T117 FDL1 uses a **dummy signature**. The header declares size 0, followed by a crafted certificate and RSA key at 0x200 (`start.s`, `.else // dummy signature`), which the boot ROM's check accepts. That's a boot-ROM weakness in download mode, not "secure boot off".
  - *Earlier note (wrong):* I had concluded "fuse off" from the boot ROM accepting the loader. The eFuse dump disproved that.
  - **What can be changed:** MMIRes (themes, fonts, texts, colours, sounds, boot logo) is not signed; this is proven on hardware. Code (MMI app, kernel, boot) can't be changed without a signature bypass.
- **Recovery is always possible:** download mode (battery out, hold `*`, plug in USB) lives in the boot ROM, so a bad boot0/boot1/kernel/MMI write can always be undone over USB with the backup.
- **The MMIRes / `sres0001` container is not signed or checksummed.** It isn't a DHTB image, has no hash or CRC field, and is followed only by `FF` padding. No verification messages mention it. The kernel reads it directly (`prod_param.c` looks up `logo` inside `sres`). A Nokia 225 4G user reports writing a modified resource partition back. A real test on a spare phone is still the final proof.
- **Static partitions sit 1:1 on the flash, with no FTL mapping.** Every page in boot1, kernel, MMI app and MMIRes has the same spare tag `d4 40 ff`. Only the area at about `0xfa0000`–`0x1880000` (NV / file system) is FTL-managed, with per-page tags.
- **NAND ECC solved:** BCH over GF(2¹⁴), primitive polynomial `0x6111`, t = 12. The sector bytes go in reversed, and the parity is stored MSB-first in spare bytes 4–24. All 78,305 programmed sectors of the dump match (**0 bit errors**). `tools/nand_ecc.py` regenerates the spare area of all 3,584 MMIRes pages byte-for-byte.
  - In practice, a modified MMIRes can be written as raw pages (data + generated spare), once a write-capable loader exists.
- **Built-in updaters found:** the kernel has a `.pac` installer (`WFOTA_Load` / `TF_Load`: "Download MMIRes / KernelImg / UserImg / NV…", with checks on .pac version, product name, size and CRC), plus an over-the-air updater (`mmiwota_update.c`). The `TF_Load` (microSD) path could become a USB-free install route. How it's triggered is still unknown.
- **LCD controller:** ST7789P3 (three panel variants in the driver list). Useful for the emulator.

## Main menu (2026-11-25)

The real main menu is defined in the MMI app, not in the resources:

- **`s_mainmenu_item_data[2][50]`** at MMI file offset `0x1aa3bc` (address `0x881aa3bc`), 24-byte rows: `{u32 menu_id, u32 text_id, u32 icon, u32 icon2, u32 handler, u32 0}`.
  - Style 0 (grid): `icon` = 76×76 `IMAGE_MAINMENU_ICON_n` (common images 1188–1218); `icon2` = the shared highlight (`0x400000df`, image 222).
  - Style 1 (one big icon): `icon` = the 240×180 backdrop (image 1250); `icon2` = a 160×160 icon (images 1219–1249).
  - 33 rows are used: Call logs, Contacts, Gallery, Internet, Messages, Camera, Facebook, Radio, Alarm, Music, Football cup, Settings, Files, Extras, Himalaya, Alipay, Videos, Cloud Phone, SIM ATK1/2, Racing Attack, Doodle Jump, Crossy Road, Ninja Up, Air Strike, Snake, Arrow Master, Blackjack, Calendar, Calculator, Recorder, Torch, Counters.
- **Resource IDs in code** are `0x40000000 | module << 16 | (index + 1)`. For example, text `0x40000006` is common-module string 5 ("Call logs").
- **Shown items and order** come from **NV item `0x2a8`** (408 bytes: `u32 count[2]; u32 menu_id[2][50]`), read by `MMIMAINMENU_InitMenuIdArray` (`0x8853ac3e`). Each configured `menu_id` is looked up in the table; an ID with no matching row is skipped. Stock (23 slots): Call logs, Contacts, Gallery, Internet, Messages, Camera, Settings, Snake, Radio, Videos, Alarm, Files, Extras, Racing Attack, Blackjack, Doodle Jump, Arrow Master, Football cup, Crossy Road, Ninja Up, Air Strike, SIM ATK1, SIM ATK2.
- **Where the NV lives:** in the factory NV image at NAND `0x80000`, with a mirror at `0x1a0000` (`{u16 id, u16 len, data}` records after a 4-byte header; item `0x2a8` at `0xb1f14`). There is also a runtime copy in the FTL area (`0x1484008`).
- **The NV route (no code changes; the app image is signed):** `tools/nv_menu.py` writes a new copy of NV item 0x2a8 into the runtime NV area, the way the firmware updates NV itself. Details:
  - *Record format:* a 1 KiB FTL sector holds `{u32 check, u16 id, u16 len, u32 version=1, data}`, padded with 0xff. `check` = (`~onesum16(data)` << 16) | `~(id+len+version)`. This is verified on 333 of 342 items; building the stock list reproduces the original sector byte for byte.
  - *Sector spare:* `ff`, 3-byte FTL tag, 21-byte BCH parity, 3 meta bytes. The BCH also covers tag and meta, which adds a per-tag constant; it's taken from the current copy.
  - *Which copy wins:* within a block, the copy on the highest page. The firmware appends item 0x190 like this at boot.
  - *Writing:* the new copy goes on the first blank page after the current copy. The loader's append mode (`write_data 0xf5000000|page`) only accepts FTL-area pages that are completely blank, so it never erases.
  - *Scripts:* `flashtest/stepN1_read_nv.sh` (fresh read) and `stepN2_nv_menu.sh [--stock]`.
- **The saved list, item `0xca0` (hardware result 2026-11-26).** `InitMenuIdArray` first loads a *saved* menu-ID list: MMI user-NV id `0x1e`, which is real NV item `0xca0`, 400 bytes = 2 × 50 IDs, stored at NAND `0x16d7000` (block 182, page 46). It only builds the list from 0x2a8 (and saves it) when 0xca0 doesn't exist. The count, though, comes from 0x2a8 every time. So the phone shows the **first count(0x2a8) entries of the saved list**, minus the SIM-toolkit entries when there's no SIM.
  - *Solved (2026-11-26):* `tools/nv_menu.py` writes **both** items, so any layout works (hide, reorder, add built-in apps). The new 0xca0 copy goes into vBlk 30's active log block (see "Runtime NV / VSM" below).
  - *Hardware-verified 2026-11-26:* the reordered layout (Camera moved before Internet) shows on the phone. VSM had moved vBlk 30's active log block from 168 (dump) to 172 by then; the tool found it from the fresh read.
  - *First attempt:* a 15-entry list (13 items + 2 SIM toolkit) showed 13 items + Racing Attack + Blackjack, which are saved-list entries 14 and 15.
- **Hiding needs a code fix (found on hardware: boot loop).** `MMIMAINMENU_GetItemCount` (`0x8853b95c`) re-reads NV 0x2a8 and returns the *configured* count, not the number of items actually matched. With hidden slots, the item builder in `mmi_mainmenu_data.c` asks for items that don't exist and asserts at startup: the phone shows the HMD logo and restarts. `tools/mmi_menu.py` therefore replaces that function's body with `return s_mainmenu_item_count[style]` (5 Thumb instructions, MMI block 358), and only when a slot is hidden. It checks the original bytes first.
- **The table exists twice** (the same static array compiled into two files), and the two copies are byte-identical. The copy at `0x1aa3bc` is used by `InitMenuIdArray` (which ids are shown, in which order). The copy at `0x63ff58` is used by `mmi_mainmenu_data.c` to look up each shown item's text, icon and handler by `menu_id`. A patch must change both: MMI blocks 330, 366 and 367.
- **Editing without touching NV:** keep the 23 configured `menu_id`s and rewrite the table rows instead. Put app X's text, icons and handler into the row with slot k's `menu_id`; to hide a slot, give its row an unused `menu_id`. This is a pure data patch of both 2,400-byte tables in the MMI image (4 pages).
- **Themes made before this fix:** `tools/migrate_menu_icons.py themes/NAME` copies their legacy-slot icons onto the real ones. This has been done for `demo`, `s40-series40` and `s40-wall-e-into-the-starry-night`. The S40 importer now targets the real icons.
- **Theme Studio's earlier menu-icon slots (`IMAGE_MAINMENU_ICON_MESSAGE` etc., 48×48) are a legacy Spreadtrum set the phone doesn't use.** The real icons are the 76×76 and 160×160 sets above.

## Boot chain: opening it for unsigned code (2026-11-26, **verified on hardware**)

**Hardware result:** test 1 (custom boot0, own key, both copies) booted normally, so the boot ROM accepts a type-0 boot0 signed with our own key. Test 2 (boot1 + kernel patches) booted. Test 3 (the one-letter MMI change that boot-looped under secure boot) **boots**. The chain is open, and unsigned code runs.

**The boot ROM accepts any key for type-0 certificates.**
- The image check is `0xffff2788` → `0xffff2648`.
  - It runs for FDL1 in download mode **and** for boot0 from NAND (both go through `0xffff1ef0`).
  - It reads the certificate at `image + signheader[0x28]`.
- **Type 1** ("key cert"): `sha256(cert[4:0x10c])` must equal the eFuse key hash (blocks 3–10, bit 31 of each word ignored). Then the RSA signature over `cert[0x10c:0x154]` is checked.
- **Type 0** ("content cert"): the key hash is computed but **never compared**. Only the version flag, `cert[0x10c] == sha256(image)`, and the RSA signature (made with the certificate's *own* key) over `cert[0x10c:0x134]` are checked.
- **Signature format:** big-endian RSA, PKCS#1 v1.5 type 1 (`00 01 ff… 00 payload`), no DigestInfo.
- **The custom T117 FDL1 uses exactly this:** a type-0 certificate with its own key, over a zero-size image, version `0xffffffff`.

**The later stages don't share the hole.** boot0's check (`0x7c02`) compares the key hash for type 0 as well, against the next-stage key hash stored in boot0's *own* certificate (`cert+0x12c`, read by `0x7bd4`). boot1 and the kernel use the same library.

**Plan (tools/boot0_custom.py, tools/unlock_chain.py, flashtest/stepB*):**
1. **boot0:** HMD's code with the boot1 check skipped (`0x80b2`: `cbz` → `b`), re-signed as **type 0 with our own key**. A Python model of the boot ROM check (it accepts the stock boot0 with the real eFuse hash and the dummy FDL1, and rejects tampered images) accepts it.
   - Size `0x77d4`; the boot ROM loads 32 KiB.
   - boot0 blocks use spare `ff ff ff ff + BCH + ff×7`, with 16 pages written and the rest erased (checked on both copies).
2. **boot1:** skip the kernel check (`0x8010249a`, block 2).
3. **kernel:** skip the app check (`0x80b3efcc`, block 214).
4. **Then the MMI app (and anything boot0 loads) runs unsigned.** That's the basis for patched apps, a custom boot menu, or another OS.
- **Writing:** a separate loader build (`WITH_BOOT_WRITE`, `loaders/t117_fdl1_boot.bin`) is the only one allowed to write blocks 0–2 and 205–316.
- **Recovery:** download mode is in the boot ROM, so a boot0 that fails can always be restored (`flashtest/stepB0_restore_boot.sh`).

## Custom code from an SD card (fpdoom, 2026-11-26)

- The boot ROM boots from the SD card when **`*`, `7` and `0`** are held at power-on. fphelper_t117 reports `bootkey = STAR, bl_update keys = 7 0`; these are keypad matrix positions (0,0), (0,1), (1,0).
- fpdoom's `sdboot_t117.bin` carries the same type-0 dummy signature as the custom FDL1, and the boot ROM model accepts it. So it runs despite secure boot, and nothing is written to NAND.
- **Setup:**
  1. `sudo tools/sdcard_boot.sh /dev/sdX` writes the bootloader. The script is guarded: removable devices only, partition table kept, first 64 sectors backed up.
  2. Copy `fpdoom-release/sdcard/fpbin_t117/` to the card, together with `pinmap.bin` and `keymap.bin` (made by `fphelper_t117 <kernel> unpack`).
  3. `fpmain.bin` is the fpmenu launcher, configured by `config.txt`.
- **fpdoom runs on the 235 (verified 2026-11-26, over USB):** `flashtest/stepG_fpdoom_usb.sh` loads `usb_t117/retris.bin` with spd_dump and serves it with `libc_server`, and Retris runs.
  - Display: SPI1 with `--spi_mode 1`. The panel reports id **`0x8181b3`** (YH7789P3), which isn't in fpdoom's UMS9117 list, so `--lcd 0x8888b6` (Nokia 3210 4G, ST7789P3) is used. Backlight: `--bl_extra rgbw=0x14`.
  - The SD attempt that "did nothing" was probably fpmenu quitting on the unknown panel. The card's `config.txt` now has these options on its first line.
- **SD boot verified on hardware (2026-11-26)** with `*` `7` `0`, but holding three keys is awkward, so there is now a one-key route from flash (next section).
- **Payload area:** MMIRes blocks 605–636 (4 MiB, blank in the dump; themes use about 57 of MMIRes's 192 blocks, and `build_mmires.py` refuses themes that reach block 605). Blocks 720–879 are partition id 8, an empty FTL area (probably the OTA download area), so not free.

## Boot menu key: payload from flash (2026-11-26, **verified on hardware** with key 0)

**How boot0 already reads keys.** At 0x7f10, before loading boot1, boot0 calls 0x8996, which:
- sets up the keypad pins (0x8a20) and the keypad (0x89ca), enabling only rows/cols 0–1 (`ctrl |= 0x30300`), like the boot ROM;
- waits 20 ms (timer 0x4023000c);
- saves `int_raw` and `key_status` to RAM **0x1048 / 0x104c**.

0x894a then looks at the press events (int_raw bits 0–3). Code byte & 0x77 == 0x10 (key **7**) means "UART mode" and 0x11 (key **3**) means "JTAG mode". It prints `boot0 UART/JTAG  mode = %d` and sets pin-control bits in 0x402a0018 (debug pin muxing). On rows/cols 0–1 the keys are `*`=0x00 (boot ROM download), `0`=0x01, `7`=0x10, `3`=0x11. fpdoom transposes `keymap.bin` (`dest[j*8+i] = keymap[i*8+j]`, so keymap index 1 = `7` is code 0x10). I first read it the other way round, and holding `7` did nothing on hardware. **`0` is unused by boot0** and alone means nothing to the boot ROM.

**Where the hook goes.** In boot0's boot1 loader:
- start block `movs r7,#2` (0x8018);
- `end = (0x3ffff + blocksize)/blocksize + 2`, stored at `[sp,#0x58]` (0x8030/0x8032);
- per page `bl 0x74e0` reads to 0x80100000 with ECC-status checks;
- the verify gate (patched open) and `blx 0x6468`. That routine (0xbd94) cleans and disables caches and MMU, then jumps to 0x80100200.

**The hook** (`tools/bootmenu/hook.S`, 64 bytes) is appended after boot0's code at **0xd740**:
- 0x8030 (`adds r0,#2; str r0,[sp,#0x58]`) becomes `bl 0xd740`;
- the hook redoes those two instructions;
- if a press event with code `key` is in the saved scan, it sets `r7 = first` and `end = first + count`.

The rest of the loader is unchanged, so the payload goes through the same NAND reader and ECC checks and runs at the same entry point. The hook doesn't collide with anything: boot0's scatter table (0xd29c) puts RW data at 0x0–0x10a4 (decompressed from 0xd5e8–0xd73c) and BSS at 0x10a4–0x5a10, with the stack at 0x12000. The image grows from 0x7340 to 0x7380 bytes; the size is stored at DHTB +0x30 **and** at sign header +0x10. The total with the type-0 cert is 0x7814, under the boot ROM's 32 KiB. A build without `--menu-key` still reproduces the boot0 on the phone byte for byte.

**The first payload** (`tools/boot_payload.py --iram`) is a DHTB image laid out as:
- 0x200: `bootmenu/reloc.S`, which copies the embedded image to IRAM 0x6200 and jumps to 0x6400, where the boot ROM would start it;
- 0x400: fpdoom's `sdboot_t117.bin`.

So "hold 0" runs the same SD loader as `*` `7` `0`. That loader reads `fpbin_t117/fpmain.bin` from the card; the card then needs only the files, not the boot sector. In sdboot its `bl sdram_init` (file 0x878, `00f078fd` → `movs r0,#0; nop`) is skipped, because boot0 already brought DRAM up. `init_t117()` writes the same PMU values as boot0. `--keep-sdram-init` keeps the call. `--dram IMAGE` takes an image linked for 0x80100000 instead (like boot1); that's the route for a bigger boot-menu program.

**Scripts:**
- `flashtest/stepM_prepare.sh` (offline);
- `stepM1_bootmenu.sh` writes block 605 plus boot0 0/1 and reads them back;
- undo: `stepM0_remove_bootmenu.sh`, the custom boot0 without the hook.

Restoring the whole MMIRes (`step3_restore_original.sh`) blanks block 605 too. Then "hold 0" makes boot0 fail on that block; boot normally and re-run stepM1.

## mocor recovery (2026-11-26, **v0.1 verified on hardware**, over USB and from flash)

The boot-menu payload is a freestanding program in `recovery/`, built with clang by `tools/build_recovery.py`:
- linked at 0x80100000 with a DHTB header and entry at +0x200, so the same file runs from boot0 and over USB (the FDL1's exec also jumps to +0x200);
- BSS at 0x80400000 (the framebuffer) and the stack at 0x80f00000, so appended data isn't overwritten;
- MMU and caches off, so it's built with `-mno-unaligned-access`.

Blob table at +0x100 (`MRCV`, then `{tag, offset, length}`):
- `PINM` = `pinmap.bin` (needed: after boot0 the display and keypad pins aren't set up);
- `KEYM` = `keymap.bin`;
- `SDBT` = sdboot with the DRAM init skipped.

The hardware code follows fpdoom's ums9117 code:
- display: SPI1 at 0x70b00000 at 24 MHz, spi_mode 1, the 0x8888b6 init sequence, and the LCD controller (0x20800000) feeding an RGB565 framebuffer into SPI TX;
- keypad: reset, all rows and columns from the keymap; key value = `keymap[(code & 7) * 8 + (code >> 4)]`;
- backlight: PMIC 0x406081b8.. at 0x14;
- reboot: PMIC watchdog.

"Run from SD card" copies sdboot to 0x6200 and jumps to 0x6400 (ARM), as the boot ROM does.

### Backup to SD (v0.2.4, verified 2026-11-26)

`MOCOR/NAND0005.BIN` from the phone: 138,412,032 bytes, and the CRC32 matches the phone's `.TXT`. Compared with the PC dump from 2026-11-25, the only differences are:
- blocks 0/1/2/214/330/605, which we flashed;
- NV/FTL 131–202 and 690–692, which change at runtime;
- 445–501, the theme.

Pitfalls found on the way:
1. SD needs fpdoom's `init_t117()` (clocks).
2. The BROM-derived NAND init clears AHB enables 0xd00, and bit 11 is the LCD controller. Gating it while the display is in use stalls the bus. The display froze, so it looked like a hang "after mounting".

Tools that helped: the on-screen SD command trace, the crash screen (VBAR vectors), and the PC harness `recovery/test/fat_sim.c`.

## Download mode: how the boot ROM enters it (2026-11-26, research)

Goal: a "USB download mode" entry in mocor recovery, so you don't hold `*` while plugging in. Mapped from `research/brom.bin`.

Reset (`0xffff0000`) sets registers to 0, sets `sp`, then `bl 0xffff1fb6`:
- reads `*(0x402e002c)`, tests **bit 5**; if set, returns `*(0x402e3110)` (a warm-boot vector), else `0xffffffff`.
- back in reset: `cmp r0, 0xffffffff; bxne r0` — so a non-`-1` value is **jumped to**, before any clock/USB init. This is an AON warm-boot hook, not download by itself.

`main` (`0xffff2090`) then: enables a clock bit, runs init (`0xffff22d0`, `0xffff2226`), and chooses the boot source:
- **key check** `0xffff2410`: reads the keypad-scan copies in IRAM (`0x2010`, `0x2028`); if the download combo (`*` = matrix (0,0)) is held, it forces the USB path first.
- **strap** `0xffff2462`: `*(0x402e002c) & 3`; `==1` -> index 0 -> **USB download** (`0xffff201e`); otherwise index 1 -> **boot from NAND** (`0xffff2050`).
- dispatch: `table[idx]()` where the runtime table is `{0xffff201f (download), 0xffff2051 (NAND)}`.

The USB download entry `0xffff201e` runs the FDL receive loop `0xffff1ef0` (load to IRAM `0x6200`, verify the `DHTB` header — magic `0x42544844` at brom `0x5288` — then exec at `+0x200`). It assumes `main`'s init already ran, so it is **not** safe to jump to in isolation from our payload (clocks/USB may be unset).

**So a clean software trigger would be one of:**
1. `*(0x402e002c) & 3 = 1` then jump to `main` (`0xffff2090`), which does full init and then takes the download path. Needs the low 2 bits of AON `0x402e002c` to be **writable and reset-persistent** - unconfirmed; the UMS9117 AON_APB map isn't in hand, and this register also carries the strap the normal boot relies on.
2. The warm-boot vector (`0x402e002c` bit 5 + `0x402e3110`): jumps too early (before init), so it would mean re-implementing the BROM's USB/clock bring-up - fragile.

**Decision:** not implemented blind. Poking AON/strap/PMIC registers is the one change class that could misbehave in a way our flash guards don't cover, and it needs a hardware probe first. **Safe next step:** a read-back probe (write `1` to `0x402e002c` low bits, read it back, never reset) to learn whether the bits stick; only if they do is route (1) viable. Until then, `*` + plug-in (already working) is the way into download mode, and mocor recovery's own **Reboot** returns to normal boot.

(This is a feature-phone MOCOR RTOS, not Linux: the `AUTODLOADER` string in the kernel is a diag-channel command, not an Android-style reboot-reason path.)

## Runtime NV / FTL ("VSM", 2026-11-26)

The FTL area (NAND `0xfa0000`–`0x19a0000`, blocks 125–204) is managed by Spreadtrum's **VSM** (`vsm.c`, `vsm_area.c`, `vbm` in the kernel).
- **Sectors:** 1 KiB, two per page. An NV item is a record `{u32 check, u16 id, u16 len, u32 version, data}` padded with 0xff.
- **Sector spare (32 bytes):** `ff | c0 c1 | e0 | BCH(data) | e1 e2 e3 | ff×4`.
  - `ext = e0 | e1<<8 | e2<<16 | e3<<24 = SN(7) | slot(11)<<7 | vBlk(13)<<18 | 1<<31`. The decoder is `0x814736e0` and the encoder `0x8147387a`.
  - `c0 c1` is a 16-bit check of the ext, linear over GF(2), learned from the dump (`research/vsm_linear.py`; cross-validated 2,234 of 2,234).
  - The BCH parity covers the data only; there's no per-tag constant (checked on all 4,469 FTL sectors).
- **Blocks:**
  - Page 0 is the block *head*.
  - A block's virtual block and SN are those of its first data sector (`0x81469e46` reads pages 0–2).
  - Each virtual block has a full base block (SN 0) plus log blocks with higher SNs. The partly written block with the highest SN is the active one.
  - New writes start on the next blank page of the active block. The newest copy of a sector is the one in the highest-SN block, then on the highest page.
- **Examples:**
  - Runtime NV (0x2a8) = vBlk 37: base block 200, active log block 164.
  - MMI user NV (0xca0) = vBlk 30: base block 182 (full), active log block 168.
- **Writing:** we append exactly like VSM does, one page per item with no erase, using the loader's append mode (`0xf5000000|page`), which refuses non-blank pages.

## Custom OS / custom programs: what the chip and firmware allow (2026-11-26, research)

Answer: **custom programs are already proven** on this phone; a **custom OS is possible but can never make
calls**, because the cellular stack is inside the signed kernel image and runs on the same core.

### Already done (nothing new needed)

mocor recovery is a freestanding C program, ~1,500 lines, hardware-verified: display, keypad, SD/FAT32,
NAND read/erase/program, backlight, timer, PMIC/ADI, watchdog reboot. fpdoom and Retris run too. Three
ways to get code onto the CPU, all tested:

| Route | Writes flash? | How |
|---|---|---|
| USB | no | `spd_dump fdl <image> 0x80100000`, exec at +0x200 |
| SD boot | no | hold `*` `7` `0` at power-on (boot ROM) |
| Boot-menu key | boot0 + payload once | hold `0` at power-on → blocks 605+ |

Space for a payload: MMIRes blocks 605–636 = **4 MiB**, or chain-load any size from the SD card.

### Address map (measured from the dump)

| Image | Base | Size | ISA |
|---|---|---|---|
| boot1 | `0x80100000` (entry +0x200) | 158 KiB | Thumb-2 |
| ps / kernel | **`0x80a06000`** | 11.9 MiB code, data/heap to ~`0x81c00000` | ARM (`00f09fe5` vector) |
| MMI app ("user img") | **`0x88000000`** | 11.5 MiB | Thumb-2 |

- Kernel base derived from the known patch site: file `0x1391cc` ↔ `0x80b3efcc`.
- App base confirmed by pointer-table consistency: 143 runs of ≥8 consecutive Thumb function pointers
  resolve inside the image against base `0x88000000`, versus 13 against `0x80000000`.
- The app sits 128 MiB above the kernel, so `0x88000000` is a **virtual** address: the kernel runs an MMU
  (`MMU_DmaCacheSync`, `pgd_base_addr != DEFAULT_TTB`). Confirmed 2026-11-26 by measuring DRAM at
  **64 MiB** (`0x80000000`–`0x84000000`), so `0x88000000` is not physical memory at all. Our own
  payloads run with the MMU off at `0x80100000`.

### The blocker: the protocol stack is in the kernel, on the Cortex-A7

`10_ps_kernel.bin` is not a bare RTOS. It contains the whole GSM/LTE stack, by source path:

```
PS/stack/nas/emm/src/control/nam/nam.c      PS/stack/nas/plm/src/plm_lte_if.c
PS/stack/las/rrc/as_ue/src/control/...      PS/stack/las/rrc/.../pal/pal_sci_adx.c
```

plus ESM/EMM/GMM/RLC/CC handlers, the audio HAL (`audio_dai_vbc.c`, `apm_codec.c`, `_SPRD_CODEC_*`),
phonebook, BMP decoder — 1,081 distinct `.c` filenames in assert strings.

So **replacing the AP firmware means losing cellular entirely.** Reimplementing an LTE NAS/RRC stack is
not a realistic goal.

### Other cores (static partitions, from the boot1 table at file `0x24410`)

Record = `{u32 flags, u32 start_block, u32 num_blocks, u32 id}`; flags `0x100` = raw static, `0x001` = FTL.

| Blocks | Size | Content |
|---|---|---|
| 4–11 | 1 MiB | id `0x10000002` |
| 13–20 | 1 MiB | id `0x10000006` |
| 21–45 | 3.1 MiB | DSP firmware: `V1GGE_Bugid__990513_`, `versionTD1.0001` |
| 46–107 | 7.75 MiB | second DSP/PHY image |
| 108–115, 116–123 | 1 + 1 MiB | **Cortex-M4** firmware: `cm4-assert`, `flush_wcn_log` (WCN = BT/FM), `PSEUDO_ATC: AP_SEND_CMD_AT_…` |
| 124 | 0.12 MiB | `hw_ver00`/`hw_ver02` records |

So the radio PHY is on DSPs and connectivity on a CM4, but the stack that drives them is AP-side.

### Route A — bare-metal OS (no cellular)

RAM budget: **64 MiB** at `0x80000000`–`0x84000000` (measured, see below), of which recovery uses the
bottom 16 MiB, so ~48 MiB is free.

What you already have: LCD, keypad, NAND, SD/FAT, backlight, timer, ADI/PMIC, reboot.
What a real OS still needs, all with register knowledge recoverable from the kernel dump:

- **audio** — the highest-value gap. fpdoom's `ums9117/` has **no** audio driver. The kernel has the VBC/codec
  driver (`audio_dai_vbc.c`, `apm_codec.c`, `_SPRD_CODEC_Open`) to work from.
- interrupt controller + timer tick (for pre-emption), MMU/caches (currently off, so everything is slow)
- USB device, camera, RTC, vibrator, charger control, BT/FM via the CM4

Verdict: feasible, and the honest target is a **handheld-computer OS** — games, media, tools, SD-card apps —
not a phone.

### Route B — keep the signed kernel, replace or extend the MMI app (keeps cellular)

The kernel's app check is already patched open, and an unsigned app boots (the one-letter MMI change).
So the app slot is ours. The problem is the interface:

- The app is **statically linked** against the kernel at absolute addresses. There is **no import table** —
  searched for one and every candidate run of "pointers" turns out to be 16-bit data (font/Unicode tables),
  not a pointer array.
- `bl` reaches ±16 MiB and the gap is 128 MiB, so every kernel call is indirect through a literal pool.
  The ABI is therefore a large set of fixed absolute entry points, recoverable only by disassembly.
- The 1,081 `.c` filenames and assert strings make that tractable (each assert names its function's file),
  but a full replacement app is a very large job.

Verdict: the only route to a custom OS that can still place a call — and the realistic form is
**incremental**: patch and hook the stock app, adding code in free space, rather than rewrite it.

### Open / next steps

- ~~**Measure DRAM.**~~ ✅ **done, verified on hardware 2026-11-26: 64 MiB.** mocor recovery v0.4's
  "Memory test" (aliasing probe from the scratch cell at `0x80200000`, targets doubling from +16 MiB to
  +256 MiB, each hit confirmed in both directions, data aborts caught by `mem_guarded()` in
  `recovery/start.S`) reported `aliases at 0x84200000`, i.e. `0x84200000` reads back the cell written at
  `0x80200000`, so **DRAM is 0x80000000–0x84000000**. That matches the published 64 MB spec, and it
  settles two things:
  - the MMI app's `0x88000000` is **confirmed MMU-virtual**, since physical DRAM ends at `0x84000000`;
  - **Route A's RAM budget is ~48 MiB free.** mocor recovery uses `0x80100000` (image), `0x80400000`
    (BSS/framebuffer), `0x80800000`/`0x80900000` (buffers) and `0x80e00000`/`0x80f00000` (stacks), all
    under 16 MiB, leaving `0x81000000`–`0x84000000` untouched.
  Run over USB (`flashtest/stepR_usb.sh`), so nothing was flashed to measure it.
- **Audio driver** is the single change that most expands what Route A can be: see the next section,
  which locates the stock driver and its registers.
- Confirm whether the CM4 WCN firmware can be loaded and talked to from our own code (gives BT/FM without
  the AP stack).

## Audio: locating the codec in the kernel (2026-11-26, research, offline)

Audio is the biggest missing driver for anything bare-metal (fpdoom's `ums9117/` has none). This maps
where the stock driver lives and which registers it touches. **Nothing is written or tested on hardware
yet; no driver exists.**

### Method: resolve literal pools, don't scan words

Scanning the image's 32-bit words for "peripheral addresses" does not work - ARM and Thumb instruction
encodings swamp the MMIO range. `0x28010000` appears 24,219 times in the kernel, as `cmp` with cond=CS,
not as an address. `research/litpool.py` resolves the PC-relative literal pools instead (ARM
`LDR Rt,[PC,#imm]`, Thumb T1 `0x48xx` and T2 `F8DF/F85F`), which yields the constants the code really
loads. After that filter the known peripherals appear exactly where they should: `0x20800000` LCDC,
`0x70b00000` SPI1, `0x402e0000` AON APB, `0x40230000` timer, `0x402a0000` pin control, `0x40600000` ADI.

Only 2,637 of the sites are ARM: **the kernel is overwhelmingly Thumb-2**, and only the vector table and
early startup are ARM.

### The codec is the PMIC's: SC2720

The firmware names its own source path:

```
chip_drv/chip_module/audio/codec/sprd/ana/sc2720/sprd_codec_state_v0.c
```

**SC2720** is the PMIC (same sc27xx family whose ADC is in mainline Linux as the `sc27xx` IIO driver). So
the analog audio path is inside the PMIC and is reached over **ADI**, the same serial bus
`recovery/hw.c` already drives for the backlight (`0x406081b8`) and the watchdog (`0x40608040`).

### Audio code blocks (file offsets in `extracted/partitions/10_ps_kernel.bin`)

vaddr = file offset + `0x80a05e00`.

| File offsets | Anchor |
|---|---|
| `0x000800`–`0x001400` | `sprd_vbc_switch_arm_ctl` (VBC, the digital side) |
| `0x01c400`–`0x01d000` | second codec block |
| `0x02e000`–`0x032000` | `sprd_codec_state_v0.c` (SC2720 analog codec) |
| `0x253fc6`–`0x2541c4` | `audio_api.c` |
| `0x2a9ff8` | `audio_nv_arm.c` |

Other audio source names present, not yet located in code: `audio_dai_vbc.c`, `audio_hal.c`,
`apm_codec.c`, `apm_express.c`, `audio_old_api.c`, `layer1_audio_codec.c`, `audio_nv_dsp.c`.

### Registers these blocks load

> **Superseded.** This was the first pass, before attribution was checked. It is kept only to show what
> the raw scan said; the authoritative list is "Audio registers, graded by how far the code is from an
> anchor" below, and three of the rows here are withdrawn. Read that table, not this one.

123 code sites load an address in `0x406086xx`-`0x40608exx`. Grouped by the block doing the loading:

| Register | Loaded by | Block | Status |
|---|---|---|---|
| `0x40608e24` | x11 | VBC block | ✅ anchored audio |
| `0x40608c00` | x5 | VBC + SC2720 blocks | ✅ anchored audio (two paths) |
| `0x4060804c`, `0x40608050` | x1 each | VBC block | candidate, same TU |
| `0x40608700`, `0x40608800`, `0x40608d34` | x1 each | SC2720 codec block | candidate, same TU |
| `0x40608a20` | x13 | "second codec block" | ❌ **withdrawn** - not audio |
| `0x40608e0c` | x12 | "second codec block" | ❌ **withdrawn** - not audio |
| `0x40608c08` | x2 | "second codec block" | ❌ **withdrawn** - not audio |
| `0x402b1000`, `0x402e1000` | x1 each | clock/APB enables | candidate |

The "second codec block" (file `0x01c400`) was never anchored to an audio string - it was picked for
register density, which is not evidence. See the retraction below.

### How much is public

Partial, so this is **not** a straight driver port:
- Mainline Linux has the Spreadtrum *platform* side in `sound/soc/sprd/`: `sprd-pcm-dma.c` (audio DMA,
  link-list mode) and `sprd-mcdt.c`. Useful for the DMA plumbing.
- Mainline supports the SC2720 PMIC family, but only its ADC (`sc27xx` IIO), not its audio codec.
- The SC2720 **codec register map is not in mainline**; it lives in Unisoc vendor Android trees. Either
  find one, or finish the map from this image.

### The accessor pattern, and the ADI entry points (2026-11-26, `research/codecmap.py`)

The analog-die drivers are built from **tiny read-modify-write stubs, one per bit or field**, each going
through `adi_phy.c`'s locked accessors:

```
push {r4,lr}; ldr r4,=<reg>; mov r0,r4; bl ADI_read(reg)
orr|bic|and r1, r0, #<mask>
mov r0,r4; pop.w {r4,lr}; b.w ADI_write(reg,val)
```

- `ADI_read` = **`0x80c82ae4`**, `ADI_write` = **`0x80c82b10`** (reg in r0, value in r1). Both take a
  lock and assert `ADI_IS_Analogdie_reg(addr)` — `adi_phy.c` lines 102 and 146.
- So `(register, operation, mask)` comes out mechanically: a stub reaching `ADI_write` SETs, CLEARs or
  MASKs; one returning after the `and` is a bit TEST.

**Attribution rule (learned the hard way, see the retraction below): a register counts as audio only if
the code touching it is anchored by an audio source-file or identifier string.** Density of
`0x40608xxx` accesses is not evidence. Anchored audio regions, by file offset:

| File offsets | Anchor |
|---|---|
| `0x000bc8`–`0x000e3c` | `sprd_vbc_switch_arm_ctl` |
| `0x02e1fa`–`0x02e306` | `_sprd_codec_ap_dc_calibration` |
| `0x02fbac`–`0x03083a` | `sprd_codec_state_v0.c`, `chip_drv/…/ana/sc2720/sprd_codec_state_v0.c` |
| `0x0ebb98`–`0x0ec230` | `audio` |
| `0x253fc6`–`0x254924` | `audio_api.c`, `AUDIO_Get_PhoneInfo` |
| `0xa79cb0` | `TB_VBC_AFIFO_ERR_INT` |

(Re-derive with `research/litpool.py --anchor 'aud|codec|vbc|apm|dai'`; the NAS `msg_codec` paths and
`wl1c_gapManager.c` / `dmwggapmanage.c` are false positives of that regex.)

### Audio registers, graded by how far the code is from an anchor

| Register | Operation | Distance from anchor | Confidence |
|---|---|---|---|
| `0x40608e24` | CLEAR `0x1f0` | **inside** the VBC anchor | **certain** |
| `0x40608e24` | SET `0x8000` | +`0x10a` (VBC) | high — same function |
| `0x40608e24` | TEST `0x200` | +`0x2d8` (VBC) | high |
| `0x40608c00` | read | +`0x38e` (VBC) **and** +`0xb96` (sc2720) | high — two independent anchors |
| `0x4060804c` | SET `0x9` | +`0x14c` (VBC) | plausible, same TU |
| `0x40608700`, `0x40608800` | read | +`0xbe8`…+`0xd86` (sc2720 state) | **certain** - codec bank bases (see codec state below) |
| `0x40608d34` | read | +`0xba8` (sc2720 state) | **not audio** - vddusb voltage register |

So `0x40608e24` is the VBC-side control/status register, and `0x40608c00` a status register read from
both audio paths. Everything else is a candidate, not a finding.

### Retraction: the `0x40608c08` "audio enable" claim was wrong

An earlier version of these notes said `0x40608c08` bits `0x40` and `0x80` are the audio module enables
and that bring-up starts with `0x40608c08 |= 0xc0`. **That is withdrawn.** Those SETs, and the whole
`0x40608a20` (11 stubs) and `0x40608e0c` (9 stubs) maps, came from the block at file `0x01c400`, which
I picked for its register density and labelled "codec-b" without anchoring it. Checking it:

- it references **`diag.c`**, no audio string;
- its argument is bounds-checked to `6000`–`9700` and clamped to 18 steps — **millivolts**, and one of
  its helpers (`0x80ddbb3a`) enables an analog block and reads a 9-bit value.

That is an ADC / analog measurement path, not audio.
**Update (corrected twice):** the codec's clock gate is in AON APB register 0 ("The audio enable gate" below), and the codec *does* use `0x40608c08` - **bit `0x10`**, set by `PWR_S` through an address computed from `0x40608c14` that no literal scan could see ("The codec state machine" below). Only bits `0x40` / `0x80` are ruled out.

What survives from that work, because it is independent of the mislabelled block:
- the accessor pattern and the two ADI entry points above;
- `0x40608c08` is an analog-die **enable register, only ever SET**, one bit per subsystem — kernel-wide:
  `0x2` (`0x80be1cf6`), `0x4` **watchdog**, `0x8` (`0x80a3269a`), `0x20` (`0x80c5f40a`), `0x40`
  (`0x80ddbb3e`, the charger helper), `0x80` (`0x80a2e2d6`), `0x200` (`0x80a2e2c4`, `0x80a2e474`).
  Bit `0x4` for the watchdog is exactly what `recovery/hw.c`'s hardware-proven `wdg_reset()` sets, which
  validates the extraction method even though it does not validate the audio attribution.

### Call-graph attribution, and where static analysis runs out (2026-11-26)

Thumb-2 `BL` decoding gives 334,350 call sites. Approximating function entries by the set of BL targets
(60,381 functions, 210,595 edges) and taking a call site's enclosing function as the largest entry below
it is cheap and good enough for reachability.

**Better anchoring.** Matching only source *filenames* and bare identifiers missed most audio code: the
driver's log strings are format strings. Widening to any string matching `aud|vbc|dai|sprd_codec|
apm_codec` (minus the `msg_codec` / `gapManager` false positives) gives **62 anchored audio functions**,
including:

| Function | Anchor string |
|---|---|
| `0x80a06c34` | `sprd_vbc_switch_arm_ctl` |
| `0x80a31a40` | `[AUDDRV][SPRD][SRC] __sprd_codec_fs_setting: da=%d; ad=%d; tick=%d` |
| `0x80a31b6e` | `[__sprd_codec_level_to_gain] mode=%d; gain_level=%d; real gain=0x%x` |
| `0x80a327dc` | `[xxxx][drv] runscript _sprd_codec_ap_drvregdbg_and(0x%08x,0x%08x,0x%08x)` |
| `0x80a33f68`, `0x80a3404a` | `_sprd_codec_ap_dc_calibration` |

So sample-rate setting, gain mapping and DC calibration are all located by name.

**`0x40608c08` is confirmed not audio.** Reverse reachability from each of its setter stubs:

| Bits | Stub | Functions that reach it | Anchored-audio among them |
|---|---|---|---|
| `0x40`+`0x80` | `0x80a22afa` | 9 | **0** |
| `0x80`+`0x200` | `0x80a2e2c2` | 8 | **0** |
| `0x2` | `0x80be1cee` | 7 | **0** |
| `0x8` | `0x80a3267e` | 1 | **0** |
| `0x4` | `0x80e58b98` | 29,498 | 59 (meaningless) |
| `0x20` | `0x80c5f408` | 29,498 | 59 (meaningless) |

The two bits audio can reach are reachable from half the kernel, so reachability says nothing about
them; the rest are reachable from under ten functions, none of them audio. That is positive evidence
for the retraction above, not just absence of evidence.

Also softened: bit `0x4` was called "the watchdog bit" because `recovery/hw.c`'s working `wdg_reset()`
sets it. Its one caller anchors to `PS/stack/las/l2/mac_hh/mac_hh.c`, so it is a **shared analog-die
enable** that the watchdog path happens to need - not watchdog-specific. Bit `0x40`'s second setter
(`0x80ddbb3e`) anchors to `wl1c_rfic.c`, so the earlier "charger" guess for that helper is also
unproven; what is solid is only that neither is audio.

**New attributed register:** `0x40608c14`, one hop from the `chip_drv/…/ana/sc2720/…` anchor.

### The kernel's scatter table and compressed RW data (2026-11-26, `research/scatter.py`)

The kernel carries an armlink `Region$$Table` of `{load, exec, size, handler}` records — the same format
as boot0's at `0xd29c` — at file **`0xb7fc14`–`0xb7fcc4`**, referenced from `__scatterload` (file
`0x317dae`, `0x317f26`). Three handlers: `0x81451d88` decompress, `0x81451dec` copy, `0x81451e08` zero.

| Load (image) | Exec (RAM) | Size | Handler |
|---|---|---|---|
| `0x815af270` (file `0xba9470`) | `0x81750000`–`0x817cedf8` | `0x7edf8` | **decompress** (RW data) |
| `0x815e0f74` | IRAM `0x0`–`0x176c` | `0x176c` | copy |
| `0x815e26e0` | IRAM `0x176c`–`0x1838` | `0xcc` | copy |
| — | `0x80000000`, `0x80874000`, `0x8087a000`, `0x8088a000`, `0x81650000` | various | zero |
| — | `0x817cedf8`–`0x81f17590` (7.3 MiB BSS) | `0x748798` | zero |
| — | `0x83fe0000`–**`0x84000000`** | `0x20000` | zero |
| — | IRAM `0x1838`–`0x19a4` | `0x16c` | zero |

- **The RW data is compressed**: `0x31d04` bytes in the image expand to `0x7edf8`. The decompressor is
  armlink's LZ77 variant, ~25 Thumb-2 instructions, translated exactly in `scatter.py`. Verified two
  independent ways: the output is exactly `0x7edf8` bytes, and the input consumed ends 4 bytes
  (alignment) before the next region's load address.
- **The kernel's own memory map ends at exactly `0x84000000`**, an independent confirmation of the
  64 MiB measured on hardware.

**Correction.** The previous version of these notes said the orphan tables at file `0xb7c954`,
`0xba1540`, `0xb699f8`, `0xb90fd8` were unreferenced because they sit in RW data copied to RAM. That
was wrong: RW starts at file `0xba9470`, so all four are in **read-only** data at their file-derived
addresses. Decompressing RW and searching it found no pointer to them either; they remain unexplained.

### What the decompressed RW data gives

105 analog-die register addresses live in RW data — invisible to any scan of the image until it is
decompressed. Two structures account for most of them.

**1. The SC2720 regulator table** (`research/regulators.py`): 15 named descriptors of 92 bytes at RAM
`0x8177bab0`. All 15 defaults fall inside their own `min .. min + mask·step` range, and the values are
physically sensible (SIM/SD 3.0 V, USB 3.3 V, camera IO/RF 1.8 V, camera core 1.2 V):

| Regulator | Power-down reg / bit | Voltage reg / mask | Range | Default |
|---|---|---|---|---|
| dcdcgen | `0x40608c1c` / `0x80` | `0x40608c54` / `0xff` | 1300–4487 mV, 12.5 mV | 1850 |
| vddcamcore | `0x40608ca4` / `0x1` | `0x40608ca8` / `0x3f` | 800–1587 | 1200 |
| vddwcn | `0x40608cac` / `0x1` | `0x40608cb0` / `0x3f` | 800–1587 | 1200 |
| vddcamio | `0x40608c8c` / `0x1` | `0x40608c90` / `0x3f` | 1400–2187 | 1800 |
| vddsdcore | `0x40608d00` / `0x1` | `0x40608d04` / `0x7f` | 2000–3587 | 3000 |
| vddsim0 / 1 / 2 | `0x40608cc0` / `ccc` / `cd8`, `0x1` | `+4`, `0x7f` | 1613–3200 | 3000 |
| vddusb | `0x40608d30` / `0x1` | `0x40608d34` / `0x7f` | 2100–3687 | 3300 |
| vddcama | `0x40608ce0` / `0x1` | `0x40608ce4` / `0x7f` | 1613–3200 | 2800 |
| vddsdio | `0x40608d0c` / `0x1` | `0x40608d10` / `0x7f` | 1613–3200 | 3000 |
| vddrfa1v8 | `0x40608c94` / `0x1` | `0x40608c98` / `0x3f` | 1400–2187 | 1800 |
| dcdcwpa | `0x40608c60` / `0x1` | `0x40608c64` / `0x7f` | 400–3575, 25 mV | 3400 |
| vddwifipa | `0x40608d1c` / `0x1` | `0x40608d20` / `0x7f` | 2100–3687 | 3300 |
| vddemmccore | `0x40608cf4` / `0x1` | `0x40608cf8` / `0x7f` | 2000–3587 | 3000 |

Power-down bit set = regulator off. `0x40608d70`/`d74`/`d78`/`d6c` are sleep-mode controls (one bit
per regulator), `0x40608d50` a shared trim register. **For Route A this is the map for powering SD,
USB, SIM and camera rails.** There is no audio regulator in it: the codec's supply is internal to the
codec block.

**2. The SC2720 codec state** at RAM `0x817884e0`, used by 46 code sites that all sit in one span
(`0x80a35410`–`0x80a37108`) bracketing the `sprd_codec_state_v0.c` anchor — attributed by
construction, not by density:

```
0x817884e4  0x40608700, 0x40608800     analog-die codec register bank bases
0x8178850c  state names: OFF_S PWR_S SLP_S COMM_ON_S ON_STOP_S AD_S LIN_REC_S DA_S DA_CLK_S
            DAC_LIN_S MIX_S HP_POP_S LOUT_HP_S MUTE_S CLOSE_WAIT_S
0x81788548  u8 enable flag
0x8178854c  0x40000000                 pointer to the AP-side codec register block
```

- `0x40608700` / `0x40608800` are **bank bases**: individual analog registers are base + immediate
  offset, which is why the anchored code only ever appeared to "read" them in a literal scan.
- The state names are the codec's power state machine; playback runs
  `PWR_S → COMM_ON_S → DA_CLK_S → DA_S → DAC_LIN_S → MIX_S → HP_POP_S → LOUT_HP_S`.
- **The AP-side block is at `0x40000000`** (`research/codec_ap.py`). Nothing stores to the pointer
  slot — no direct store in the codec code, no literal reference to `0x8178854c` anywhere — so the
  static initializer is what runs. (A store via an arithmetically computed base can't be fully
  excluded this way.) Only one other site in the image loads `0x40000000` at all, and as a literal that
  is as likely the bit mask `1<<30`, so it is not a shared peripheral. Offsets used:

  | Register | Accesses |
  |---|---|
  | `0x40000008` | 6× set/clear |
  | `0x4000000c` | set/clear, field `0xf`, write |
  | `0x40000010`, `0x40000018`, `0x40000038`, `0x4000003c` | write |
  | `0x40000014` | set/clear (bit `0x8`), write |
  | `0x4000001c` | set/clear |
  | `0x40000020` | **status**: tests of `0x3`, `0x4`, `0x8`, `0x10`, `0x20` |
  | `0x40000024`, `0x40000028` | set/clear bits `0x1`, `0x2`; `0x28` also tests `0x2` |

  Some set/clear masks are loaded before the struct literal and the parser misses them; read those
  functions by hand before relying on a mask.

### The audio enable gate - found, and it was never in `0x40608c08`

`0x80a36b36` in the codec code writes **`0x60000` to `0x402e1000` to enable and to `0x402e2000` to
disable**, then records the flag at `0x81788548`. `0x402e0000` is the AON APB block, and on Spreadtrum
`+0x1000` / `+0x2000` are the **SET / CLR aliases** of a register: so this sets or clears **bits 17–18
of AON APB register 0**. That is the codec's clock/enable gate. The SET/CLR alias form is also the safe
way to drive it - it cannot disturb the other bits in that register.

### Grading update

| Register | Was | Now |
|---|---|---|
| `0x40608700`, `0x40608800` | plausible, same TU | **certain**: codec analog bank bases (in the codec state struct) |
| `0x40608d34` | plausible, same TU | **not audio**: vddusb voltage register |
| `0x40000000` + `0x08`…`0x3c` | — | **certain**: codec AP-side block (state struct pointer) |
| AON APB reg 0 bits `0x60000` | — | **certain**: codec enable gate (`0x402e1000` / `0x402e2000`) |

### The codec state machine and its power-up sequence (2026-11-26, `research/codecseq.py`, `codecstates.py`)

**Register helpers.** `sprd_codec_state_v0.c` writes registers through two read-modify-write helpers:

| Helper | Does |
|---|---|
| `0x80a327dc(set, reg, bits)` | `set ? reg \|= bits : reg &= ~bits` |
| `0x80a32806(reg, val, mask)` | `reg = (reg & ~mask) \| (val & mask)`; if `reg − 0x40608700 ≤ 0xff` over ADI, otherwise a plain MMIO write - so **the analog codec bank is the 256 bytes at `0x40608700`** |

Bank addresses come from the codec state struct (`ldr r6,=0x817884dc; ldr r1,[r6,#8]` → `0x40608700`;
then `adds r1,#off`), so `codecseq.py` evaluates each call's arguments with loads through the
decompressed RW image. It maps the analog bank field by field (`0x40608700`-`0x4060875c`,
`0x40608800`-`0x40608838`); most accessors are `field(on)` setters whose on/off comes from the caller.

**MOCOR runs on ThreadX.** `0x81096d2e` (`threadx_os.c`) asserts a thread context and sleeps: it is the
`SCI_Sleep`-style OS sleep the codec calls between steps (units likely ms).

**The state machine.** A table of exactly 15 Thumb function pointers at `0x814e02f8` (image) is the
handler table, in the same order as the 15 state names at `0x8178850c`. `0x80a35410` is `set_state(st)`:
it asserts `st<MAX_S`, logs `"[AUDTICK] set st=%s %d"` and stores the previous and new state. The
machine is **ticked**: a ThreadX timer (`0x810973da` change / `0x81097604` activate, callback
`0x80a36715`) re-runs the current handler, and a handler can re-arm it to wait N ticks. Requests live
in a BSS struct at `0x81b43cac`: fields `+0x0c`…`+0x2c` hold `1` / `2` (open / close requests), `+0x54`
the current state, `+0x58` the previous one, `+0x5c` a per-state step counter.

| # | State | Handler | # | State | Handler |
|---|---|---|---|---|---|
| 0 | OFF_S | `0x80a35490` | 8 | DA_CLK_S | `0x80a35b6e` |
| 1 | PWR_S | `0x80a35510` | 9 | DAC_LIN_S | `0x80a35cd6` |
| 2 | SLP_S | `0x80a355ae` | 10 | MIX_S | `0x80a35d60` |
| 3 | COMM_ON_S | `0x80a3560a` | 11 | HP_POP_S | `0x80a35eec` |
| 4 | ON_STOP_S | `0x80a3587a` | 12 | LOUT_HP_S | `0x80a360fa` |
| 5 | AD_S | `0x80a359de` | 13 | MUTE_S | `0x80a361f2` |
| 6 | LIN_REC_S | `0x80a35a6c` | 14 | CLOSE_WAIT_S | `0x80a3582c` |
| 7 | DA_S | `0x80a35b08` | | | |

`OFF_S` goes to `PWR_S` when `req+0x2c` or `req+0x0c` is `1`. The step-*down* chain is visible directly
(`LOUT_HP → CLOSE_WAIT`, `HP_POP → MIX → DAC_LIN → DA_CLK → DA → SLP`); the step-up transitions go
through `0x80a354b6` / `0x80a355e0`, not yet read.

**`PWR_S` power-up, read by hand** (one step per tick, step counter `req+0x5c`):

| Step | Action |
|---|---|
| 0 | `0x40608c08 \|= 0x10` - **codec power** (`0x80a3221a`; the address is computed as `0x40608c14 − 0xc`) |
| 1 | unless `*0x8177b854` (a global "already initialised" flag): pulse `0x40608c14` bits `0x3100` (set, ~10-iteration busy wait, clear), then pulse **AON reset register** bits 18-19 (`0x402e1008` = `0x80000`, `0x40000`; wait; `0x402e2008` = same) - `0x80a3219e`; wait 5 ticks |
| 2 | AON enable gate (`0x402e1000 = 0x60000`), `0x40000014 \|= 0x8` (`0x80a3218c`); `fs_setting` (`0x80a31a40`, contains `sleep(12)`); **`analog_power(1)`** (`0x80a32134`); wait 5 ticks |
| 3 | mark powered, `→ SLP_S` |

Power-down: `analog_power(0)`, then `→ OFF_S` (the `0x40608c08` off-branch is a no-op).

- AON APB register `+0x8` is the **reset** register: recovery's keypad code (from fpdoom) pulses its own
  bit there through the same aliases with the comment `/* reset */`. So the codec has an enable (reg
  `+0x0` bits 17-18) and a reset (reg `+0x8` bits 18-19).
- `analog_power(1)` = `0x80a36bfa(1)`, `0x80a34472(1)`, `0x80a31f4c()`, tail `0x80a31a2e`; off =
  `0x80a34472(0)`, `0x80a36bfa(0)`. Not yet expanded.
- The output enables appear in `LOUT_HP_S` (`0x80a3686e`: set `0x40608724` bit `0x2`, write `0x40608708`,
  set `0x40608728` bit `0x80`, set `0x40608724` bit `0x20`, …) - candidates, not yet read by hand.

**Tool limit.** `codecstates.py` walks a callee linearly, so both sides of an `if (on)` appear: e.g.
`analog_power(1)` and `analog_power(0)` print the same superset. Anything feeding hardware must be read
by hand first, as `PWR_S` was above.

**Correction to the retraction section.** It said no anchored audio code touches `0x40608c08`. Wrong:
`PWR_S` sets **bit `0x10`** there, through an address computed from `0x40608c14`, which no literal scan
could see. What stands is narrower: bits `0x40` / `0x80` are not audio. Also explained now: bit
`0x200` is set by recovery's own backlight init (fpdoom's, `adi_or(0x40608c08, 0x200)` in
`recovery/hw.c`), so it belongs to the backlight path.

### The analog power-up, resolved (2026-11-27, `research/codecpath.py`)

`analog_power(on)` (`0x80a32134`) is `0x80a36bfa(on)` (AP block) + `0x80a34472(on)`; its other two calls
(`0x80a31f4c`, `0x80a31a2e`) are empty stubs (`bx lr`). `0x80a34472` names itself in its log string:
**`__sprd_codec2720_ap_en`**. `0x80a36bfa(1)` sets up the AP block and ends in `0x80a36b62`
(`+0x10 = 0x100, +0x14 = 0x8`) - the values the Audio gate probe read on hardware.

`codecpath.py` follows one concrete path: branches are taken only when their inputs are known, and the
walk stops (saying so) when they aren't. Read-change-writes are simulated from register state **measured
on hardware**. For `__sprd_codec2720_ap_en(1)` it resolves every branch:

```
0x40608718 |= 0x4000, |= 0x1000, pulse 0x400, |= 0x200, |= 0x100
0x4060873c |= 0x40, pulse 0x20, pulse 0x1
0x4060877c  = 0xd
0x40608838 |= 0x10, |= 0x2, |= 0x1
0x40608700 |= 0x1000, |= 0x800, |= 0x400, &= ~0x4
0x40608720  = 0x3000
0x40608700 |= 0x2000
```

| Register | Result | Powered default | Assuming 0 (first run) |
|---|---|---|---|
| `0x40608700` | `0x3c00` | `0x2004` | `0x3c00` |
| `0x40608718` | `0x5300` | `0x0400` | `0x5300` |
| `0x40608720` | **`0x7240`** | `0x5240` | `0x3000` |
| `0x4060873c` | **`0x0044`** | `0x0025` | `0x0040` |
| `0x4060877c` | **`0x020d`** | `0x0204` | `0x000d` |
| `0x40608838` | `0x0013` | `0x0000` | `0x0013` |

The results are simulated from the **powered-on defaults measured on hardware** (Codec power probe),
which `PWR_S` reaches by setting the power bit before `analog_power()` runs. The first run assumed the
banks start at 0; three results changed once the real defaults were known. `0x4060873c` shows why it
mattered: the "pulses" on bits `0x20` and `0x1` (set, then clear) switch *off* bits that are on by
default.

- **Path condition:** one branch depends on the global `0x8177b868`. It is written only by the headset
  module (`0x80adf2a4`, string `"headset: retry time is %d adc_mic_average=..."`), which stores its `on`
  there: it means "headset path active". It is 0 with nothing in the jack - the speaker case - which is
  the variant the walker took (its RW initial value is also 0).
- ~~**Caveat:** assumes the banks start at 0.~~ Settled on hardware: they don't; see above.

**Complete power-up so far:** `PWR_S` steps 0-2 (`0x40608c08 |= 0x10`; reset pulses; AON gate +
`0x40000014 |= 0x8`; `fs_setting`) then this. Still missing for sound: the step-up into the playback
states (`DA_CLK_S` … `LOUT_HP_S`: DAC clock, DAC, mixer, anti-pop, line-out/speaker enable) and where
the samples go.

### The whole state machine, simulated (2026-11-27, `codecpath.py --machine`)

`codecpath.py --machine OFF_S 0xc=1` ticks the real handlers with a playback request (`req+0x0c = 1`).
Memory starts in its boot state (RO image, RW initializer, zero-init BSS), the walk's own stores
persist between ticks, MMIO and the analog die are simulated from the values measured on hardware, and
AON SET/CLR aliases are modelled. It runs `OFF → PWR (4 ticks) → SLP → DA → DA_CLK → DAC_LIN → MIX →
HP_POP → LOUT_HP → MUTE → COMM_ON → ON_STOP` and settles, with no unresolved branch. Two outputs match
hardware exactly: `0x40608c08 = 0x4316` (Codec power probe) and AON reg 0 `= 0xf417e500` (Audio gate
probe). End state: AP block `+0x08 = 0x180`, `+0x0c = 0x80b0`; AON gate on; analog `0x700 = 0x3c00`,
`0x718 = 0x5300`, `0x720 = 0x7240`, `0x72c = 0xff0f`, `0x73c = 0x0044`, `0x77c = 0x020d`, `0x838 = 0x13`.

**But no output is enabled:** with only `req+0x0c` set, the playback states clear the output bits.
The output devices are separate requests (`req+0x18`, `+0x1c`, `+0x20` - not yet identified). The
loudspeaker goes through an **external amplifier**: `0x80a32780` is `[extpa][codec_pa_ctl] id, en` and
calls `0x80a39c3a(en)`, which checks `0x80a3a008()` and then calls `0x80a38d24(0, en)` or
`0x80a38c52(0x1f, en)` - probably a GPIO driver. Not yet read.

**Parked** (2026-11-27): the project goal is an SDK for apps inside the stock OS (Route B), where apps
use MOCOR's own audio API. Codec bring-up is only needed for a bare-metal OS (Route A).

### Next steps

1. **Read, don't write: confirm the enable gate.** ⏳ Implemented in mocor recovery v0.4.1: Phone info
   shows `AON reg0: 0x... aud N`, captured as the first statement of `main()`, before any of our own
   init sets bits there. Awaiting a hardware run. Known so far:
   - In download mode (`dump/402e0000.bin`) it reads `0xf411e400`, bits 17-18 = **0**: codec off, as
     expected from the boot ROM.
   - Recovery itself already uses `0x402e1000` as the write-1-to-set alias of this register (keypad
     `0x100`, NAND `0x100000`, fpdoom's SD init `0x10000`, `0x400`), which independently confirms the
     SET-alias reading of the codec's `0x402e1000 = 0x60000`. None of that code touches bits 17-18.
   - ✅ **On hardware (2026-11-26), after boot0: `AON reg0: 0xf411e400 aud 0`** - bit-for-bit the same as
     the download-mode dump. boot0 leaves this register alone and the codec is off when recovery starts.
2. **Do not read `0x40000000` until the gate is on.** An access to a block whose clock is gated can
   stall the bus - this project already hit exactly that with the LCD (see "Backup to SD", pitfall 2).
   ⏳ Implemented as mocor recovery v0.5 "Advanced › Audio gate probe": SET alias
   (`0x402e1000 = 0x60000 & ~before`), 1 ms, read `0x40000000`-`0x4000003c` under `mem_guarded()`, CLR
   alias with the same mask, and the register shown before / on / after. Disassembly checked: those two
   alias stores are the only hardware writes in the path.
   ✅ **On hardware (2026-11-26):**

   ```
   AON before 0xf411e500 aud 0      boot value 0xf411e400 + 0x100 (recovery's keypad_init, same alias)
   AON on     0xf417e500 aud 3      exactly +0x60000: bits 17-18 and nothing else
   AON after  0xf411e500 aud 0      restored exactly
   Read 16 words, no abort          and no stall
   ```

   | Offset | Value | | Offset | Value | | Offset | Value | | Offset | Value |
   |---|---|---|---|---|---|---|---|---|---|---|
   | `+0x00` | `0` | | `+0x10` | **`0x100`** | | `+0x20` | `0` (status: idle) | | `+0x30` | `0` |
   | `+0x04` | `0` | | `+0x14` | **`0x8`** | | `+0x24` | `0` | | `+0x34` | `0x18` |
   | `+0x08` | `0x780` | | `+0x18` | `0` | | `+0x28` | `0` | | `+0x38` | `0` |
   | `+0x0c` | `0x83f0` | | `+0x1c` | `0x120` | | `+0x2c` | `0x3` | | `+0x3c` | `0` |

   - **The SET / CLR alias semantics are confirmed on hardware**, and every bit in AON reg 0 that this
     project touches is now accounted for.
   - **The block is live**: varied values, not all-0 or all-`ffffffff`.
   - **Fingerprint:** `+0x10 = 0x100` and `+0x14 = 0x8` are exactly what the stock driver's init at
     `0x80a36b62` writes (`movw r1,#0x100; str r1,[P,#0x10]; movs r1,#8; str r1,[P,#0x14]`). Two specific
     non-zero values at the two offsets the driver initialises: strong evidence `0x40000000` is the block
     the driver programs.
   - Not shown: the block was deliberately never read with the gate *off* (stall risk), so this proves it
     works with the gate on, not that the gate is strictly required for reads.
3. ✅ State machine, handler table and `PWR_S` power-up mapped (above). ✅ `analog_power(1)` resolved
   (see "The analog power-up, resolved"). ⏳ Next: the step-up transitions (`0x80a354b6`, `0x80a355e0`)
   and the playback states' writes (`DA_CLK_S` … `LOUT_HP_S`) with `codecpath.py`.
   ⏳ mocor recovery v0.5.1 adds **Advanced › Analog codec dump** (read only): `0x40608700`-`77c`,
   `0x40608800`-`83c`, `0x40608c00`-`c14`, 16-bit, through a new bounded `adi_read_to()` (the existing
   `adi_read()` waits forever). Gives the cold, codec-off state to compare against the sequence.
   ✅ **On hardware (2026-11-27), from cold, codec off, `Timeouts: 0`:**

   | Register | Value | Reading |
   |---|---|---|
   | `0x40608700`-`0x4060877c` | all `0000` | analog codec bank |
   | `0x40608800`-`0x4060883c` | all `0000` | second codec bank |
   | `0x40608c00` | `a003` | |
   | `0x40608c04` | **`2720`** | **the PMIC's own part number** - a chip-ID register; confirms SC2720 and the ADI reads |
   | `0x40608c08` | `4306` | bit `0x10` (codec power) **0** ✓; bit `0x200` **1** ✓ (recovery's fpdoom backlight init sets it); bits `0x40`/`0x80` 0; also set: `0x2`, `0x4`, `0x100`, `0x4000` |
   | `0x40608c0c` | `0000` | bits `0x3` (`0x80a321f2`) off |
   | `0x40608c10` | `88c7` | bit `0x80` **1** ✓ (the same backlight init: `adi_or(0x40608c10, 0x80)`) |
   | `0x40608c14` | `0000` | reset-pulse bits `0x3100` idle |

   Every prediction about `0x40608c08` / `0x40608c10` made from the firmware and from recovery's own
   code holds. The all-zero codec banks are ambiguous: either every codec register resets to 0, or the
   banks sit behind the codec power bit (`0x40608c08` bit `0x10`, `PWR_S` step 0) and read 0 while it
   is off. Setting that one bit, re-reading, and clearing it would tell them apart.
   ⏳ mocor recovery v0.5.2 adds **Advanced › Codec power probe**: `0x40608c08 |= 0x10` as a
   read-change-write (other bits written back as read), 5 ms, read both banks, clear the bit if the
   probe set it. Disassembly checked: the only analog-die writes in `main.c` are these two, both to
   `0x40608c08` (`(before | 0x10) & 0xffff`, then `cur & 0xffef`).
   ✅ **On hardware (2026-11-27): the banks are gated by the power bit.** `c08 4306 → 4316 → 4306`
   (only bit `0x10` changed, restored exactly), `Non-zero: 21, timeouts: 0`. So the all-zero cold dump
   meant "unpowered", not "reset to 0". Powered-on defaults (21 non-zero, matching the phone's count):

   ```
   700 2004 842a 1206 e871   710 4800 0400 0400 0000   720 5240 0000 0000 1244
   730 0000 c815 0020 0025   740 0000 0000 0000 ffff   750 f800 00c0 2860 92a0
   760 0000 0000 0000 0000   770 0000 0000 0000 0204
   800-81c all 0000          820 0013 241a 0000 0000   830 0002 0000 0000 0000
   ```
4. Then a square wave out of the speaker. Read and log every register before writing any of them, and
   do not write a bit whose owner is unidentified: on this chip the same analog-die block holds the
   backlight, the regulators, an RF path and the watchdog's enable.

## App SDK, M0: what the stock OS offers an app (2026-11-27, offline)

Goal and milestones: PLAN.md, "Goal: an app SDK for the stock phone OS".

**Address mapping.** MMI app address = `0x88000000` + offset in `11_mmi_app.bin` (DHTB header at
`0x88000000`, code from `0x88000200`). Checked like the kernel's: 23.6% of strings have an absolute
pointer at this base, ~2% at ±4 KiB.

**Menu handlers are `void handler(void)`.** Each main-menu row `{menu_id, text_id, icon, icon2, handler,
0}` points at a short wrapper (mostly `0x880f69e0`-`0x880f6e20`) that opens its app and returns; many first
call a guard (`0x884d9dd6()`) and show a "not available" prompt instead. `0x880f6bb0`-`0x880f6bb6` are
empty handlers (`bx lr`) no row uses. One handler (`0x880f6b1a`) is just `movs r1,#0; b.w MMK_CreateWin`.

**`MMK_CreateWin(win_table, add_data)` = `0x885644e0`.** Called 661 times with `r0` = a static window
table; it fills a 0x18-byte create block (current applet from `0x880e741e()`, the table, the data) and
calls the real creator `0x880e7270`. `0x88564508` is the variant taking an applet handle first. The
code around it references `mmk_window.c` and asserts `PNULL != create_ptr`, `PNULL != new_win_ptr`.

**Window tables** are tag/value lists ending in `0xf030` (442 distinct tables decoded):

| Tag | Values | Meaning (by usage) |
|---|---|---|
| `0xf001` | 1 | message handler (Thumb pointer) |
| `0xf002` | 1 | window ID, `module << 16 \| n` |
| `0xf021` | 1 | title (text ID) |
| `0xf020` | 3 | softkeys: left, middle, right (text IDs) |
| `0xf01f` | 0 | a flag |
| `0xf009` | 2 | a control (type, control ID) |
| `0xf003` | 2 | ? |
| `0xf030` | 0 | **end** |

Minimal window: `f001 handler | f002 id | f021 title | f020 lsk msk rsk | f030` (9 words).

**Message handler.** 347 distinct window handlers. Candidates, by usage across all of them:

| Function | Evidence | Confidence |
|---|---|---|
| `0x880e75ae` = `MMK_CloseWin(win_id)` | 195 handlers call it with exactly their own window ID; converts ID → handle (`0x88564586`) and calls `0x885645b0` | high (shape) |
| `0x88a0af24` = `MMK_SetAtvCtrl(win_id, ctrl)` | 179 handlers call it with (own ID, value) | medium |
| message `0xf021` = open window | the case that calls `0x88a0af24` is guarded by `0xf021` in 116 handlers; most common compared constant overall | medium-high |

Other common message constants: `0x1020`, `0xf022`, `0x2000`, `0xf025`, `0xe004`, `0xf024`, `0xe002`.
Their meanings are not settled - messages travel inside a struct inside the window manager, so a
register scan can't follow them; a public header wasn't found. M1 is designed not to need them (below).

**Where our code can live.**
- Zero runs inside the image (9.3, 7.1, 4.9 KB) are **not** safe: each has words pointing at or into it,
  and one sits after what looks like a bitmap table.
- "Unreferenced functions" are **not** proven safe: function-start detection misses many starts, and
  pointers in compressed RW data (if the MMI has any) would be invisible.
- **Appending after the image** looks best. The kernel only *verifies* the app from flash (`0x80b3ea5c`:
  opens partition 4, reads the header, size at `+0x30`, hashes in 64 KiB chunks); it doesn't copy it.
  Two RW tables describe the mapping: a **16 MiB** virtual window at `0x88000000` (exactly the
  partition's size) backed by a **1 MiB** pool at `0x81650000` (a zero-init region) - the shape of
  **demand paging** from flash - and a region table naming `0x88000000`, 15 MiB, `wtlcp`. Not proven:
  the pager itself hasn't been read. If it maps partition offsets 1:1, code appended at e.g.
  `0x88c00000` (partition offset `0xc00000`, past the 11.5 MiB image) is paged in like any other code.

**M1 design (needs no message IDs).** Append a window table and a handler that returns "not handled"
for every message; point a hidden menu row's handler at a function that calls `MMK_CreateWin(table, 0)`.
The framework draws the title and softkeys; the red key returns to idle. If it opens, our code runs in
the stock OS **and** the appending question is answered. If paging doesn't cover the appended range,
selecting the item crashes - only then, never at boot - and restoring the MMI block undoes it.

Tools: `research/litpool.py --check-base --base 0x88000000` on the MMI image.

### App SDK, M1: hello window from the main menu (2026-11-27, built, awaiting hardware)

- **Window ID.** Air Strike opens through a games framework (`0x8859a1b8(7, …)`), not a plain window,
  so its ID isn't reusable. Torch (hidden from the menu) opens a plain window, table `0x88642c50`, ID
  **`0x00150022`** - a real, registered ID nothing else should have open. Invented IDs were avoided: a
  window index past a module's range could index past a per-module array. Caveat: if a home-screen
  long-press opens Torch's *window* (not just the LED), it shares the ID - a reuse, not a crash.
- **Return values.** Torch's handler starts with `r5 = 1` and sets `r5 = 0` on its default path:
  `MMI_RESULT_TRUE` = 1, not handled = 0. It also sends itself `0xf025` via `0x88535864` (send message).
- **Texts** (module 0 strings): `0x40000813` "HELLO", `0x40000001` "", `0x40000012` "Back",
  `0x40000010` "Select", `0x40000019` "Options", `0x40000cd7` "OK"; Air Strike's row text `0x400011ba`.
- **The app** (`sdk/m1/hello.c`, 68 bytes, linked at `0x88c00000` = NAND block 413, factory-blank - see below):
  `hello_open()` tail-calls `MMK_CreateWin(table, 0)`; the table is `f001 hello_msg | f002 0x00150022 |
  f021 HELLO | f020 "" "" Back | f030`; `hello_msg` returns 0 for everything. Read-only, no data.
- **The patch** (`tools/build_sdk_m1.py`): Air Strike (`menu_id 0x1c`, handler `0x880f6db9`) appears in
  both copies of the menu table, both styles - four handler words, three pages: block 330 pages 20 and
  21, block 367 page 0. Block 366 is read and checked but unchanged. Each read-back only *identifies*
  the known version on the phone (original, or the boot-chain test's block 330); the new block is built
  from that file, so a raw-read bit-flip can't be baked into fresh ECC. Every changed word must hold the
  expected old value; unchanged pages must regenerate their exact spare; empty app pages stay erased.
  Checked offline: re-reading the patched image gives handler `0x88c00001` in all four rows.
- **Scripts:** `flashtest/stepA1_read_mmi.sh` (read 330/366/367/413, then `--check`),
  `stepA2_sdk_hello.sh` (build, then write 413 → 330 → 367 with read-back verify; stopping half-way is
  harmless), `stepA0_undo_sdk.sh` (blocks back as they were, 413 erased).
- **Unused partition space is factory-blank, not erased** (found by `stepA1_read_mmi.sh`, 2026-11-27).
  The build's guard refused block 413: every page holds `0xff` data **with its BCH spare**
  (`ff d440ff 76dba87b…`, exactly `nand_ecc.spare_for_page()` of an empty page). The 11-25 dump shows
  the same for every unused block of the MMI partition (409-444): the factory flashed the whole 16 MiB
  partition, padding included, with ECC. (The earlier "blank in the dump" looked only at the data.)
  Since the factory chose to give empty pages valid ECC, the stock reader may not accept truly erased
  ones, and paging in our code reads a 4 KiB unit (our page + an empty neighbour). So the app block's
  empty pages now use the same factory format, and the undo writes the factory-blank block back.
  Re-checked on the real reads: block 330 holds the boot-chain test version, 366/367 the originals;
  each undo image equals the phone's block byte for byte, data and spare.
- ✅ **On hardware (2026-11-27): HELLO opened from the menu.** (Air Strike had been hidden via NV by the
  user, so it was shown again with `stepN2_nv_menu.sh --add 0x1c`.) This proves three things at once:
  **code appended after the MMI image is paged in and runs** (the 16 MiB window really maps the whole
  partition), `MMK_CreateWin` and the window-table format are right, and a menu row can launch our code.
  Two problems, both from the handler answering "not handled" to everything: the background wasn't
  painted (the menu icons stayed visible), and nothing closed the window.
- **M1.1: close on cancel.** Torch's handler (`0x889cfbf4`) decoded case by case:

  | Message | Torch does | Likely meaning |
  |---|---|---|
  | `0xf021` | resets state, `0x88a0dd94` | open window |
  | `0xf024` | `0x88a0dd94` | ~~full paint~~ - corrected below: paint is `0xf025` |
  | `0xf022` | returns handled | focus |
  | `0xe001`, `0xfa16` | toggles the light | OK (softkey control / key) |
  | `0xe002`, `0xfa17` | **`MMK_CloseWin(win_id)`** (`0x880e75ae`, call at `0x889cfc88`) | **cancel** |
  | `0xe004`, `0xfa1b` | `0x889cfbcc(2)` | ? |

  `MMK_CloseWin` = `0x880e75ae` is now confirmed by use in a real handler. M1.1 does the same on
  `0xe002` / `0xfa17` (100 bytes). `0x88a0dd94` is not a background painter (it fetches the focused
  window and calls `0x880eb3be(handle, 1)`, an update request), so painting is still open.
  `tools/build_sdk_m1.py --app-only` + `flashtest/stepA3_update_app.sh` rewrite block 413 only.
- ✅ **M1.1 on hardware (2026-11-27): Back closes the window.** Also learned from M1: the phone never
  froze. With HELLO open it still slept, woke and showed the lock screen; only our window ignored its
  keys. So answering "not handled" is harmless for everything except what a window must handle itself
  (cancel; and painting, still open).
- **M1.2: a text control, copied from the stock Help window** (2026-11-27). Walking every window
  handler on the `0xf024` path showed stock paint code shares no drawing primitive (most windows are
  controls that paint themselves; the one common call, `0x884c3cb2`, is `MMIDEFAULT_AllowOpenKeylocWin`).
  The three "Help" windows are exactly title + text + Back: `f001 | f002 | f021 Help | **f008 ctrl_id** |
  f020 "" "" Back | f030` - `0xf008` (1 value) creates a text control. Help's handler (`0x884dc9a6`):

  | Message | Help does |
  |---|---|
  | `0xe002`, `0xfa17` | `MMK_CloseWin` (second confirmation of cancel) |
  | `0xf021` open | `0x880e0fce(text_id, &{wchar *ptr; u16 len})` get resource text; **`0x88a0ddc4(win, ptr, len, 0)` set title**; **`0x880d8ca8(ctrl, ptr, len, 0)` set the text control's string**; `0x88a0af24(win, ctrl)` focus it |
  | `0xf025` | `0x885715e0(&rect)`, `0x88569e84(&{0,0}, rect, 0x80)` - a fill; the `0x80` isn't understood |

  **Correction: full paint is `0xf025`, not `0xf024`** - Help paints on `0xf025`, and Torch sends itself
  `0xf025` right after toggling the light. Signatures checked in the functions themselves:
  `0x880d8ca8` looks the control up by ID and refuses a null string or zero length (146 call sites);
  `0x88a0ddc4` finds the window's title control (65); `0x88a0af24` (1044); `0x880e0fce` (1225).
  M1.2 (552 bytes): the Help table layout with our own `f008` control (Help's ID `0x0008002e`), and on
  open `set_title("Hello, SDK")`, `set_string(text)`, `set_active_control` - UTF-16 strings in our code.
  Help's `0xf025` fill is deliberately not copied until its `0x80` argument is understood.
- ✅ **M1.2 on hardware (2026-11-27): our own title and text are shown, and Back closes the window.**
  So an app can open a stock-style window, put its own strings in it through the stock text control,
  and close cleanly - **M1 is complete.**
- **Shell pitfall found while checking addresses:** zsh gives `|` higher precedence than `*`, so
  `$((0xf2000000 | 413 * 64))` is a different address in zsh than in bash. The scripts use
  `$((0xf2000000 | (413 * 64)))`, verified identical in both shells and against `stepU_undo_mmi.sh`.

### App SDK, M2: apps loaded from the memory card (2026-11-27, built, awaiting hardware)

**File API**, found from the one routine that reads `E:\apr.ini` and checked by use across the image:

| Function | Address | Call sites | Notes |
|---|---|---|---|
| open(path, mode, 0, 0) → handle | `0x88a078ba` | 94 | 0 = failure. Modes: `0x31` x40 (open existing, read), `0x22`, `0x42`, `0x12`… - low nibble access, high nibble disposition |
| size(h, &size) | `0x8809e3e4` | 34 | |
| read(h, buf, n, &got, 0) → 0 = ok | `0x8809e242` | 56 | |
| close(h) | `0x88a07820` | 149 | |
| wstrlen(s) | `0x88339204` | 1364 | |

Drives: `E:` is the memory card (`E:\OperaMini\`, `E:\apr.ini`, `e:\puffin_trace.log`), `D:` phone memory.

**The MMI's import table is ARM veneers.** 2003 eight-byte stubs `ldr pc, [pc, #-4]; .word target` from
`0x880d62f8` to `0x88a0a380` - reached by `blx #imm` from Thumb. (M0 said the MMI has no import table;
it has one, as code.) Memory: alloc `0x880d7818` → kernel **`0x81098b99`** `(size, 0x44444444, file,
line)` - the same allocator the kernel's own init uses; free `0x880d76d8` → kernel **`0x81098ecb`** (the
pair used together in the `apr.ini` routine).

**Cache maintenance.** The MMI has none of its own (its two `ICIALLU` matches are data). The kernel's
low-level ARM routines, reachable from the MMI (veneer `0x880d6448` → `0x8147c9ac`) and callable
directly with `blx`: `0x8147c9bc` TLB invalidate all; **`0x8147c9e0` I-cache invalidate all**;
`0x8147ca04` read SCTLR; **`0x8147ca10` D-cache clean by MVA range (r0 addr, r1 len, 32-byte lines,
dsb)**; `0x8147ca40` set/way maintenance. They mask IRQ/FIQ with `msr CPSR_c` and use CP15, so MOCOR
tasks run privileged. The heap's region (`0x81610000`+, attribute `0x0dee`) has XN clear.

**The text control copies its string**: `text_set_string` allocates (`0x81098b99`), clears and copies,
so an app's strings only need to live for the call and the loader can free the app afterwards.

**Package format v0** (`sdk/include/sdk.h`, `tools/build_app.py`): 32-byte header `"SAPP"`, header size,
API version, code size, entry (Thumb bit set), CRC-32, then the code. Apps are compiled with `-fropi`
and **linked twice at different bases; the two images must be byte-identical** (proves position
independence); writable data is refused. API table v0: `version, size, set_title, set_text, alloc, free`.

**Loader** (`sdk/loader/loader.c`, 1513 bytes, replaces M1's code in block 413 - the menu entry is
unchanged): opens the Help-style window; on open reads `E:\APPS\HELLO.APP`, checks header and CRC,
cleans the D-cache over it, invalidates the I-cache, `dsb`/`isb`, calls `app_main(&api, win, ctrl)`,
frees it. Every failure is written into the window as text. Checked in the disassembly: API table
contents, the even (ARM) addresses of both cache routines, and the entry call (`buf + 32 + entry`).

✅ **On hardware (2026-11-27): "Loaded from SD" - the app was read from `E:\APPS\HELLO.APP`, run from
the heap, filled the window through the API table, and Back closed it.** This confirms on the phone:
`E:` is the memory card; the stock file and allocator functions work as identified; heap memory is
executable; the kernel's cache routines make freshly loaded code runnable; `-fropi` apps run wherever
they are loaded.

### App SDK, M3 step 1: App manager v0 - a list of apps (2026-11-27, built, awaiting hardware)

**Folder listing**, found from the 11 callers of the function used right after a UTF-16 `*` pattern, and
named by the firmware itself (each wrapper passes its name from the SFS name table to the tracer):

| Function | Address | Use |
|---|---|---|
| `SFS_FindFirstFile(pattern, &fd)` → handle (0 = none) | `0x8809e3e8` | |
| `SFS_FindNextFile(h, &fd)` → 0 while more | `0x8809e6e8` | |
| `SFS_FindClose(h)` | `0x8809e726` | follows find-first in 7 of 11 callers |
| close (wrapper `SFS_CloseFileInternal`) | `0x8809e1c4` | |

Find data: `0x22c` bytes, UTF-16 name at `+0x1c`. The wrapper layer `0x8809d0fc`/`0x880d7200` traces each
call; the real implementations are at `0x8806xxxx` / `0x88488xxx`.

**Window add-data:** `0x88565866(win_id)` = id → handle (`0x88564586`) → record (`0x88566a12`, `+0xc` of
the node) → **`record[+0x8]`**; called at the start of 78 handlers. Taken to be the pointer passed to
`MMK_CreateWin`, but **validated at runtime** (DRAM range `0x80000000`-`0x83ffffff`, alignment, magic
`APPM`, self pointer); a failed check shows "State lookup failed" instead of using it.

**App manager v0** (`sdk/loader/loader.c`, 3530 bytes, block 413): title "Apps", lists `E:\APPS\*.APP`
(up to 9), **OK** (`0xe001`/`0xfa16`, from Torch) runs the marked app, **Back** returns from an app to the
list and closes the list, and every other key-range message (`0xe0xx`, `0xfaxx`) is shown as
`last key 0x....` and left unhandled (red key / power keep working; window messages are never logged, so
no repaint loop). Big buffers live in the heap state block: the worst stack frame is 176 bytes
(`-fstack-usage`). Repaint after a change is `send_msg(win, 0xf025, 0)` (`0x88535864`), as Torch does.
Second example app `sdk/apps/info`: shows the address it runs at (its own `app_main`, PC-relative).
`tools/build_app.py --all DIR` builds every app into `DIR/<NAME>.APP`.

**On hardware (v0, 2026-11-27):** the list appeared, but no key opened HELLO and `last key` never changed -
the arrows only scrolled the text. **A focused text control takes every key itself** (for scrolling);
nothing reaches the window handler. Back still worked because **a labelled softkey sends its message to
the window whatever has focus**. v0.1: the left/middle softkeys are labelled ("Select" `0x40000010`, "OK"
`0x40000cd7`), both of Torch's pairs (`0xe001`/`0xfa16`, `0xe004`/`0xfa1b`) open the marked app, and the
text control is no longer focused so other keys can reach the window and be logged.
**v0.1 on hardware:** the softkeys open the app, but the arrows still only scroll - MOCOR focuses a
window's only control anyway. **v0.2** navigates with what demonstrably reaches the window: softkeys
**Next | Open | Back** (`0x40000d48`, `0x40000cbc`, `0x40000012`), with `0xe001`/`0xfa16` taken as the left
softkey (Next) and `0xe004`/`0xfa1b` as the middle softkey / centre key (Open); every key-range message
is recorded as `last key`, so the screen confirms the mapping. Proper fix to come: the stock list control.
**v0.2 on hardware:** Next moves the marker; **the left softkey sends `0xe001`** (param a DRAM pointer,
`0x83dc3ec0`). **INFO restarted the phone** - my bug, not the platform's: it built 220 characters + NUL
into `u16 buf[200]` on the stack, overwriting `app_main`'s saved registers and return address. So an app
crash restarts the phone (MOCOR's exception handling). Fixed with `sdk/include/sdk_text.h`, a
bounds-checked UTF-16 text builder (never writes past cap - 1, always NUL-terminated), now used by INFO;
`sdk.h` documents the rule and asks for small stack frames (apps run on the UI task's stack).
**After the fix, on hardware:** INFO runs ("It works").

### App SDK, M3 step 2: the stock list control, and the menu icon (2026-11-27, verified on hardware)

**List control** (from the Settings lists and the list code around them; Thumb addresses without the bit):

| Function | Address | Notes |
|---|---|---|
| set max items `(ctrl, max, is_dynamic)` | `0x880df5dc` | before appending |
| set current item `(ctrl, index)` | `0x880da9d4` | |
| get current item `(ctrl)` → index | `0x880dfa3e` | used on select |
| append string item `(w, len, user_data, sk_l, [sk_m, sk_r, ctrl, style])` | `0x8831c3c4` | builds the item (content type 2 = string buffer) and calls append-item `0x8853ca74` |

A window table declares a list with `f009 <type> <ctrl id>`. Item style 6 goes with list type 3 (plain text
list); style `0x16` goes with type 1. The stock lists select on `0xe001` (left softkey), `0xe004` (middle
softkey) and `0xfa1b` (centre key) and then read the current index.

**App manager v0.3** (`sdk/loader/loader.c`, 2786 bytes): two windows sharing the heap state block.
- List window: Torch's window id `0x00150022`, `f009 3 0x00110177`, one item per `E:\APPS\*.APP` (or "No
  apps in E:\APPS"), focused so the arrows move the highlight natively. Softkeys of each item: left
  `0x40110001`, middle `0x40000001`, right `0x4000118f`. Select opens the app window.
- App window: Help's id `0x0008000a` with its text control `0x0008002e`; runs the app when it opens. Back
  closes it, and MOCOR's window stack shows the list again; Back on the list frees the state.
- Disassembly checked: argument order of the append call, both window tables, index range check before
  `MMK_CreateWin`. Worst stack frame 176 bytes.

**Menu icon and label.** The App manager sits in Air Strike's main-menu row (menu_id `0x1c`); that row's
resources are in MMIRes, which is not signed, so a theme can replace them:

| Resource | Id |
|---|---|
| grid icon, 76×76, transparent | module 0 image 1215 |
| one-big-icon style, 160×160, black background | module 0 image 1246 |
| label "Air Strike" (same text in all 12 languages) | module 0 string 4537 |

`sdk/menu/make_theme.py` writes `themes/sdk-apps` with an "Apps" icon (three tiles and a plus sign, orange
`#ff9f0a`, sized like the stock icons: content 16..60 of 76 and 20..140 of 160) and the label "Apps".
`tools/build_mmires.py --theme` can now be repeated, with later folders winning, so the overlay goes on top
of the theme already on the phone. Each theme's `build/` and `originals/` folders are skipped. A rebuild of
wall-e alone with the new builder is byte-identical to its old build.

The phone's last theme readback (`flashtest/rb_step4_theme.bin`) equals the `s40-wall-e-into-the-starry-night`
build. `themes/sdk-apps/build` = wall-e + its font + sdk-apps: 56 blocks, 0 decode failures, string 4537
reads "Apps". Write it with `flashtest/step4_theme.sh sdk-apps`; undo with
`flashtest/step4_theme.sh s40-wall-e-into-the-starry-night`.

**On hardware (2026-11-27):** the first theme write failed with `usb_recv failed: LIBUSB_ERROR_IO` right
after `BSL_REP_VER`, before the loader ran, so nothing was written; a retry worked. The main menu shows the
orange Apps icon, and the App manager's menu works (user: "the icon shows up and the menu works properly").

### App SDK, M3 step 3: API v1 - events, drawing, timers (2026-11-27, verified on hardware)

Found offline in a full Thumb disassembly of the MMI image (`llvm-objdump` over `11_mmi_app.bin` at
`0x88000000`, ~5 M lines, kept out of the repo).

**Key messages: `0xfa00 | key code` = key press.** Counts of `movw #0xfaXX` across the image: `0xfa01`-
`0xfa04` ~30 each, `0xfa08`-`0xfa13` (12 consecutive), `0xfa16` 88, `0xfa17` 54, `0xfa1b` 14. A jump table at
`0x880fff78` (an on-screen keypad: control ids `0x150032 + n` → key messages) fixes the digits: buttons
0-9 → `0xfa08`-`0xfa11`, then `*` `0xfa12`, `#` `0xfa13` (**wrong - see the correction in step 4: the
buttons are in dial-pad order 1-9, *, 0, #**), then `0xfa01`-`0xfa04` (up, down, left, right - order
by MOCOR convention, not proven), the middle softkey `0xe004` and cancel `0xfa17`. The same codes appear
with `0xfb`, `0xfc` (`0xfb08`-`0xfb13`, `0xfc08`-`0xfc13`) and `0xfd` - release (confirmed on hardware), and
probably long press and repeat; the demo app shows the raw message to confirm.

**Timers** (code next to the `mmk_timer.c` strings, `0x8853c4xx`-`0x8853c7xx`):

| Function | Address | Notes |
|---|---|---|
| create (owner, ?, ?, ms, is_period, …) → u8 id | `0x8853c4c6` | ms 0 → 0; ids wrap 0xff → 0x0e; 32 slots |
| window timer (win, ms, is_period, 0, 0) → id | `0x8853c6a0` | 114 calls; id → handle, checks the window is open |
| callback timer (ms, fn, param, is_period, 0, 0) → id | `0x8853c5d4` | 140 calls; `fn(u8 id, u32 param)` |
| stop (id) → 1 if it existed | `0x8853c6de` | 546 calls |

On expiry (`0x8853c7b8`): a timer with an owner gets **message `0xf020` with param → its u8 id**
(`0x8853569c(handle, 0xf020, &id)`); otherwise `fn(id, param)`. One-shot timers are then deleted.

**Window messages, now consistent:** `0xf020` timer, `0xf021` open, **`0xf022` close** (the branches for
it in 94 handlers most often call the kernel's free-variant `0x81098f03`, via veneer `0x880d7888`), `0xf023`
lose focus (by order), `0xf024` get focus (Torch repaints there), `0xf025` full paint.

**Drawing** (LCD device = `{u32 0, u32 0}` in every stock call):

| Function | Address | Notes |
|---|---|---|
| fill rect (dev, rect by value, rgb565) | `0x88569e84` | 156 calls; rect `{s16 left, top, right, bottom}`, inclusive |
| full-screen rect (&rect) | `0x8857153e` | `{0, 0, w-1, h-1}` |
| client rect (&rect) | `0x885715e0` | top = title bar height, bottom = h-1-39 (above the softkeys); Help fills it on paint |
| LCD size (lcd, &w16, &h16) | `0x880e6a3e` | (earlier taken for a string-width call - wrong) |
| draw text (dev, rect, clip, &{wchar *, u16 len}, style, state, dir) | `0x880e6382` | 173 calls, `guistring.c`; refuses null/empty strings |
| repaint the focused window () | `0x88a0dd94` | a stock timer callback calls it after changing state |

Text style, from callers that build it inline (e.g. `0x880ecb7a`): zeroed struct, **+0 font size in
pixels** (stock values 8-52; the UI font is a scalable TrueType), **+4 colour** (u16 RGB565), +8 alignment
(0 there). That caller passes state `0x3015` and dir `-1`; the loader copies all of it. Common states:
`0x3011`, `0x1011`, `0x2011`.

**API v1** (`sdk/include/sdk.h`): the app's `app.json` says `"api": 1` and `tools/build_app.py` writes that
into the header. The loader (v0.4, 4446 bytes) then opens a **canvas window** - Help's id, title and Back,
no controls, so every key reaches it - instead of the text window, and keeps the code loaded:
- `set_handler(fn, ctx)` - fn must lie inside the app's code; events PAINT (the client area is cleared to
  black first), KEY (`raw << 16 | kind << 8 | code`; `0xe001` / `0xe004` reported as OK / centre presses),
  TIMER, CLOSE;
- `redraw()` (the stock repaint; ignored during paint), `client(&r)`, `fill(&r, colour)`,
  `text(&r, w, len, colour, size)`, `timer(ms)` (one one-shot window timer, re-armed on each `0xf020`;
  armed at the first paint if MOCOR refused it while the window was opening), `close()` (done after the
  event returns).
- Back always closes. Close, from Back or `0xf022`: stop the timer, send CLOSE, free the code. If the list
  window gets `0xf022` while an app is open (the red key closes everything), the app window frees the
  state afterwards.
- v0 apps (`hello`, `info`) still get the text window, unchanged.
- The v1 API functions find the state with `get_add_data(APP_WIN_ID)`: the loader image has no writable
  globals.
- Checked in the disassembly: draw-text arguments (`r1` = `r2` = rect, `r3` = &string, style / `0x3015` /
  -1 on the stack, size at style+0, colour at +4) and fill (rect in `r1:r2`, colour `r3`).

`sdk/apps/demo` (v1, 1675 bytes): a square moved by the arrows, 0-9 colours, a timer bar (10 Hz), `#`
pauses the timer, `*` closes via `api->close()`, and the last key's raw message, code and kind on screen.

**On hardware (v0.4, 2026-11-27):** DEMO opened in the canvas window and showed its three text lines,
the square and the timer bar - so **text drawing (style, state `0x3015`, dir -1), fill, the client rect
and the v1 window all work**. The counters reached "Keys 20 ticks 163": **keys and the timer reach the
app** (window timer + `0xf020`, re-armed each tick). Last key `0xfb16` code 22 kind 1 - the left softkey's
**release**, which confirms `0xfb..` = key release. But the screen only changed when MOCOR repainted by
itself (softkey presses), so nothing seemed to move: **`0x88a0dd94` is not a general repaint** - it calls
`0x880eb3be` (3 callers in all) only when a global mode flag (`0x884c2f90`) allows it; the one stock timer
callback that uses it was a special case. Back closed the app.
**v0.4.1:** `redraw()` sets a flag, and after the app's handler returns the loader sends the window
`0xf025` itself (`send_msg` `0x88535864`), as Torch does - the path App manager v0.2 used on hardware.
**v0.4.1 on hardware (2026-11-27): it works** - the timer bar moves and the keys move and recolour the
square ("It works now, the bar moves and keys work"). **API v1 is verified on the phone:** canvas window,
paint / key / timer / close events, fill, text, redraw, timer and close. Still open: the raw values of long
press and key repeat (`0xfc..` / `0xfd..` expected).

### App SDK, M3 step 4: API v2 and the browser simulator (2026-11-27, verified on hardware)

**Simulator (Theme Studio, Apps tab - PLAN.md M5 step 1).** `tools/build_app.py --wasm` compiles an app's
own C files with `sdk/sim/host.c` for wasm32 (clang 23, wasm-ld): the host has the API table and a
first-fit allocator and imports drawing, timer, redraw, close, ticks, text width, blit and files from
`tools/webapp/static/sdk.js`, which behaves like the App manager (canvas window, client area `{0, 28,
239, 281}` - from `0x885715e0`: top = `0x885715b8()` = 28 in portrait, bottom = h-1-39 - cleared before each
paint, redraw/close after the event, one re-armed timer, Back closes). Text uses the phone's own font
(`extracted/fonts/ui_font0.ttf`). Files live in localStorage. `#view=apps&run=NAME` starts an app.
Checked headless (Node: DEMO and CATCH event flows; Chromium screenshots of both).

**New firmware functions (API v2):**

| What | Address | How it was found |
|---|---|---|
| ms tick (kernel) | `0x80d1dca0` | Thumb; `ldr r0, =0x40230000; ldr r0, [r0, #0xc]` - the counter the recovery reads as milliseconds |
| text width (style, &{w, len}, state) → u16 | `0x880e4e4a` | `guistring.c`, 43 callers; one builds a style and compares the result with a rect width |
| screen rect → layer rect (&out, 0, dev, rect lo, hi) | `0x88566dbe` | first call in the stock fill `0x88569e84` |
| layer info (dev, &stride, &w, &h, &buf) | `0x88566d78` | 22 callers; copies `{stride, w, h, buf}` from `0x88566ce6` |
| layer format (dev) | `0x8852311c` | 3 by default; 0 and 9 take the fill's ARGB8888 path (`0x88566cc8` = RGB565 → ARGB, alpha 0xff), the rest the RGB565 path |
| mark dirty (dev, rect lo, hi) | `0x8804965c` | 50 callers; the fill and draw-text end with it |
| `SFS_WriteFile` (h, buf, n, &done, 0) | `0x8809e298` | public stub after `SFS_WriteFileInternal` (names from the SFS trace table at `0x8862ee99`) |
| `SFS_SetFilePointer` (h, -, s64 offset in r2:r3, origin) | `0x8809e32a` | 43 callers; origin 0 (16 uses), 2 (4), 1 (1) = set / end / current |
| `SFS_CreateDirectory` (path) | `0x8809d95c` | callers check existence first (`0x88a074d6`) |
| `SFS_DeleteFile` (path, 0) | `0x8809da3e` | |
| open modes | | `0x31` open existing + read, `0x22` create always + write, `0x42` open always + write, `0x12` create new + write |

**App manager v0.5** (6242 bytes, worst stack frame 224 bytes): API table v2 = v1 + `ticks`, `text_width`,
`blit(x, y, w, h, rgb565, key)` (written into the layer buffer as the fill does, then marked dirty),
`file_open/read/write/seek/size/close/delete` in `E:\APPS\<NAME>\` (name checked: letters, digits, `_-.`,
31 characters, no folders; the folder is created on the first write; at most 4 open, closed when the app
ends). Checked in the disassembly: seek passes `r1` = 0, the offset in `r2:r3`, origin on the stack (as the
stock callers); layer info gets four out-pointers with the last on the stack.

**Correction - digit key codes (hardware, 2026-11-27):** in Catch, 5 moved the paddle left and 4 / 6 did
nothing. Catch took digit n as `0x08 + n`; 5 arriving as `0x0c` (= its "4") and 6 as `0x0d` (= its "5", start)
means **1-9 = `0x08`-`0x10`**. The keypad jump table above lists its 12 buttons in dial-pad order, and the
firmware has the string `"123456789*0#"` at `0x8862f007` (between other key tables), so the rest is taken
to be **`*` = `0x11`, 0 = `0x12`, # = `0x13`** (to confirm with DEMO, which shows the code). The earlier
"buttons 0-9 → `0xfa08`-`0xfa11`" reading assumed the wrong button order. `sdk.h` now has `SDK_KEY_1`,
`SDK_KEY_STAR` = 0x11, `SDK_KEY_0` = 0x12 and `sdk_key_digit()`; DEMO, Catch and the simulator use them.

**The title bar covers the top of the client rect (hardware, 2026-11-27):** Catch's score bar (client
top + 0..23) was invisible on the phone, and DEMO's first line (top + 4) had been missing too (only its
lines at +26 and +48 were reported). The client rect from `0x885715e0` starts right under the status bar
(y = 28); the window's title control is painted over its top after the app's full paint. **v0.5.1:** the
canvas window has no `f021` title entry any more, so the app owns the whole client rect (240 x 254) and
draws its own header; `set_title` (`0x88a0ddc4`) finds no title control and returns 0. The simulator had
put the title in the status bar, which hid the problem; it now draws v0 titles over the client area as
the phone does, and none for v1/v2.

**v0.5.1 on hardware (2026-11-27): "it all works"** - Catch shows its score bar, 4 / 6 move the paddle,
5 starts, the best score survives closing and reopening (files written to `E:\APPS\CATCH\` and read
back), DEMO shows its first line and the `*` / `0` / `#` codes behave as `sdk.h` now says. **API v2 is
verified on the phone:** ticks, text width, blit (sprites with a transparent key), files.

`sdk/apps/catch` (API v2): catch falling coins with a paddle; sprites made at start and drawn with `blit`
(magenta = transparent), movement timed with `ticks`, centred text with `text_width`, best score in
`best.dat`. The headless run found a lives underflow (two coins missed in one frame), fixed.

### Network: what the firmware offers (2026-11-27, research for API v3)

The TCP/IP stack is in the MMI image (`tcpip:` traces), with BSD-like `sci_sock_*` calls, DNS and mbedtls
(TLS). The best template is the **Puffin browser's network layer** (`puffin_init_network`, `[socket]`
traces, `0x889bb7xx`-`0x889bd0xx`), which does exactly what an app needs:

1. **Link settings (APN etc.):** `0x880a9e3c(sim, 0)` default index, `0x880a9ba2()` count,
   `0x880a3d88(sim, index)` → setting (APN at +0xd7, user +0x97, password +0xb7, auth type +0x4, IP type
   +0x174).
2. **Activate data: `MMIAPIPDP_Active(&info)` = `0x880a2ae6`** (returns non-zero on success). Puffin's
   info struct: +0x00 app handler id, +0x04 APN, +0x08 user, +0x0c password, +0x10 SIM, +0x1c auth type,
   +0x54 = 3, **+0x5c callback**, +0x60 interface (0 cellular, 1 wifi), +0x64 = 2, +0x68 IP type.
3. **Callback** `cb(cnf)`: cnf+0xc message (2 = activated, 4 / 5 = other PDP events), cnf+0x14 result (0 =
   ok), **cnf+0x4 = netId** - the network id every socket is created on. Deactivate: `MMIAPIPDP_Deactive`
   (address still to find; Puffin calls it in `puffin_uninit_network`).
4. **Sockets** (wrappers at `0x880979xx`-`0x88097axx` over the `t_*` functions at `0x88489xxx`):

   | Call | Address | Evidence |
   |---|---|---|
   | `sci_sock_socket(family, type, proto, netid)` | `0x88097972` | calls `0x88489264` ("create sock, family %d, type %d, proto %d") |
   | `sci_sock_setsockopt(so, name, arg)` | `0x88097a28` | "setsockopt, so %x, name %x, arg %x" |
   | `sci_sock_getsockopt` | `0x88097a4e` | "t_getsockopt" |
   | `sci_sock_recv(so, buf, len, 0)` | `0x88097a62` | "t_recv"; Puffin's recv |
   | `sci_sock_recvfrom` | `0x88097a6e` | "t_recvfrom" |
   | `sci_sock_send(so, buf, len, 0)` | `0x88097a82` | Puffin's send |
   | `sci_sock_sendto` | `0x88097a86` | "t_sendto" |
   | `sci_sock_errno(so)` | `0x88097a9e` | 45 callers; Puffin maps 0x23 / 0x24 to "would block", 0x36 to reset |
   | connect, close, asyncselect, gethostbyname | `0x880979c0`-`0x88097d16` | not named yet ("sci_sock_connect start" `0x88097cc0`, "sci_gethostbyname_ext() - url" `0x88097af0` are in this block) |

Plan for API v3 (network): non-blocking sockets polled from the app's timer (no task signals needed),
PDP activation through Puffin's sequence with the loader's own callback, everything torn down when the
app ends. First a probe app on the phone (needs a SIM with data): activate, resolve a name, connect to a
plain HTTP server, show the first bytes. TLS later through the firmware's mbedtls, as Puffin does.

### App SDK, M3 step 5: API v3 - network (2026-11-27, verified on hardware)

Remaining pieces found (Puffin's `[socket]` layer and the stock callers as templates):

| What | Address / value | Evidence |
|---|---|---|
| `MMIAPIPDP_Deactive(app id)` | `0x880a2d76` | 34 callers; finds the id in a list with a compare function (so any unique id is safe) |
| `sci_sock_connect(so, addr, len)` | `0x880979fe` | logs "sci_sock_connect start"; Puffin passes len 16 for IPv4 (28 for IPv6, family 3) |
| `sci_sock_accept` / bind / listen | `0x880979e2` / `0x880979da` / `0x880979de` | Puffin's server path: bind(so, addr, 16) then listen(so, 5) |
| `sci_sock_socketclose(so)` | `0x88097a9a` | 21 callers |
| `sci_sock_asyncselect(so, task, events)` | `0x882b6444` | Puffin: `(so, current task, 0xf)` - not used by the SDK |
| `sci_gethostbyname_ext(name, netid)` → hostent | `0x88097742` | blocks the caller (retries in 1000 ms steps) - not used by the SDK |
| parse dotted IPv4 (text, &ip) | `0x880976e0` | Puffin |
| `inet_pton(family, text, dst)` | `0x8827d496` | Puffin fills sockaddr +4 with it |
| `SO_NBIO` | `0x1014` | 9 `setsockopt` calls, arg 0; the DHCP server's "set socketopt NBIO" |
| `SO_RXDATA` (getsockopt) | `0x1011` | bytes waiting |
| sockaddr_in | u16 family 2, u16 port (big-endian), IPv4 (big-endian), 8 zero bytes | Puffin `0x889bb552`; `sendto`/`recvfrom` wrappers add their own length (0x22), so buffers are 0x24 bytes |
| errno | 35 would block, 36 in progress, 37 already, 56 is connected, 54 reset | BSD numbering; Puffin's checks |
| PDP info struct | +0 app id, +4 APN, +8 user, +0xc password, +0x10 SIM, +0x1c auth, +0x54 3, +0x5c callback, +0x60 0 (cellular), +0x64 2, +0x68 IP type | Puffin and 6 stock callers (module ids 5, 0x2d at +0); `MMIAPIPDP_Active` checks the APN pointer, the callback and SIM < 2 |
| callback message ids | 2 activated (cnf+4 = netId, cnf+0x14 = 0 ok), 4 deactivate confirm, 5 deactivated by the network | Puffin's callback and its traces |

**App manager v0.6** (8458 bytes): API v3 = v2 + `net_start / net_state / net_stop` and up to 4 sockets
(`sock_open` TCP/UDP → `socket(2, type, 0, netId)` + `SO_NBIO`; `sock_connect`; `sock_status` = connect
again: 0 or "is connected" → 1, already / in progress → 0; `sock_send / recv / sendto / recvfrom`,
would-block → `SDK_EAGAIN`; `sock_close`). `net_start` tries SIM 0 then 1 with each SIM's default data
link setting (APN, user, password, auth and IP type from the phone's own settings) and app id `0x5344`;
the loader's PDP callback turns the result into `SDK_EV_NET` for the app. Sockets are closed and data
switched off when the app ends (and the sockets when data drops). Checked in the disassembly: the info
struct (every offset above, callback `pdp_cb`).

**DNS:** `sdk/include/sdk_dns.h` - a non-blocking resolver apps compile in: an A query over UDP to
8.8.8.8 (retries alternate with 1.1.1.1, 1.5 s apart, 4 tries), polled from the timer; handles CNAME
chains and name compression. The query builder is `noinline` so its buffer doesn't add to the poll's on
the UI task's stack.

**v0.6 on hardware (2026-11-27):** "net_start 0", **"data on"** within 0.1 s (the PDP activation from our
code works; the 4G icon showed data), then "dns query sent -1 / dns start failed -1". Cause: **sci_sock
descriptors are pointers** (`0x81xxxxxx`, negative as s32 - the stack traces print `so 0x%x`, Puffin only
tests for -1), and the loader took any negative value for a free slot, so every call after `sock_open`
said "no such socket". **v0.6.1:** only -1 means free; `sock_open` returns -2 (data not up), -3 (all in
use), -4 (the stack refused); `sdk_dns_start` passes the failing call's code through. (Puffin's netId:
confirmed as the callback's +4, `0x889bc3ee`.)

**v0.6.1 on hardware (2026-11-27): the whole path works.** data on 0.0 s → DNS answer 0.1 s (example.com =
104.20.23.154, over UDP to 8.8.8.8) → TCP socket, connect, connected and 63 bytes sent 0.2 s → first data
0.3 s → closed after 888 bytes at 0.7 s; the screen showed `HTTP/1.1 200 OK`, `Server: cloudflare` and the
other headers. **API v3 is verified on the phone:** mobile data from the SIM's own settings, UDP
(sendto/recvfrom), TCP (connect/status/send/recv/close), the non-blocking design, `sdk_dns.h`.

`sdk/apps/nettest` (API v3): centre key → data on → look up example.com → TCP connect to port 80 → HTTP/1.0
GET → the first 700 bytes of the reply on screen, every step logged with its time and raw result.
Checked headless (Node, mock network: query bytes, a CNAME + A answer with compression, connect
pending then done, a two-part reply then close). The simulator has no network (a browser has no raw
sockets): `net_start` reports `SDK_NET_FAILED`.

### App SDK, M3 step 6: API v4 - TLS through the firmware's mbedtls (2026-11-27, verified on hardware)

The MMI links **mbedtls 2.24** (`Third-party/mbedtls/V224/src/ssl_tls.c`, `ssl_msg.c`, `ssl_cli.c`) with its
debug messages compiled in (`=> handshake`, `=> read`, `=> write`, `=> free`...), and also a second TLS
library, MatrixSSL (`DAPS/source/matrix_ssl`). No PEM markers as standalone strings: the build likely
can't parse PEM. Puffin's TLS client (`0x889b9f44`-`0x889ba920`, through its own platform table at
`0x88547f76`) gives the whole sequence and the context sizes:

| mbedtls call | Address | Evidence |
|---|---|---|
| `ssl_init(ssl)` / `ssl_setup(ssl, conf)` / `ssl_free(ssl)` | `0x882d83dc` / `0x882d83e4` / `0x882d97ba` | Puffin; `ssl_free` holds "=> free" |
| `ssl_handshake(ssl)` | `0x882d8fd4` | "=> handshake"; Puffin logs "mbedtls_ssl_handshake ret" after it |
| `ssl_read(ssl, buf, len)` / `ssl_write` | `0x884f58c2` / `0x884f5eb8` | "=> read" / "=> write" |
| `ssl_set_hostname(ssl, name)` | `0x882d88c0` | SNI |
| `ssl_set_bio(ssl, p, send, recv, recv_timeout)` | `0x882d86ae` | |
| `ssl_config_init / defaults(conf, 0, 0, 0) / free` | `0x882d989a` / `0x882d98a0` / `0x882d99a8` | client, stream, default preset |
| `ssl_conf_authmode(conf, mode)` | `0x882d868e` | Puffin: 1 (optional) or 0 (none), never required |
| `ssl_conf_rng(conf, f, p)` / `ssl_conf_ca_chain(conf, ca, crl)` / `ssl_conf_dbg` | `0x882d86a2` / `0x882d875a` / `0x882d86a8` | only Puffin calls `conf_ca_chain` |
| `entropy_init / free / add_source(ctx, f, p, threshold, strong)` / `entropy_func` | `0x882d59ae` / `0x882d59e6` / `0x882d5950` / `0x882d5b74` | |
| `ctr_drbg_init / free / seed(ctx, f_entropy, p, custom, len)` / `ctr_drbg_random` | `0x88090414` / `0x88090434` / `0x88090746` / `0x88090898` | `ctr_drbg_init` zeroes exactly 0x144 bytes |
| context sizes | ssl 0x118, config 0xbc, ctr_drbg 0x144, entropy 0x278 | Puffin's allocations (`movw r9/r10/r11` at `0x889b9f44`) |
| BIO results | want read -0x6900, want write -0x6880, other -0x6c00 | Puffin's callbacks `0x889b9df8` / `0x889b9e3e` |

**Puffin's entropy is weak:** its source (`0x889b9eb8`) seeds the C library's `rand()` from the ms tick and
returns `rand()` bytes. The loader has its own source instead: for each byte, how many loop turns fit
before the ms counter moves (interrupt / cache / bus jitter), mixed with the generic timer `CNTPCT` (read
with `mrrc p15, 0, c14`; if it runs). Better, still not a hardware RNG - a TRNG is worth looking for.

**Certificates are not checked yet.** Mapping x509 parsing is a job of its own (error constants
`-0x2800`/`-0x2880` sit at `0x884f0cf4`/`0x884f1128` and `0x889be9xx`-`0x889c03xx`; embedded root certificates
as PEM text exist, e.g. `0x8822c8c3`). Next: either a CA bundle on the card or certificate pinning
(`mbedtls_ssl_get_peer_cert` + SHA-256), which suits a messenger with its own server.

**App manager v0.7** (10344 bytes): API v4 = v3 + `tls_open(sock, host, SDK_TLS_NO_VERIFY)` (ssl + config
per connection, rounded-up allocations; one entropy + CTR-DRBG per app run, personalised "nokia235 sdk
tls"), `tls_handshake` (1 / 0 / error), `tls_send`, `tls_recv` (close-notify → 0), `tls_close`; at most
2 connections. The BIO callbacks are the loader's (send/recv on our non-blocking sockets, would-block →
want read/write). Closing a socket frees the TLS over it; ending the app frees everything. Checked in
the disassembly: `entropy_add_source(ctx, source, st, 32, [sp] = 1)`, `ctr_drbg_seed(drbg, entropy_func,
entropy, "nokia235 sdk tls", 16)`, the `mrrc` CNTPCT read.

**v0.7 on hardware (2026-11-27): the TLS handshake and HTTPS fetch work** (user: "Everything is okay with
the handshake"). API v4 is verified on the phone (encrypted; certificates still unchecked).

`sdk/apps/nettest` (now API v4) runs the plain HTTP fetch and then the same over TLS on port 443, logging
the handshake time. Checked headless (Node, mock network and TLS).

## Stock app mods: the calendar (2026-11-27, research)

User's wish: a calendar with tags, colours, list / week / day views (the stock one shows only a month).

- It is MOCOR's standard calendar + schedule module (`mmicalendar_main.c`, `mmischedule.c`,
  `mmivcalendar.c`), window module **0x16** (text module 0x16 = `extracted/resources/module_22`).
- **Views already in the code** (strings of text module 0x16): "Weekly", "Monthly", "Daily", "Week",
  "All schedules", "View schedules", "Go to date", "Lunar details", "Classification:", repeat modes
  (daily / weekly / monthly / yearly), reminders (at start, 5 / 15 min, 1 h, 1 day, 1 week), deadlines.
  Window-id names also list `MMICALENDAR_WEEKLY_WIN_ID`, `MMICALENDAR_DAILY_WIN_ID`, `MMISCH_VIEW_ALL_WIN_ID`,
  `MMISCH_EDIT_ICON_WIN_ID` (an icon per event).
- Window tables found in module 0x16: `0x88630010` "Go to date" (0x16001c, date picker `f00f`),
  `0x88630044` "Lunar details" (0x16003c), `0x883fa0c0` **"All schedules"** (0x160028, list `0x1600a3`,
  handler `0x8808729a`). (The two tables titled "Calendar", 0x16003a / 0x16003e, are other windows that
  reuse that text.) The window-id name table at `0x883fe630` is one list across several modules, so a
  name's position is not its id.
- Events are stored as **alarm-service records** ("[MMIsch]OpenRecord ... alarm record"), so reminders
  ring through the alarm service. Not yet found: the record layout and the read / add / delete calls.
- Tags and colours do not exist in the stock data; they need storage of their own.
- **Event storage** (2026-11-27): 53 slots, ids 0-52 (0-9 alarms; the schedule list scans 10-29, i.e. 20
  calendar events). `0x88308c30(id)` returns the slot's 0x34-byte table entry in RAM (base + id * 0x34;
  NULL for id >= 53): +0 valid, u16 year / u8 month / u8 day at +0xe (and again at +0x1e), +0x24 repeat mode
  (0-5). `0x88309430(id, out)` = read event: copies the entry, then NV item `0x160001 + id` (0x10c bytes of
  content) to +0x34, then 0x202 more bytes - 0x344 in all. The "All schedules" window keeps `{u16 count;
  u16 ids[]}` (built by `0x8808608a`, filtered by date and repeat mode).
- **Decoded from calprobe's dump** (user's test events "Test one" 28-11-2026 10:15 once, "Weekly two"
  1-12 18:30 weekly, "Daily three" 30-11 09:00 daily → slots 10, 11, 12): +0 valid, +1 on, +4 u32 record
  number (7, 8, 9), +8 type (4 = calendar; alarms 1, slots 50-52 types 5 / 2 / 3), +0xe u16 year, u8 month,
  u8 day, u8 hour, u8 minute, +0x14 start date (y, m, d), +0x1a another date (meaning unclear), +0x1e end
  date (2099-12-31 = forever), +0x24 u32 repeat (0 once, 1 daily, 2 weekly), +0x28 weekday mask (bit 0 =
  Sunday; weekly on Tuesday = 0x04; default 0x3e), +0x2c 1, +0x30 900; content: +0x34 u16 title length,
  +0x36 UTF-16 title; +0x130.. ringtone settings. The stock calendar stores only a title (no place or
  description). Today's date: `TM_GetSysDate(&{u8 day, u8 month, u16 year, u8 weekday})`, kernel
  `0x8116d032`, called from the MMI through the ARM veneer `0x880d7648` (29 callers). The stock calendar's
  entry is `0x882ea078` (`MMK_CreateWin(0x8862ff94, 0)`; the menu row goes through `0x885616fe(6, entry)`,
  apparently a privacy check). Add / change: `0x8830bf84` looks for a free slot in 10..0x1d (add),
  `0x8830c096` works on one slot id 10..29; `0x88086746` counts the valid events.
- `sdk/include/sdk_cal.h`: reads the events (slots 10-29, type 4), today's date, repeat rules, date maths,
  opens the stock calendar. In the browser simulator: three sample events, today 2026-11-28.
- `sdk/apps/calplus` - **Calendar+** (API v2): Agenda (4 weeks), Day, Week and Month views; tags with
  colours (`EVTAGS.BIN` by slot, checked against the record number; optional `TAGS.TXT` "Name RRGGBB");
  `#` opens the stock calendar to add / edit (reminders stay with the alarm service). Checked in the
  simulator (screenshots of Agenda, Week, Month).
- `sdk/apps/calprobe` (research): writes all 53 slots (`read_event` only for valid ones) to
  `E:\APPS\CALPROBE\DUMP.BIN` (53 x 0x348 bytes) so the layout can be decoded on the PC from events with
  known contents. The stock Calendar is menu id 0x20 (hidden on the user's phone; `stepN2_nv_menu.sh --add 0x20`).

## Mods (2026-11-27): menu entries that open SDK apps, and the Mods tab

- **App manager v0.8 launchers:** `loader.ld` pins a `.launch` section at `0x88c00100`: eight `b.w` jumps,
  launcher k = `0x88c00100 + 4k` (Thumb). Launcher k opens the app named in `launchers.h` directly (no
  list; the state is freed when its window closes); an unnamed launcher opens the App manager.
  `menu_entry` stays at `0x88c00000`. The checked-in `launchers.h` names none; builds pass a generated one
  with `-DLAUNCHERS_FILE`.
- **`tools/build_mmi_mods.py MODS.json`:** `{"redirects": {"0x20": "CALPLUS.APP"}}` → the App manager with
  those launchers (`new_413.bin`) and every main-menu row of those menu ids (both tables, both styles)
  pointed at its launcher; Air Strike (0x1c) always → the App manager. Rows are rebuilt from the pre-SDK
  blocks (`src_330/367.bin`, original 366), every changed word must hold the row's stock handler, and the
  phone's blocks (a fresh `stepA1_read_mmi.sh`) must be the pre-SDK or last written version. Output
  `flashtest/sdk/mods/` + `plan.json`; `flashtest/stepA4_mods.sh` writes and verifies the blocks and records
  them as `applied_*.bin`. Calendar (0x20): 4 rows, stock handler `0x880f6ae3`, in blocks 330 and 367.
  `build_sdk_m1.py --app-only` (stepA3) keeps the launchers of the last plan.
- **Theme Studio, Mods tab** (`static/mods.js`, server `/api/theme/NAME/mods`, `/mods/build`,
  `/mods/TAGS.TXT`, `/appmgr/default`): the App manager's menu icon (images 1215 / 1246) and name (text
  4537) now live in the theme itself ("Use the Apps icon and name", or upload one picture for both sizes),
  so the Menu tab's simulator shows the Apps entry and a theme build carries it - no overlay stacking
  needed; menu entries → SDK apps (save, build); Calendar+ tag names and colours → `TAGS.TXT`.
  Tested against the real reads with a throwaway theme and a scratch `SDK_M1_DIR`.

## Open questions

- Decode `SJPG` (3 wallpapers). Work out the remaining `sfon` record-header fields (vertical metrics?).
- Test a built MMIRes on a spare phone (needs the write-capable loader).
- Animations: `SMOV`+`ARGB` (BE frame offsets, ABMP frames) are decoded to APNG. The one `VM` animation (multi-frame RLE BMP) and the data items / colour table (types 5/6) aren't decoded yet.
- Map the `cscs` names and module numbers to apps.
- Find where ringtones and sounds are stored. Resource type 2 is empty in every module.
- Confirm on a spare phone that a modified MMIRes boots. Static analysis says nothing checks it.
- How is `TF_Load` (the microSD .pac installer) triggered?
- Identify the `other/` regions (NV, file system).

## References

- spd_dump: https://github.com/ilyakurdyukov/spreadtrum_flash (issues [#43](https://github.com/ilyakurdyukov/spreadtrum_flash/issues/43) and [#44](https://github.com/ilyakurdyukov/spreadtrum_flash/issues/44), [PR #46](https://github.com/ilyakurdyukov/spreadtrum_flash/pull/46))
- Nokia-225-RE (TA-1282): https://github.com/FiremanMario9/Nokia-225-RE/issues/1
- GSM-Forum, no PAC available for the 235 4G: https://forum.gsmhosting.com/vbb/f826/nokia-3210-4g-nokia-235-4g-nokia-214-4g-flashing-3368277/
