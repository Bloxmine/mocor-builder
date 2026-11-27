# mocor recovery

A recovery-style boot menu for the Nokia 235 4G (TA-1614): a text list on a dark screen, moved with Up/Down,
chosen with OK (or the left soft key, or the number keys), with the right soft key for Back.

It runs as the boot-menu payload: the custom boot0 loads it from flash block 605 when **0** is held at
power-on (`tools/bootmenu/hook.S`). It can also be started over USB without flashing anything
(`flashtest/stepR_usb.sh`).

| Entry | What it does |
|---|---|
| Reboot system now | Watchdog reset. With 0 released, the phone boots normally. |
| Run from SD card (fpdoom) | Starts fpdoom's SD loader (from IRAM, like the boot ROM), which runs `fpbin_t117/fpmain.bin`. |
| Back up to SD card | The whole flash (135 MB) to `MOCOR/NANDxxxx.BIN` on the card, raw pages with spare, the same format as the PC dump (`dump/nand_raw_oob.bin`). A `.TXT` next to it has the CRC32. Check it on the PC with `tools/check_backup.py`. Takes several minutes; RSK cancels. |
| Restore from SD card | Writes the **resource partition only** (blocks 445–604: theme, texts, sounds; never boot, code, settings or the menu itself). Sources in `MOCOR/`: `NAME.THM`, a theme build (Theme Studio's `mmires_pages.bin`, renamed), or `NANDxxxx.BIN`, a backup (only its resource blocks are used). The source must start with the `sres0001` container in the static page format. Each block is compared first and skipped when unchanged; otherwise it's erased, programmed and read back (one retry). |
| Phone info | Chip id, display panel id, boot0's key scan, the DRAM size once Memory test has run, and AON APB register 0 as boot0 left it (`aud` = bits 17-18, the audio codec's enable gate; read once at startup, before any of our init, never written). |
| Advanced › Memory test | Measures the DRAM size by looking for address aliasing (see below). Writes nothing persistent. |
| Advanced › Audio gate probe | Asks first. Sets AON APB register 0 bits 17-18 (the audio codec's enable gate) through the SET alias `0x402e1000`, as the stock codec driver does, reads the codec's AP-side block `0x40000000`-`0x4000003c` with data aborts caught, then clears only the bits it set through the CLR alias `0x402e2000`. Shows the register before / on / after and the 16 words. No flash, NV or PMIC writes. A bus stall can't be caught: if the phone freezes, take the battery out - nothing persistent has changed. |
| Advanced › Analog codec dump | Read only. The audio codec's analog-die registers - `0x40608700`-`0x4060877c`, `0x40608800`-`0x4060883c` and the enable/reset registers `0x40608c00`-`0x40608c14` - 16-bit, four per row, OK / Down for the next page. Uses a bounded ADI read (`adi_read_to()`, ~3 ms) and shows `----` for a read that doesn't complete. |
| Advanced › Codec power probe | Asks first. Step 0 of the stock codec power-up: `0x40608c08 \|= 0x10` (the codec's power bit) as a read-change-write that writes every other bit back as read - the same kind of access recovery's backlight init already makes to that register on every start. Waits 5 ms, reads both codec banks (`0x40608700`-`77c`, `0x40608800`-`83c`) with the bounded ADI read, then clears the bit again if it set it. Shows the register before / on / after, a count of non-zero registers and the banks. No other analog-die register is written. |
| Advanced › Key test | Shows each key's hardware code and keymap value. |

## Memory test

A DRAM controller decodes only as many address bits as the chip has, so an access *S* bytes above a cell
comes back to that same cell when *S* is the memory size. The test writes a marker to a scratch cell at
`0x80200000` and looks for it reappearing *S* bytes higher, doubling *S* from 16 MiB to 256 MiB, and
confirms each hit in the other direction so a stuck bus can't look like an alias.

The only address written below 16 MiB is that scratch cell. Every probe target is at or above
`0x81300000`, which is above everything the program uses (image `0x80100000`, BSS and framebuffer
`0x80400000`, buffers `0x80800000` and `0x80900000`, abort/undef stacks `0x80e00000`, stack
`0x80f00000`). So a target either aliases back into our own scratch cell, or lands in DRAM nothing is
using, or doesn't decode at all - and that last case raises a data abort, which `mem_guarded()`
(`start.S`) catches by long-jumping back instead of showing the crash screen. Skipping the faulting
instruction would not be safe, because Thumb instructions are 2 or 4 bytes wide. No flash, NV or PMIC
register is touched.

The MMU and D-cache are off, so these are real accesses to the memory controller, with no cache or
page-table aliasing to confuse the result. Run it over USB (`flashtest/stepR_usb.sh`) to measure without
flashing anything.

On the Nokia 235 4G (TA-1614) it reports `aliases at 0x84200000`, i.e. **64 MiB** at
`0x80000000`-`0x84000000` (verified on hardware 2026-11-26).

## Build

`python3 -I tools/build_recovery.py` (clang, ld.lld, llvm-objcopy). The image is linked at 0x80100000 with a DHTB
header and entry at +0x200. Three data blobs are appended from your own files; they're not in the repository:
- `pinmap.bin` and `keymap.bin` (from your firmware, made by `fphelper_t117`);
- fpdoom's `sdboot_t117.bin`, with its DRAM init skipped because boot0 already did it.

SD card and FAT32 (with writing) come from fpdoom's `sdio.c`, `microfat.c` and `fatfile.c`, copied into `fp/` (`sdio.c` only gains timeouts on its busy-waits). Before SD access the menu runs fpdoom's `init_t117()` (clocks, PMU, ADI), as sdboot does; without it the SD controller hung on "Mounting". They're built with small shim headers instead of a C library. NAND reading uses the boot ROM's micro-program, as in `loader/t117_fdl/nand.c`. The MMU and D-cache stay off, so DMA needs no cache maintenance; the I-cache is on.

## Credits

The hardware code (display over SPI1 and the LCD controller, pin table, keypad, backlight, watchdog) and the
8x16 font, as well as the SD card and FAT code in `fp/`, come from [fpdoom](https://github.com/ilyakurdyukov/fpdoom) by Ilya Kurdyukov, which is public domain
(Unlicense). The panel settings are the ones that work on this phone: config 0x8888b6 (ST7789P3),
`--spi_mode 1`, backlight `rgbw=0x14`.

## Testing the FAT code on a PC

`recovery/test/fat_sim.c` (write) and `fat_read.c` (list, seek, read) run the same FAT code (`fp/`) against a disk image:

```sh
cc -O1 -iquote recovery/fp -DFAT_WRITE=1 -o fat_sim recovery/test/fat_sim.c recovery/fp/microfat.c recovery/fp/fatfile.c
truncate -s 1G sd.img && printf 'label: dos\nstart=8192, type=c\n' | sfdisk -q sd.img
mkfs.fat -F 32 --offset 8192 sd.img 520192 && ./fat_sim sd.img 135
```

Known limitation: the FAT32 "free clusters" hint (FSInfo) isn't updated. Linux recounts it; Windows may show the wrong free space until `chkdsk`.
