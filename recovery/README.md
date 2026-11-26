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
| Phone info | Chip id, display panel id, boot0's key scan. |
| Key test | Shows each key's hardware code and keymap value. |

## Build

`python3 -I tools/build_recovery.py` (clang, ld.lld, llvm-objcopy). The image is linked at 0x80100000 with a DHTB
header and entry at +0x200. Three data blobs are appended from your own files; they're not in the repository:
- `pinmap.bin` and `keymap.bin` (from your firmware, made by `fphelper_t117`);
- fpdoom's `sdboot_t117.bin`, with its DRAM init skipped because boot0 already did it.

## Credits

The hardware code (display over SPI1 and the LCD controller, pin table, keypad, backlight, watchdog) and the
8x16 font come from [fpdoom](https://github.com/ilyakurdyukov/fpdoom) by Ilya Kurdyukov, which is public domain
(Unlicense). The panel settings are the ones that work on this phone: config 0x8888b6 (ST7789P3),
`--spi_mode 1`, backlight `rgbw=0x14`.
