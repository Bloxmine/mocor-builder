# Plan: dumper, customizer and emulator for the Nokia 235 4G (and siblings)

Written 2026-11-25, after the first analysis session. See [NOTES.md](NOTES.md) for the technical findings this builds on.

# Goal (2026-11-27): an app SDK for the stock phone OS

**The end goal is to keep the stock MOCOR / Series 30+ system - calls, SMS, its working drivers - and
make it extensible: an SDK to write new apps and add them to the phone.** That is Route B in NOTES.md
("Custom OS / custom programs"). A bare-metal OS (Route A) can't make calls, so it is not the goal;
the codec bring-up work done for Route A is parked (NOTES.md, "The whole state machine, simulated").

## What is already in place

| Need | Status |
|---|---|
| Run modified MMI code | ✅ boot chain open; patched MMI images boot (hardware-verified) |
| A place to launch an app from | ✅ every main-menu row is `{menu_id, text_id, icon, icon2, handler, 0}` (`tools/mmi_menu.py`); pointing a row's `handler` at our code is a one-word patch in a table this project already patches on hardware |
| Show/hide/reorder menu entries | ✅ via NV (`tools/nv_menu.py`) |
| Load files from the memory card | ✅ in our own code (recovery); in the stock OS: its own file API, to locate |
| An existing app engine to target | ✗ none (no MRP/Java/Lua). The MMI is MOCOR's MMK applet framework (`mmk_app.c`, `mmk_applet.c`, `mmk_window.c`, `mmk_msg.c`, `mmk_timer.c`, `mmi_applet_table.c`) on ThreadX |
| Recovery if a patch crashes the MMI | ✅ download mode is in the boot ROM; restore the block |

## Shape of the SDK

1. **A loader inside the stock MMI.** A small Thumb routine patched into the MMI image and reached from a
   main-menu row's `handler`. It reads `APPS/<name>.BIN` from the memory card into RAM with the stock
   file API, then calls the app's entry with a pointer to an API table.
2. **An API table** of stock-OS functions: windows (create / close / redraw), drawing (text, rectangles,
   images), key and timer messages, memory, files, sound playback - the MMK/GUI functions the stock apps
   use. The firmware is statically linked with no import table, so the addresses are found once per
   firmware version (assert strings name 856 source files) and shipped as a table. **Apps never see raw
   addresses**: the SDK's ABI is the table's layout, so an app built once runs on any firmware version
   that has a table.
3. **The SDK proper**: a C header for the API, a linker script and start file, a build script that
   produces `.BIN` apps, examples, and docs.
4. **A launcher**: one menu entry that lists `APPS/*.BIN` and runs the chosen one, so adding an app
   means copying a file to the card - no reflashing.
5. Optional later: a Lua (or MicroPython) runtime packaged as one native app, so apps can be scripts.

## Milestones

| # | Milestone | Proves |
|---|---|---|
| M0 | Research: the handler's calling convention; where loader code can live; the stock "open window", file and memory functions | ✅ mostly done 2026-11-27 (NOTES.md, "App SDK, M0"): handlers are `void(void)`; `MMK_CreateWin` = `0x885644e0` and the window-table format decoded; `MMK_CloseWin` likely `0x880e75ae`; open-window message likely `0xf021`. Open: other message IDs; code placement - appending after the image looks right (16 MiB demand-paged-looking window) but is unproven, and M1 doubles as the test. File/memory APIs deferred to M2. |
| M1 | **Hello, world from the main menu**: a patched menu row runs code that shows a window with text and returns on the right soft key | ✅ **done on hardware 2026-11-27**: appended code is paged in and runs; M1.1 closes on Back; M1.2 shows our own title and text through the stock text control. Built as: `sdk/m1/hello.c` (68 bytes at `0x88c00000`, NAND block 413) opens a window titled HELLO; Air Strike's menu handler points at it. `flashtest/stepA1_read_mmi.sh` (read) → `stepA2_sdk_hello.sh` (write) → `stepA0_undo_sdk.sh` (undo). Also answers whether code appended after the image is paged in |
| M2 | **App packages on the SD card.** A small loader in the MMI reads an SDK-format package (e.g. `APPS/NAME.APP`) into RAM and runs it with API table v0 | ✅ **works on hardware 2026-11-27**: `sdk/loader/loader.c` (block 413) loads `E:\APPS\HELLO.APP` (`sdk/apps/hello`, built by `tools/build_app.py`, format in `sdk/include/sdk.h`) and runs it |
| M3 | **App manager** (user's idea): list, run, install apps; API table v1 (events: keys, timers), more examples | ⏳ step 1 verified 2026-11-27 (App manager lists and runs `E:\APPS\*.APP`; examples `hello`, `info`). Step 2 verified: v0.3 uses the stock list control (arrow keys), and `themes/sdk-apps` gives the menu slot an "Apps" icon and label. Step 3 verified on hardware: **API v1** (canvas window, paint/key/timer/close events, fill and text drawing, one timer; `sdk/apps/demo`). Step 4 verified on hardware: **API v2** (ticks, text width, blit, files; `sdk/apps/catch`). Step 5 verified on hardware: **API v3 network** (mobile data + non-blocking TCP/UDP, DNS over UDP in `sdk_dns.h`; `sdk/apps/nettest`). Step 6 verified on hardware: **API v4 TLS** through the firmware's mbedtls 2.24 (encrypted, certificates not checked yet). Next: certificate checking (CA bundle or pinning) |
| M4 | **Packages linked to menu entries** (user's request, 2026-11-27): each installed app gets its own entry in the stock main menu and launches its package - see below | adding an app = copying a package and installing it |
| M5 | **IDE with a visual app builder** (user's request, 2026-11-27): grow Theme Studio (`tools/webapp`) into the SDK's IDE - see below | ⏳ step 1 done 2026-11-27: Apps tab builds apps (.APP + wasm) and runs them in a browser simulator of API v1/v2. Next: visual builder. Goal: an app can be designed, built and previewed in the browser without writing C |

### Packages and menu entries (M2-M4 design direction)

- **Package format** (SDK-defined): a header with magic, SDK/API version, entry offset, size and CRC; the
  app's name (per language) and icons (the menu uses 76x76 for the grid and 160x160 for the big-icon
  style); then the code. Code is built position-independent or relocated by the loader, since its load
  address is a RAM buffer.
- **Menu slots.** The main menu is `{menu_id, text_id, icon, icon2, handler}` rows plus the NV list of
  shown ids (`tools/nv_menu.py`, hardware-verified). A set of rows becomes *app slots*: each slot's
  handler is a tiny stub `run_slot(k)` that loads whatever package is installed in slot k. Showing,
  hiding and ordering slots uses the existing NV path.
- **Names and icons.** A row's `text_id` and icons are resource ids, and the resource partition is
  already writable from the SD card by mocor recovery ("Restore from SD card"). So *installing* an app
  can mean: recovery writes the slot's name strings and icons into the resources and records the slot →
  package mapping on the card; the next boot shows it in the menu. (Alternative to investigate: setting a
  menu item's text from a string at runtime, which needs no resource write.)
- **The App manager** (user's idea, 2026-11-27): one program that is *always installed* on the phone
  and manages the rest. It is the natural growth of the code that already lives in MMI block 413 (the
  M2 loader): its own permanent menu entry ("Apps") lists the packages on the card, runs them, and
  installs, removes or changes them.
  - **Installed state lives on the card, not in flash.** "Installed in menu slot 3" is a line in a file
    such as `E:\APPS\MENU.CFG`; each slot's menu handler is a fixed stub that asks the loader for
    "whatever slot 3 holds". Installing, removing or swapping apps then never writes flash from inside
    the running OS (where the kernel's FTL is live), so a mistake can't damage the firmware - the worst
    case is a slot that opens nothing. Flash writes stay where they are safe today: the one-time setup
    of the slots, and mocor recovery.
  - **Names and icons** of slot entries are resources; until a runtime "set menu item text" call is
    found, the App manager shows them in its own list, and recovery can write them into the resources.
  - **Modify:** rename, reorder or remove packages, and give each app its own data folder on the card
    (`E:\APPS\<NAME>\`) for settings and saves.
- **Install / remove** in mocor recovery remains possible as a fallback, since it already reads the card
  and writes the resource partition safely.

### IDE and visual app builder (M5 design direction)

Theme Studio (`tools/webapp/server.py`, `127.0.0.1:8235`) already has what an IDE needs around the code:
a simulated 240x320 screen matched to photos of the phone, the real fonts, icons and strings decoded
from the dump, a build step, and flash scripts with read-back verification. The SDK side grows into it:

- **Project = an app folder** (`sdk/apps/NAME/`: C sources + `app.json`). `app.json` already carries the
  API version and name; it gains the icon and the visual layout. Build = `tools/build_app.py`, output an
  `.APP` to copy to `E:\APPS\` (later: straight to the card or phone).
- **Visual builder.** Screens are drawn on the simulated canvas from blocks that map 1:1 to API v1 calls
  (filled rectangles, text in a size and colour, later images), and events are wired to actions (key →
  move / change screen / start timer). The builder writes `app.json` + generated C (a table-driven
  runtime app), so a designed app is built and run exactly like a hand-written one, and C can be mixed in.
- **Simulator.** The same API v1 implemented in JavaScript (fill, text with the phone's font, keys from
  the keyboard or an on-screen keypad, timers) previews an app before it goes to the phone. The demo
  app and the hardware results are the reference for matching it.
- **Icon and name** use the theme pipeline that made `themes/sdk-apps` (menu icon images + strings).
- Order: API v1 on hardware first (the builder can only offer what the phone does), then the simulator
  for v1, then the visual editor on top.
- **Network apps** (user's goal, 2026-11-27: a messaging app, a newer web browser): need API v3 -
  sockets and data activation, then TLS (the firmware has mbedtls, used by Puffin). A browser also needs
  an HTML/CSS layout engine small enough for 64 MiB and a 240x320 screen; a messenger needs a protocol
  the phone can speak directly (e.g. a small relay server, or a light protocol over TLS).

## Risks

- **The MMI's cooperative model.** Stock apps are MMK windows driven by messages; an app that blocks
  freezes the phone. The SDK has to make the message-loop style the default.
- **Per-firmware addresses.** Handled by the table (above); a firmware update needs a new table.
- **A crash in the MMI boot-loops the phone.** Download mode and block restore are the way back, as for
  every MMI patch so far. Test from the menu, not at boot, so a bad app can't stop the phone booting.

---

## Goals

1. **Dumper:** lets any owner back up their phone safely, without needing to understand any of this.
2. **Customizer:** replaces icons, fonts and sounds, removes built-in apps (games and the like), and flashes the result.
3. **Emulator:** boots the dumped ROM on a PC, so customizations can be previewed (and developed) without risking a phone.

## Where we stand

| Area | Status |
|---|---|
| Entering download mode | ✅ battery out, hold `*`, plug in USB |
| Running our own code on the phone | ✅ boot ROM is `SPRD3` (no secure boot), and custom FDL1 runs |
| Reading the NAND | ✅ raw main + spare, verified by DHTB SHA-256 |
| Writing the NAND | ❌ no write-capable loader yet. ✅ The ECC/spare layout is solved (`tools/nand_ecc.py`). |
| Resource container (`sres0001`) | ✅ fully parsed, ✅ byte-exact rebuild with resizing (`sres_pack.py`), ✅ BMP/ABMP/ABMR/sabm (1353/1356 images), ❌ SJPG, ✅ strings, ✅ font (decode, encode, TTF→sfon converter) |
| Sounds | ✅ 66 in the common module (MIDI/WAV/MP3), extracted and replaceable |
| App list / menus | ❓ not located yet. Probably in the MMI code image and/or NV config. |
| Signature chain | ✅ opened on hardware: the boot ROM accepts an own-key type-0 boot0; boot1 and kernel are patched to skip their checks; modified MMI apps boot. |

## Guiding principles

- **Read before write, verify after.** Every tool checks hashes and ECC before trusting data, and re-reads after writing.
- **The user's NV data (IMEI, calibration) is never shared and never overwritten** unless they explicitly restore it.
- **A second, sacrificial phone** (a Nokia 235 4G or a sibling on the same chip, about €40–60 second-hand) should be used for all write experiments. Bricking the daily phone isn't an acceptable experiment.
- **Python core library + thin front-ends.** One library (`nokiafw`) does the parsing and building. The CLI, GUI and emulator all use it.
- **No redistribution of HMD firmware.** The tools work on the user's own dump. Distributed themes contain only the user-made assets, as a diff or patch against the stock firmware.

---

## Phase 0: finish the analysis (prerequisite for everything)

| Task | Approach | Done when |
|---|---|---|
| Decode `ABMP`/`ABMR` (725 images, most of the colorful icons) | Find the decoder in `11_mmi_app.bin` with Ghidra. Header = size + palette, then a compressed index/alpha stream. Use known images to check. | All 725 render as believable PNGs with alpha |
| Decode `sabm`, `SJPG` | Same approach. SJPG is likely JPEG with fixed tables. | Wallpapers render |
| ~~Strings (type 3)~~ | ✅ done: Latin-1 / UTF-16 per string | ✅ |
| ~~Font (`sfon`, module 0 type 4)~~ | ✅ done: Noto Sans subset, TrueType glyf with compact headers, `tools/ttf2sfon.py` | ✅ |
| Sounds | Search for MIDI/MP3/AMR/WAV signatures in all regions, including the `other/` file system | Ringtones extracted and playable |
| Module → app mapping, `cscs` names → files | `cscs` records carry an app-module ID. Cross-reference with strings. | Folders named `camera/`, `games/…` instead of `module_27/` |
| Identify the `other/` regions | NV item format (Unisoc NVITEM), FAT/flash file system detection | Each region labelled |
| **Signature chain** | Disassemble boot0 (`verify boot1`) and boot1. Check whether `sres` is hashed anywhere. | Clear answer: can we modify `sres` freely, and the code images only by patching the bootloader? |

Phase 0 is all offline work on the dump and needs no phone access. The **signature chain** answer decides how hard Phase 3 is.

## Phase 1: dumper (the first public deliverable)

Most of it already works. It needs packaging.

1. **`nokiafw dump`**:
   - waits for the phone and explains the battery-out + `*` key procedure
   - loads the raw-read FDL
   - reads main + spare, then splits them
   - verifies the DHTB hashes and the BCH parity (implement the BCH-12 check in Python)
   - writes a timestamped folder with a manifest
2. **Ship a prebuilt `t117_fdl1_raw.bin`** with its source. Build reproducibly in CI with clang.
3. **Platform support.** Linux (libusb + udev rule) first, then Windows (WinUSB via Zadig, or libusb-win32) and macOS.
4. **Per-model profiles.** Boot key, NAND geometry and known offsets per TA number. A community-contributed table of tested models.
5. **Upstream contributions.** Our on-die ECC finding (and a `NAND_CFG_B0` option) should go to PR #46 / spreadtrum_flash. It affects everyone using that PR on phones like this.

**Risk:** low. Read-only. The loader changes no persistent state.

## Phase 2: viewer / extractor GUI

- Turns the current `extract.py` + `gallery.html` into a proper resource browser: images, strings per language, fonts and sounds, all searchable by name.
- Doubles as a **theme preview**: shows the main menu, status bar and idle screen built from the real assets at the real 240×320 size. That gives most of the value of an emulator for theming, at a fraction of the effort.
- Tech: a local web app (Python backend + static frontend) or Qt. Web is easiest for cross-platform use.

## Phase 3: write path (the critical, risky part)

**Status 2026-11-25:** the loader write support is written (`WITH_NAND_WRITE`, MMIRes-only guard), based on the stock kernel's NANDCTL micro-programs. `tools/flash_plan.py` generates the commands. Next: build it and test restore on a spare phone.


1. **Write-capable FDL**:
   - extend `t117_fdl` with SPI-NAND program (`0x02`/`0x84` + `0x10`) and block erase (`0xD8`)
   - spare layout + BCH parity are **solved**: generate them on the PC (`tools/nand_ecc.py`) and write the raw 2112-byte pages, so the FDL needs no ECC logic
   - handle bad blocks: skip them, and respect the existing bad-block table
2. **Test only on the sacrificial phone.** Erase and rewrite a single unused block, re-read, compare. Then rewrite `sres` with its *original* content and confirm the phone still boots.
3. **Full-restore path first.** Before any modding, the tool must be able to write a complete backup back to the phone and boot it. That is the safety net for everything after it.
4. **Signature handling**, depending on the Phase 0 result:
   - **`sres` not verified (the current finding):** the customizer only rewrites `sres`, and no signature work is needed. This is the easiest case.
   - **`sres` verified by boot1 or the kernel:** patch the verifier. Because the boot ROM is `SPRD3`, a patched boot0/boot1 can run unsigned and switch verification off further down. That works, but it's riskier, and it's per-firmware-version.

**Risk:** high. Gate each step on success on the sacrificial phone.

## Phase 4: customizer v1 (icons + wallpapers + boot logo)

**Status 2026-11-25: the offline pipeline and a GUI are done.** `tools/build_mmires.py` turns a theme folder of PNGs, a TTF and sounds into a verified MMIRes image, with NAND pages and a preview gallery. **Theme Studio** (`tools/webapp`) is the web GUI with a simulated screen. Missing: writing to the phone. The loader code is written but untested on hardware (Phase 3).


- **Resource repacker:** rebuild `sres0001` from the extracted tree (recalculating offsets and tables), with byte-identical round-trip as the first test.
- **Encoders** for RLE BMP (easy) and ABMP/ABMR (after Phase 0). Import from PNG, with automatic resize and palette reduction.
- **Size budget.** The `sres` area has some spare room before the next used block. Show remaining space and refuse to build when it doesn't fit.
- **Theme package format:** a zip with a manifest (target model + firmware version), PNGs keyed by symbolic name (`IMAGE_MAINMENU_ICON_CAMERA`), and optional font and sounds. It contains no HMD data.
- **Flow:** dump (or reuse the backup) → apply theme → preview → flash `sres` only → verify → reboot.

## Phase 5: customizer v2 (fonts, sounds, removing apps)

- **Fonts:** convert TTF/OTF into the `sfon`/SPRD_FONT format at the sizes the UI uses. Language coverage matters: Latin, plus Cyrillic/Greek/Turkish for the shipped languages.
- **Sounds:** replace ringtones and system sounds once their location and format are known. They may sit in a file-system region, which could be simpler than `sres`.
- **Removing apps (for example the games):**
  1. ✅ *Hide* them by removing their menu entries: done (`tools/mmi_menu.py`, Theme Studio "Main menu"). The menu is a static table in the MMI app plus NV item 0x2a8, and no signature work is needed.
  2. *Free space* by deleting the app's resources from `sres`. That's easy, but on its own it doesn't remove the menu entry.
  3. Look for an operator/customer configuration (NV items, `cscs`, "vendor conf" strings exist) that already switches apps off. That would be the cleanest route.

## Phase 6: emulator

| Stage | What | Effort |
|---|---|---|
| 6a | **Theme preview** (Phase 2): static rendering from real assets | Weeks |
| 6b | **Partial execution**: Unicorn/QEMU-user style. Load `11_mmi_app.bin` and `10_ps_kernel.bin` at their load addresses, stub RTOS calls and hardware, run the MMI drawing code into a framebuffer. Feed key events. | Months |
| 6c | **Full machine** in QEMU (or a custom emulator) for UMS9117: Cortex-A7, interrupt controller, timers, SPI LCD controller, keypad, NANDC (backed by the dump), ADI/PMIC, UART. Boot from boot0. The modem side stays stubbed, so there's no network. | Many months; a community-scale effort |

Notes:
- ilyakurdyukov's projects (fpdoom, custom FDLs for SC6531/T117) document a lot of the peripheral registers. Reuse that knowledge, and talk to that community early.
- The boot ROM dump (`brom.bin`) and the `402e0000` register block help with early-boot emulation.
- A useful intermediate tool: **a UART/debug log tap on the real phone**, if a debug UART can be found. It shows real boot behavior to compare the emulator against.

### Alternative write path: the built-in `.pac` installer

The kernel contains `TF_Load`/`WFOTA_Load`, which installs `.pac` partitions ("Download MMIRes"…) from storage, with version, product-name and CRC checks. If its trigger can be found and a `.pac` holding only MMIRes is accepted, end users could install themes from a microSD card with no USB tools at all. Worth investigating in Phase 0/3.

## Status of the "more editing" features (2026-11-25)

| Feature | Status |
|---|---|
| Texts (all 8,343 strings × 12 languages) | ✅ editable in Theme Studio, built into MMIRes |
| UI colours (55 named) | ✅ editable, built in, used by the simulator |
| Boot logo | ✅ replaceable (RLE BMP encoder) |
| S40 theme import | ✅ with an icon mapping dialog |
| Animations, layout records (type 7), data items (type 5) | ⏳ extracted; not decoded or editable yet |
| NV defaults (ringtone slot, volumes, APNs) | ⏳ factory NV image format solved (`{u16 id, u16 len}` records at 0x80000 / 0x1a0000; menu = item 0x2a8). The runtime copy lives in the FTL, and writing it is still out of scope (IMEI, calibration). |
| Removing apps / menu changes | ✅ hardware-verified through the phone's own NV settings (items 0xca0 + 0x2a8, `tools/nv_menu.py`): hide, reorder, add built-in apps. Theme Studio's Main menu editor. No code is changed (the app code is signed). |
| Native programs over USB (fpdoom) | ⏳ ready to try on hardware; no flashing needed |
| App loader + SDK (+ Lua/MicroPython) | ⏳ unblocked: the boot chain is open on hardware (custom boot0 signed with our own key, boot1/kernel checks skipped). Boot-menu key done (offline-checked): holding `0` at power-on loads a payload from flash (blocks 605+). Next: the recovery menu below. |
| Java (J2ME) | ✗ no JVM in the firmware; not planned |

## Recovery-style boot menu ("hold 0 at power-on")

Goal: a recovery menu in the style of the classic Android custom recoveries. A text list on a dark screen, a title bar and a highlighted row, moved with Up/Down, chosen with the centre key, Back with the right soft key, and a log area at the bottom. It's our own design and name; nothing is copied.

| Step | What | State |
|---|---|---|
| 1 | boot0 hook: key `0` held → load blocks 605.. instead of boot1 (`tools/bootmenu/hook.S`) | ✅ hardware-verified 2026-11-26 (backlight-blink payload) |
| 2 | First payload: fpdoom's SD loader run from flash (games from the SD card with one key) | ✅ works |
| 3 | The menu program, a `--dram` payload linked at 0x80100000. Display, keypad and SD/FAT come from fpdoom's public-domain UMS9117 code (LCD 0x8181b3 handled as ST7789P3); NAND comes from our loader (`loader/t117_fdl/nand.c`). | ✅ v0.1 hardware-verified 2026-11-26 (USB and flash): Reboot, Run from SD, Phone info, Key test (`recovery/`, `stepR_usb.sh`, `stepR1_flash_recovery.sh`). v0.2 adds **Back up to SD card** (whole flash, raw; `tools/check_backup.py`): ✅ hardware-verified 2026-11-26 (v0.2.4, CRC OK, every difference from the PC dump explained). v0.3 adds **Restore from SD card** (resource partition only, blocks 445–604; `.THM` themes or the resource part of a backup; compare, erase, program, read back): ✅ hardware-verified 2026-11-26 (no-op restore, theme install, restore from backup) |
| 4 | Entries: **Boot normally** (load boot1, blocks 2–3, and jump, as boot0 does) · **Run from SD card** › (fpbin list) · **Backup to SD** › (boot chain, MMIRes, NV area, with a hash file) · **Install from SD** › (themes = MMIRes images; later our own signed-by-you package format with a manifest and hashes) · **Advanced** › (USB download mode, phone info: chip/NAND id, secure-boot fuse state, battery; key test) · **Power off** | planned |
| 5 | Custom OS / ROM slot: the same mechanism, a bigger payload (up to 4 MiB in 605–636) or chain-loading from the SD card | ✅ **feasibility answered 2026-11-26**, see NOTES.md "Custom OS / custom programs". Custom programs already run (mocor recovery, fpdoom). A bare-metal OS is possible but **can never make calls**: the whole GSM/LTE stack (NAS/EMM/ESM/RRC/RLC/CC) is inside the signed kernel image on the same Cortex-A7. Keeping cellular means keeping that kernel and replacing or hooking the MMI app instead, which is statically linked to the kernel at absolute addresses with no import table. RAM budget settled: **64 MiB** measured on hardware (recovery v0.4 Memory test), ~48 MiB of it free. Next: the audio driver, the biggest gap for a bare-metal OS — mapped offline: codec enable gate (AON APB reg 0 bits 17-18), AP-side block `0x40000000`, analog banks `0x40608700`/`0x40608800`, playback state machine; plus the PMIC regulator table (SD/USB/SIM/camera power). ✅ Hardware (recovery v0.5): the enable gate switches cleanly through its SET/CLR aliases, and the block at `0x40000000` reads live with the stock driver's init values at `+0x10`/`+0x14`. No sound yet. |

Toolchain: the menu builds with `arm-none-eabi-gcc` + `arm-none-eabi-newlib` (fpdoom's runtime needs newlib's headers) or freestanding clang like the loader.
Safety rules stay the same: a menu entry that writes asks for confirmation, writes only to the allowed areas and verifies by read-back. Download mode in the boot ROM is always the way back.

## Suggested order and milestones

1. **Phase 0:** ABMP decode, signature-chain answer, sounds location. ← next
2. **Phase 1:** `nokiafw dump` CLI, published together with the upstream PR feedback.
3. **Phase 2:** resource browser + theme preview.
4. Buy a **sacrificial phone**, then do **Phase 3** (write path, full restore).
5. **Phase 4:** first real theme on a phone (icons + boot logo).
6. **Phase 5:** fonts, sounds, removing apps.
7. **Phase 6b/c:** emulator, ideally with community help.

## Open risks

- **Per-firmware-version offsets.** HMD OTA updates may move things. The tools must parse structures, never hard-code offsets.
- **Unknown integrity checks** on `sres` or NV could brick the phone or reset it to factory settings after flashing. Hence the sacrificial phone and the restore path.
- **Sibling models** (Nokia 225/3210/220 4G 2024, 2660, 110 4G…) share the chip but differ in boot key, NAND chip and layout. Support them only once someone has actually tested them.
- **Legal and privacy.** Never distribute HMD firmware or other people's dumps. The dumper should warn that dumps contain the IMEI.
