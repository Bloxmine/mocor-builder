/* mocor recovery: hardware access for the UMS9117 (Nokia 235 4G).
 * Display, pins, keypad, backlight and watchdog follow fpdoom's ums9117 code (public domain,
 * github.com/ilyakurdyukov/fpdoom), reduced to what this phone uses. */
#ifndef HW_H
#define HW_H

#include <stdint.h>
#include <stddef.h>

#define MEM4(a) (*(volatile uint32_t *)(a))
#define MEM2(a) (*(volatile uint16_t *)(a))

#define LCD_W 240
#define LCD_H 320

/* fpdoom key values (keymap.bin entries) */
enum {
	KEY_DIAL = 0x01, KEY_UP = 0x04, KEY_DOWN = 0x05, KEY_LEFT = 0x06, KEY_RIGHT = 0x07,
	KEY_LSOFT = 0x08, KEY_RSOFT = 0x09, KEY_CENTER = 0x0d, KEY_HASH = 0x23, KEY_STAR = 0x2a,
	KEY_0 = 0x30, KEY_9 = 0x39
};

void *memset(void *d, int c, size_t n);
void *memcpy(void *d, const void *s, size_t n);
void *memmove(void *d, const void *s, size_t n);
int memcmp(const void *a, const void *b, size_t n);
size_t strlen(const char *s);
void *malloc(size_t n);
void free(void *p);

uint32_t timer_ms(void);
void wait_ms(uint32_t ms);
uint32_t adi_read(uint32_t addr);
int adi_read_to(uint32_t addr, uint32_t *val);	/* bounded (~3 ms): 0 ok, -1 timeout */
void adi_write(uint32_t addr, uint32_t val);

void chip_init(void);
void pin_init(const uint32_t *pinmap, uint32_t len);
void backlight(unsigned percent);

/* display: 240x320 RGB565 framebuffer, pushed by the LCD controller over SPI1 */
uint32_t lcd_init(void);			/* returns the panel id read from the display */
void lcd_show(const uint16_t *fb);		/* refresh the whole screen from fb, waits until done */

void keypad_init(const short *keymap);
int keypad_poll(int *raw);			/* a key value from keymap.bin, or 0; *raw = status byte */

void wdg_reset(void);				/* reboot (after ~0.5 s) */
uint32_t chip_id(void);

/* DRAM size probe (writes only to scratch at 0x80200000 and to addresses above everything we use) */
enum { MEM_PROBE_OK = 0, MEM_PROBE_ABORT = 1, MEM_PROBE_NONE = 2 };
int mem_guarded(void (*fn)(void *), void *arg);	/* start.S: runs fn, catches data aborts */
uint32_t mem_probe_mb(int *status, uint32_t *at_mb);	/* MiB, or 0; *at_mb = where it stopped */

#endif
