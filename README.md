# mocor-builder

Tools to dump, understand and customise the firmware of the **Nokia 235 4G (2024, TA-1614)**, a Unisoc T107 (UMS9117) feature phone running Spreadtrum's MOCOR / Series 30+ OS.

With it you can:
- change the phone's **wallpaper, icons, font, texts, colours, sounds and boot logo**;
- rearrange the **main menu**: hide apps (for example the games), reorder them, or add built-in apps that aren't on the stock menu;
- **write your own apps** in C with the App SDK and run them from the memory card inside the stock OS (calls and SMS keep working): graphics, keys, timers, files, **mobile data, TCP/UDP and HTTPS (TLS)**;
- **mod the stock software**: point main-menu entries at your apps (for example the Calendar at **Calendar+**, which adds agenda, day, week and month views and colour tags to the stock calendar's events).

Everything is built and previewed on your computer, then written to the phone over USB. Every write is checked by reading it back, and can be undone from your own backup.

> **No firmware is included.** You work from a dump of *your own* phone. Its data, your IMEI and HMD's copyrighted resources stay on your machine (see `.gitignore`).

![From dump to custom theme](docs/images/workflow.svg)

## Status

| What | State |
|---|---|
| Dumping the whole NAND (raw, with spare) | ✅ verified: 0 bit errors over all 78,305 sectors |
| Extracting images, fonts, sounds, texts, colours | ✅ about 2,600 images; all formats decoded except a few animations |
| Theme Studio (web app with a simulated screen) | ✅ |
| Importing Nokia Series 40 `.nth` themes | ✅ icons, wallpaper, highlight, status bar, tones |
| Writing themes to the phone | ✅ tested on hardware |
| Main menu: hide, reorder, add apps | ✅ tested on hardware, through the phone's own settings (NV) |
| Running unsigned code | ✅ tested on hardware: the boot ROM accepts a boot0 signed with *your own* key (a type-0 certificate weakness); boot1 and kernel are patched to skip their checks. See NOTES.md, "Boot chain". |
| Boot menu key | ✅ tested on hardware: hold `0` at power-on to run a payload from flash instead of the phone OS. |
| App SDK + App manager | ✅ tested on hardware: an "Apps" entry in the main menu (own icon and name) lists `E:\APPS\*.APP` and runs them. API v1-v4: canvas window, keys, timer, drawing, sprites, files, mobile data, sockets, TLS. See [App SDK](#app-sdk). |
| Networking for apps | ✅ tested on hardware: mobile data with the phone's own APN settings, DNS, TCP/UDP, HTTP and HTTPS through the firmware's mbedtls (certificates not checked yet). |
| Calendar+ | Built (tested in the simulator): agenda / day / week / month views and colour tags for the stock calendar's events. |
| Mods (menu entries → apps) | Built: Theme Studio's Mods tab points stock menu entries at SDK apps; `stepA4_mods.sh` writes it. |
| mocor recovery | ✅ tested on hardware: a recovery-style boot menu (`recovery/`): reboot, run fpdoom from the SD card, back up the whole flash to the SD card (CRC-checked, same format as the PC dump), restore or install themes from the SD card (resource partition only), phone info, memory test (DRAM measured: 64 MiB), key test. All tested on hardware. |

## Theme Studio

A local web app (Python standard library, listens on `127.0.0.1` only) styled after Symbian S60. You can:
- browse every resource module;
- drop in images (with resize modes), a TTF/OTF font or sounds;
- edit texts in all 12 languages, the 55 UI colours, the boot logo and the main menu;
- import S40 themes.

A simulated 240×320 screen (lock screen, main menu, lists, text) shows the result with the converted font.

Two tabs go beyond themes:
- **Apps (SDK)**: builds the apps in `sdk/apps` (an `.APP` for the card and a WebAssembly build) and runs them in a simulated phone with an on-screen keypad and your keyboard. The same C code runs in the browser against a JavaScript version of the API. `#view=apps&run=calplus&keys=3` opens an app and presses keys.
- **Mods**: the App manager's menu icon and name (kept in the theme), stock menu entries that open SDK apps (built into an MMI patch), and settings for SDK apps such as the Calendar+ tag names and colours.

<p>
  <img src="docs/images/theme-studio-colours.png" width="48%" alt="Theme Studio: the 55 UI colours">
  <img src="docs/images/theme-studio-font.png" width="48%" alt="Theme Studio: converting a TrueType font for the phone">
</p>

*(Screenshots of the views without firmware graphics; the simulator shows your phone's own resources.)*

## What can be changed, and why

![Boot chain](docs/images/boot-chain.svg)

| Part | What we found |
|---|---|
| **Code** (boot0, boot1, kernel, MMI app) | Each image is RSA-2048 signed, and the secure-boot eFuse is set: on a stock phone, changing one byte boot-loops it. The boot ROM accepts a boot0 signed with your own key, though (`stepB*`); with the boot chain opened, a modified MMI app runs, and the App SDK and mods build on that. |
| **Resources** (`MMIRes`, an `sres0001` container) | Not signed or checksummed. Every image, font, text, colour, sound and the boot logo can be replaced. The container is rebuilt byte-exactly. |
| **Settings** (runtime NV) | Live in a flash translation layer (Spreadtrum *VSM*). The main menu is two NV items: the saved menu list and the item count. New copies are appended exactly as the firmware does, so nothing is erased. |
| **Download mode** | Lives in the boot ROM, so it's always available. That's how the phone is read, written and recovered. |

The full technical notes (NAND ECC, partition table, image, font and string formats, VSM, the menu internals) are in **[NOTES.md](NOTES.md)**. The roadmap is in [PLAN.md](PLAN.md).

## App SDK

Apps are small position-independent Thumb programs (`.APP`, a 32-byte header + code) written in C against `sdk/include/sdk.h`. The App manager (`sdk/loader/loader.c`, in a free block of the MMI partition at `0x88c00000`) loads them from `E:\APPS\` on the memory card, checks them (header, CRC-32), and runs them inside the stock OS through the firmware's own window, drawing, file, timer, network and TLS functions (addresses and how they were found: NOTES.md, "App SDK").

| API (`app.json` `"api"`) | Adds |
|---|---|
| 0 | a text window: title and text |
| 1 | a canvas window without controls: paint / key / timer / close events, `fill`, `text`, `redraw`, `timer`, `close` |
| 2 | `ticks`, `text_width`, `blit` (RGB565 sprites with a transparent colour), files in the app's own folder `E:\APPS\<NAME>\` |
| 3 | mobile data on/off, non-blocking TCP and UDP sockets; `sdk_dns.h`: name lookups without blocking |
| 4 | TLS (HTTPS) over a socket, through the firmware's mbedtls 2.24 (server certificates are not checked yet) |

Headers: `sdk_text.h` (safe UTF-16 text building), `sdk_dns.h`, `sdk_cal.h` (the stock calendar's events, today's date). Examples in `sdk/apps/`: `hello`, `info`, `demo` (keys and timer), `catch` (a small game with sprites and a saved best score), `nettest` (data → DNS → HTTP → HTTPS), `calplus` (Calendar+), `calprobe` (research).

```sh
python3 -I tools/build_app.py --all /path/to/card/APPS      # every app -> NAME.APP
python3 -I tools/build_app.py --wasm sdk/apps/catch out.wasm # browser build (Theme Studio does this for you)
```

Apps run with the UI's privileges: a crash restarts the phone. Keep stack frames small (big buffers via `api->alloc`), build text with `sdk_text.h`, and try apps in the simulator first.

## Getting started

### What you need

- A Nokia 235 4G (TA-1614). Other UMS9117 S30+ phones may work but are untested.
- Linux with Python 3 and Pillow (`pip install pillow`), plus `ffmpeg` for importing S40 ringtones.
- `clang` and `lld` (or an ARM GCC) to build the loader, and `libusb` for `spd_dump`.
- [ilyakurdyukov/spreadtrum_flash](https://github.com/ilyakurdyukov/spreadtrum_flash), cloned into `spreadtrum_flash_ilya/`. Build `spd_dump` there with `make`.

### 1. Enter download mode

1. Phone off, USB unplugged.
2. For **reading**, the battery may be out. For **writing**, keep the battery **in**: with USB power only, the phone resets during erases. Take the battery out and back in first so the phone is fully off.
3. Start the `spd_dump` command, then **hold `*` and plug in USB**. The phone appears as `1782:4d00`.

### 2. Build the loader and dump the phone

```sh
./flashtest/step0_build_loader.sh                 # builds loaders/t117_fdl1_write.bin from loader/t117_fdl
cd spreadtrum_flash_ilya
./spd_dump --verbose 0 --wait 300 fdl ../loaders/t117_fdl1_write.bin 0x6200 \
    blk_size 0x840 read_flash 0xf0000001 0 0x8400000 ../dump/nand_raw_oob.bin
cd ..
python3 -I tools/split_oob.py dump/nand_raw_oob.bin dump/nand_raw.bin dump/nand_raw.oob
python3 -I tools/dhtb.py dump/nand_raw.bin        # every signed image must say "hash OK"
```

**Keep a copy of `dump/` somewhere safe: it's your only way back.** It contains your IMEI and calibration.

### 3. Extract and start Theme Studio

```sh
python3 -I tools/extract.py dump/nand_raw.bin extracted/   # browsable tree + extracted/gallery.html
python3 -I tools/webapp/server.py                          # open http://127.0.0.1:8235/
```

To import Series 40 themes, put `.nth` files in `nth/`; they show up under **S40 themes**.

### 4. Flash

The scripts in `flashtest/` each run one `spd_dump` session, then verify by read-back. They ask before writing anything.

| Script | Does |
|---|---|
| `step1_readonly.sh` | Checks that the loader starts and reads correctly (writes nothing). |
| `step3_restore_original.sh` | Writes your original resource partition back (the undo for themes). |
| `step4_theme.sh [theme]` | Writes a theme built in Theme Studio. |
| `stepN1_read_nv.sh` + `stepN2_nv_menu.sh [menu.json\|--stock]` | Changes the main menu (fresh read first; don't boot in between). |
| `stepS_survey.sh`, `stepD_diag.sh`, `stepE_efuse.sh` | Read-only checks: compare with your backup, NAND diagnostics, eFuse dump. |
| `stepB_prepare.sh` + `stepB1`/`stepB2` | Opens the boot chain: boot0 re-signed with your key, boot1/kernel checks skipped. Undo: `stepB0_restore_boot.sh`. |
| `stepM_prepare.sh` + `stepM1_bootmenu.sh` | Boot menu key (`0`) and its payload. Undo: `stepM0_remove_bootmenu.sh`. |
| `stepR_usb.sh`, `stepR1_flash_recovery.sh` | mocor recovery: try it over USB (nothing written), then install it as the boot-menu payload. |
| `stepA1_read_mmi.sh` + `stepA2_sdk_hello.sh` | Installs the App manager (block 413) and points Air Strike's menu entry at it (needs the opened boot chain). Undo: `stepA0_undo_sdk.sh`. |
| `stepA3_update_app.sh` | Writes a new build of the App manager (block 413 only). |
| `stepA4_mods.sh` | Writes the mods built in Theme Studio's Mods tab (run `stepA1_read_mmi.sh` before building). |

The write loader only accepts the resource and app partitions, plus append-only writes in the NV area; it refuses everything else. Before running a write script, `flashtest/common.sh` must point at your loader and `spd_dump`.

## Repository layout

| Path | Contents |
|---|---|
| `sdk/` | App SDK: `include/` (headers), `loader/` (the App manager), `apps/` (example apps), `sim/` (the browser simulator's host), `menu/` (the Apps menu icon) |
| `tools/` | App and mod builders (`build_app.py`, `build_sdk_m1.py`, `build_mmi_mods.py`), container parser and rebuilder (`sres_pack.py`), image codecs (`sprd_abm.py`, `sprd_bmp.py`, `sjpg.py`), font converter (`sfon.py`, `ttf2sfon.py`), NAND ECC (`nand_ecc.py`), NV and menu (`nv_menu.py`), S40 import (`nth_import.py`), extractor, Theme Studio (`webapp/`) |
| `loader/t117_fdl/` | The custom FDL1, based on ilyakurdyukov's T117 loader and PR #46 (raw SPI-NAND reading). Adds raw read with on-die ECC off, guarded erase/program following the stock driver, append-only NV writes and diagnostics. |
| `flashtest/` | Step-by-step read, write and restore scripts with read-back verification |
| `research/` | Scripts behind some findings (`xref.py`: cross-references in the MMI image; BCH, VSM ext checks, `litpool.py`: literal-pool resolver for locating drivers in the kernel image; `codecmap.py`: analog-die accessor stubs; `scatter.py`: kernel region table + RW decompression; `regulators.py`: PMIC regulator table; `codec_ap.py`: SC2720 codec AP-side registers; `codecseq.py` / `codecstates.py`: codec register writes per call site and per state; `codecpath.py`: one concrete path with branches resolved and register state simulated from the measured cold dump) |
| `NOTES.md` | The research log: every format and finding, with addresses |

## Safety

- Everything that writes is guarded:
  - the loader refuses the boot, kernel and NV areas, except for blank pages in NV;
  - the NV tool only appends;
  - every script verifies by reading back.
- **On a stock boot chain, patching the signed code boot-loops the phone.** Download mode still works then, and restoring the original blocks fixes it. Themes never patch code; the App SDK and the Mods tab do (MMI blocks 330 / 366 / 367 / 413, after the boot chain is opened), always rebuilt from known originals and undone with `stepA0_undo_sdk.sh`.
- You're modifying your own device at your own risk. Keep your backup.

## Credits

- [ilyakurdyukov/spreadtrum_flash](https://github.com/ilyakurdyukov/spreadtrum_flash): `spd_dump` and the T117 FDL this loader is based on. Public domain; see `loader/LICENSE`.
- Icons: [FatCow Farm-Fresh](https://www.fatcow.com/free-icons) (CC BY 3.0), in `tools/webapp/static/vendor/fatcow/`.
- Nokia and Series 30+ are trademarks of their owners. This project isn't affiliated with Nokia or HMD Global.
