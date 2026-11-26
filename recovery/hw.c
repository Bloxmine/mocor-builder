/* mocor recovery: hardware access for the UMS9117 (Nokia 235 4G).
 * Based on fpdoom's ums9117/syscode.c, lcd_spi.h and lcd_config.h (public domain,
 * github.com/ilyakurdyukov/fpdoom), with the settings that work on this phone:
 * SPI1 display, --spi_mode 1, panel config 0x8888b6 (ST7789P3; the phone reports 0x8181b3),
 * --bl_extra rgbw=0x14. */
#include "hw.h"

#define DELAY(n) { unsigned _c = (n); do __asm__ __volatile__(""); while (--_c); }
#define APB_CR(x) MEM4(0x402e0000 + (x))
#define AHB_CR(x) MEM4(0x20e00000 + (x))
#define LCM_CR(x) MEM4(0x20a00000 + (x))

void *memset(void *d, int c, size_t n) {
	uint8_t *p = d;
	while (n--) *p++ = c;
	return d;
}

void *memcpy(void *d, const void *s, size_t n) {
	uint8_t *p = d; const uint8_t *q = s;
	/* DRAM is uncached here (MMU off): copy words when both sides are aligned */
	if (!(((uintptr_t)p | (uintptr_t)q) & 3)) {
		for (; n >= 4; n -= 4, p += 4, q += 4) *(uint32_t *)p = *(const uint32_t *)q;
	}
	while (n--) *p++ = *q++;
	return d;
}

void *memmove(void *d, const void *s, size_t n) {
	uint8_t *p = d; const uint8_t *q = s;
	if (p <= q || p >= q + n) return memcpy(d, s, n);
	while (n--) p[n] = q[n];
	return d;
}

int memcmp(const void *a, const void *b, size_t n) {
	const uint8_t *p = a, *q = b;
	for (; n; n--, p++, q++) if (*p != *q) return *p - *q;
	return 0;
}

size_t strlen(const char *s) {
	size_t n = 0;
	while (s[n]) n++;
	return n;
}

/* bump allocator for the FAT code (it allocates very little; free does nothing) */
#define HEAP_START 0x80600000
#define HEAP_END   0x80700000
static uint32_t heap_pos = HEAP_START;

void *malloc(size_t n) {
	uint32_t p = (heap_pos + 7) & ~7u;
	if (p + n > HEAP_END) return 0;
	heap_pos = p + n;
	return (void *)p;
}

void free(void *p) { (void)p; }

uint32_t timer_ms(void) { return MEM4(0x4023000c); }
uint32_t sys_timer_ms(void) { return timer_ms(); }
void sys_wait_ms(uint32_t ms) { wait_ms(ms); }

void wait_ms(uint32_t ms) {
	uint32_t t0 = timer_ms();
	while (timer_ms() - t0 < ms);
}

uint32_t chip_id(void) { return MEM4(0x402e00fc); }

/* ---- PMIC (ADI bus) ---- */

uint32_t adi_read(uint32_t addr) {
	int32_t a;
	MEM4(0x40600028) = addr;
	while ((a = MEM4(0x4060002c)) < 0);
	return (uint16_t)a;
}

void adi_write(uint32_t addr, uint32_t val) {
	uint32_t t0 = timer_ms();
	while (MEM4(0x40600030) & 0x800)
		if (timer_ms() - t0 > 3) break;
	MEM4(addr) = val;
}

static void adi_or(uint32_t addr, uint32_t val) { adi_write(addr, adi_read(addr) | val); }

/* adi_read() with a bound, for exploring registers whose block may not answer: 0 and *val on success,
 * -1 if the read did not complete within ~3 ms (adi_read() itself waits forever). */
int adi_read_to(uint32_t addr, uint32_t *val) {
	uint32_t t0 = timer_ms();
	int32_t a;
	MEM4(0x40600028) = addr;
	while ((a = MEM4(0x4060002c)) < 0)
		if (timer_ms() - t0 > 3) return -1;
	*val = (uint16_t)a;
	return 0;
}

/* ---- pins: the firmware's own pin table (pinmap.bin, {addr, value} pairs) ---- */

void pin_init(const uint32_t *pinmap, uint32_t len) {
	uint32_t i;
	APB_CR(0x1000) = 0x100000;
	APB_CR(0x10b0) = 0x1000;
	for (i = 0; i + 2 <= len / 4; i += 2) {
		uint32_t addr = pinmap[i], val = pinmap[i + 1];
		if (addr - 0x40608000 < 0x1000) adi_write(addr, val & 0xffff);
		else if (addr - 0x402a0000 < 0x1000) MEM4(addr) = val;
		else break;
	}
	MEM4(0x402a0018) &= 0xe0000000;
}

/* ---- backlight (fpdoom BACKLIGHT_METHOD 1, all four channels at 0x14) ---- */

#define BL_LEVEL 0x14

void backlight(unsigned percent) {
	static int init;
	uint32_t tmp, mask = 0;
	unsigned i;
	if (!init) {
		init = 1;
		adi_or(0x40608c08, 0x200);
		adi_or(0x40608c10, 0x80);
		adi_write(0x40608dec, adi_read(0x40608dec) & ~5);
		adi_write(0x406081c8, adi_read(0x406081c8) & ~0xff);
		for (i = 0; i < 4; i++)
			adi_write(0x406081b8 + i * 4, adi_read(0x406081b8 + i * 4) & ~0x3f);
	}
	if (percent > 100) percent = 100;
	tmp = adi_read(0x406081d8) | 1;
	if (percent) {
		mask = 0xcccc;
		tmp &= ~1;
	}
	adi_write(0x406081d8, tmp);
	adi_write(0x40608180, mask);
	for (i = 0; i < 4; i++)
		adi_write(0x406081b8 + i * 4, (adi_read(0x406081b8 + i * 4) & ~0x3f) |
				((percent * BL_LEVEL + 50) / 100));
}

/* ---- display: SPI1 + LCD controller ---- */

typedef volatile struct {
	uint32_t txd, clkd, ctl0, ctl1;
	uint32_t ctl2, ctl3, ctl4, ctl5;
	uint32_t int_en, int_clr, int_raw, int_mask;
	uint32_t sts1, sts2, dspwait, sts3;
	uint32_t ctl6, sts4, fifo_rst, ctl7;
	uint32_t sts5, ctl8, ctl9, ctl10;
	uint32_t ctl11, ctl12, sts6, sts7;
	uint32_t sts8, sts9;
} spi_base_t;

typedef volatile struct {
	uint32_t ctrl, disp_size, lcm_start, lcm_size;
	uint32_t bg_color, fifo_status, sync_delay, dummy[1];
	struct { uint32_t ctrl, y_base_addr, uv_base_addr, size_xy, pitch, disp_xy, dummy[6]; } img;
	struct { uint32_t ctrl, base_addr, alpha_base_addr, size_xy, pitch, disp_xy, alpha, grey_rgb, ck, dummy[3]; } ocd1, ocd2, ocd3;
	struct { uint32_t ctrl, base_addr, start_xy, size_xy, pitch, dummy[3]; } cap;
	struct { uint32_t ctrl, contrast, saturation, brightness; } y2r;
	struct { uint32_t en, clr, status, raw; } irq;
} lcdc_base_t;

#define SPI ((spi_base_t *)0x70b00000)		/* SPI1 */
#define LCDC ((lcdc_base_t *)0x20800000)
#define SPI_MODE 1

static void spi_set_chnl_len(spi_base_t *spi, int val) {
	spi->ctl0 = (spi->ctl0 & ~(0x1f << 2)) | (val & 0x1f) << 2;
}
static void spi_set_mode(spi_base_t *spi, int val) { spi->ctl7 = (spi->ctl7 & ~(7 << 3)) | val << 3; }
static void spi_set_cd_bit(spi_base_t *spi, int val) { spi->ctl8 = (spi->ctl8 & ~(1 << 15)) | val << 15; }

static void spi_set_tx_len(spi_base_t *spi, int data_len, int dummy_len) {
	spi->ctl8 = (spi->ctl8 & ~0x3ff) | dummy_len << 4 | data_len >> 16;
	spi->ctl9 = (spi->ctl9 & ~0xffff) | (data_len & 0xffff);
}
static void spi_set_rx_len(spi_base_t *spi, int data_len, int dummy_len) {
	spi->ctl10 = (spi->ctl10 & ~0x3ff) | dummy_len << 4 | data_len >> 16;
	spi->ctl11 = (spi->ctl11 & ~0xffff) | (data_len & 0xffff);
}

static void spi_wait_tx(spi_base_t *spi) {
	while (!(spi->int_raw & 1 << 8));	/* TX_END_IRQ */
	spi->int_clr |= 1 << 8;
	while (spi->sts2 & 1 << 8);		/* BUSY */
	while (!(spi->sts2 & 1 << 7));		/* TXF_REAL_EMPTY */
}

static uint32_t spi_send_recv(spi_base_t *spi, int data) {
	spi_set_tx_len(spi, 1, 0);
	spi_set_rx_len(spi, 1, 0);
	spi->ctl12 |= 3;
	spi->txd = data;
	spi_wait_tx(spi);
	while (spi->sts2 & 1 << 5);		/* RXF_REAL_EMPTY */
	return spi->txd;
}

static void spi_send(unsigned is_data, unsigned data) {
	spi_base_t *spi = SPI;
	if (!is_data) spi_set_cd_bit(spi, 0);
	spi_set_tx_len(spi, 1, 0);
	spi->ctl12 |= 2;
	spi->txd = data;
	spi_wait_tx(spi);
	if (!is_data) spi_set_cd_bit(spi, 1);
}

#define LCM_CMD(cmd, len) 0x80 | len, cmd
#define LCM_DELAY(delay) 0x40 | (delay >> 8 & 0x1f), (delay & 0xff)
#define LCM_END 0

/* fpdoom lcd_config.h: cmd88B6_nokia_init (Sitronix ST7789P3, Nokia 3210 4G) */
static const uint8_t lcd_init_cmds[] = {
	LCM_CMD(0x11, 0),	/* Sleep Out */
	LCM_DELAY(120),
	LCM_CMD(0xb2, 5), 0x0c,0x0c,0x00,0x33,0x33,
	LCM_CMD(0x35, 1), 0x00,
	LCM_CMD(0x3a, 1), 0x05,	/* Pixel Format: RGB565 */
	LCM_CMD(0xb7, 1), 0x56,
	LCM_CMD(0xbb, 1), 0x0c,
	LCM_CMD(0xc0, 1), 0x2c,
	LCM_CMD(0xc2, 1), 0x01,
	LCM_CMD(0xc3, 1), 0x0f,
	LCM_CMD(0xc6, 1), 0x0f,
	LCM_CMD(0xd0, 1), 0xa7,
	LCM_DELAY(10),
	LCM_CMD(0xd0, 2), 0xa4,0xa1,
	LCM_CMD(0xd6, 1), 0xa1,
	LCM_CMD(0xe0, 14), 0xf0,0x01,0x08,0x04, 0x05,0x14,0x33,0x44, 0x49,0x36,0x11,0x14, 0x2e,0x36,
	LCM_CMD(0xe1, 14), 0xf0,0x0c,0x10,0x0e, 0x0c,0x08,0x32,0x43, 0x49,0x28,0x12,0x12, 0x2c,0x33,
	LCM_CMD(0x21, 0),	/* Display Inversion On */
	LCM_CMD(0x29, 0),	/* Display On */
	/* window: full screen, no rotation */
	LCM_CMD(0x36, 1), 0x00,
	LCM_CMD(0x2a, 4), 0, 0, (LCD_W - 1) >> 8, (LCD_W - 1) & 0xff,
	LCM_CMD(0x2b, 4), 0, 0, (LCD_H - 1) >> 8, (LCD_H - 1) & 0xff,
	LCM_CMD(0x2c, 0),
	LCM_END
};

static void lcm_exec(const uint8_t *cmd) {
	for (;;) {
		uint32_t a = *cmd++, len;
		if (!a) break;
		len = a & 0x1f;
		a >>= 5;
		if (a == 4) { spi_send(0, *cmd++); a = 0; }
		if (a == 0) while (len--) spi_send(1, *cmd++);
		else if (a == 2) wait_ms(len << 8 | *cmd++);
		else break;
	}
}

static void lcm_reset(unsigned delay) {
	uint32_t addr = 0x402e160c;
	unsigned method = 0; int i;
	for (i = 0; i < 3; i++) {
		MEM4(addr + (method << 12)) = 1; method ^= 1;
		wait_ms(delay);
	}
}

static void lcd_start_refresh(void) {
	spi_base_t *spi = SPI;
	/* page counter reset: re-send Memory Write */
	while (!(spi->sts2 & 1 << 7));
	while (spi->sts2 & 1 << 8);
	spi->ctl7 &= ~(1 << 14);		/* RGB565_EN */
	spi_set_chnl_len(spi, 8);
	spi_send(0, 0x2c);
	spi->ctl7 |= 1 << 14;
	spi_set_chnl_len(spi, 17);
	/* next frame */
	while (!(spi->sts2 & 1 << 7));
	while (spi->sts2 & 1 << 8);
	spi_set_tx_len(spi, LCD_W * LCD_H, 0);
	spi->ctl12 |= 2;
	LCDC->irq.en |= 1;
	LCDC->ctrl |= 8;			/* start */
}

static void lcd_wait_refresh(void) {
	uint32_t t0 = timer_ms();
	if (!(LCDC->irq.en & 1)) return;
	while (!(LCDC->irq.raw & 1))
		if (timer_ms() - t0 > 500) break;
	LCDC->irq.clr |= 1;
}

uint32_t lcd_init(void) {
	spi_base_t *spi = SPI;
	uint32_t id, a;

	AHB_CR(0x1000) = 0x1000;		/* LCM enable */
	LCM_CR(0) = 0;
	LCM_CR(0x10) = 1;
	LCM_CR(0x14) = 0xa50100;
	if (!(adi_read(0x40608180) >> 12 & 1)) lcm_reset(10);

	APB_CR(0x1134) = 0x200;			/* SPI1 enable */
	MEM4(0x21500054) = 3;			/* 192 MHz */
	DELAY(100)
	MEM4(0x71301004) = 0x40;		/* SPI1 reset */
	DELAY(1000)
	MEM4(0x71302004) = 0x40;
	DELAY(1000)

	spi->int_en = 0;
	spi->ctl0 = 0xf00 | 2 | 8 << 2;
	spi->ctl1 &= ~0x3000;
	spi->ctl4 = 0x8000;
	spi->ctl5 = 0;
	spi->clkd = 19;
	spi_set_mode(spi, 5);
	spi_set_chnl_len(spi, 16);
	spi->ctl2 = (spi->ctl2 & ~0x1f) | 7;	/* s3w read start */
	spi->ctl1 |= 3 << 12;			/* rx + tx */
	spi_set_cd_bit(spi, 0);
	spi->ctl0 &= ~(1 << 8);			/* select CS0 */

	id = (spi_send_recv(spi, 0xda << 8) & 0xff) << 16;
	id |= (spi_send_recv(spi, 0xdb << 8) & 0xff) << 8;
	id |= spi_send_recv(spi, 0xdc << 8) & 0xff;

	spi->clkd = 192000000 / (24000000 << 1) - 1;	/* 24 MHz */
	spi_set_chnl_len(spi, 8);
	spi_set_mode(spi, SPI_MODE);

	lcm_exec(lcd_init_cmds);

	/* LCD controller: reads the framebuffer and feeds SPI1's TX register */
	AHB_CR(0x1000) = 0x800;			/* LCDC enable */
	AHB_CR(0x1004) = 2;
	wait_ms(10);
	AHB_CR(0x2004) = 2;
	LCDC->ctrl |= 1;
	LCDC->ctrl |= 2;
	LCDC->ctrl &= ~4;
	LCDC->bg_color = 0;
	LCDC->disp_size = LCD_W | LCD_H << 16;
	LCDC->lcm_start = 0;
	LCDC->lcm_size = LCD_W | LCD_H << 16;

	spi->ctl7 |= 0x80;			/* TX_HLD_EN */
	spi_set_cd_bit(spi, 1);
	spi->ctl7 |= 1 << 14;			/* RGB565_EN */
	spi_set_chnl_len(spi, 17);
	LCDC->cap.ctrl |= 0x20;
	LCDC->cap.ctrl &= ~(3 << 6);		/* mode 0: SPI */
	LCDC->ctrl &= ~(7 << 5);
	LCDC->cap.base_addr = (uint32_t)&spi->txd >> 2;

	lcd_start_refresh();
	lcd_wait_refresh();
	LCDC->irq.en &= ~1;

	a = LCDC->img.ctrl;
	a &= ~2;				/* no color key */
	a = (a & ~(15 << 4)) | 5 << 4;		/* RGB565 */
	a = (a & ~(3 << 8)) | 2 << 8;		/* little endian */
	LCDC->img.ctrl = a;
	LCDC->img.pitch = LCD_W;
	LCDC->img.size_xy = LCD_W | LCD_H << 16;
	LCDC->img.disp_xy = 0;
	return id;
}

void lcd_show(const uint16_t *fb) {
	LCDC->img.y_base_addr = (uint32_t)fb >> 2;
	LCDC->img.ctrl |= 1;
	lcd_start_refresh();
	lcd_wait_refresh();
}

/* ---- keypad ---- */

typedef volatile struct {
	uint32_t ctrl, int_en, int_raw, int_mask;
	uint32_t int_clr, dummy_14, polarity, debounce;
	uint32_t long_key, sleep_cnt, clk_divide, key_status;
} keypad_base_t;

#define KPD ((keypad_base_t *)0x40250000)

static const short *km;

void keypad_init(const short *keymap) {
	int i, j, row = 0, col = 0;
	uint32_t ctrl;
	km = keymap;
	for (i = 0; i < 8; i++)
		for (j = 0; j < 8; j++)
			if (keymap[i * 8 + j] != -1) col |= 1 << i, row |= 1 << j;
	row &= 0xfc; col &= 0xfc;
	APB_CR(0x1000) = 0x100;
	APB_CR(0x1010) = 2;
	APB_CR(0x1008) = 0x100;			/* reset */
	DELAY(1000)
	APB_CR(0x2008) = 0x100;
	DELAY(1000)
	KPD->int_clr = 0xfff;
	KPD->clk_divide = 1;
	KPD->debounce = 16;
	KPD->int_en = 0xfff;
	KPD->polarity = 0xffff;
	ctrl = KPD->ctrl;
	ctrl |= 1;				/* enable */
	ctrl &= ~2;				/* no sleep */
	ctrl |= 4;				/* long key */
	ctrl &= ~0xfcfc00;
	ctrl |= row << 16 | col << 8;
	KPD->ctrl = ctrl;
}

int keypad_poll(int *raw) {
	uint32_t ev = KPD->int_raw & 0xff, st;
	int i;
	if (!ev) return 0;
	st = KPD->key_status;
	KPD->int_clr = 0xfff;
	if (st & 8) return 0;
	for (i = 0; i < 4; i++)			/* press events only */
		if (ev >> i & 1) {
			uint32_t b = st >> (i * 8) & 0x77;
			int k = km[(b & 7) * 8 + (b >> 4)];
			if (raw) *raw = b;
			return k == -1 ? 0x100 | b : k;
		}
	return 0;
}

/* ---- watchdog reset (PMIC watchdog, ~0.5 s) ---- */

void wdg_reset(void) {
	uint32_t wdg = 0x40608040, val = 0x4000;
	adi_or(0x40608c08, 4);
	adi_or(0x40608c10, 4);
	adi_write(wdg + 0x20, 0xe551);		/* unlock */
	DELAY(10000)
	adi_or(wdg + 8, 9);
	adi_or(wdg + 8, 4);
	adi_write(wdg + 0, val & 0xffff);
	adi_write(wdg + 4, val >> 16);
	adi_or(wdg + 8, 2);
	adi_write(wdg + 0x20, ~0xe551);
	for (;;);
}

/* ---- DRAM size probe ----
 * A DRAM controller decodes only as many address bits as the chip has, so an access S bytes above a
 * cell comes back to that same cell when S is the memory size. We write a marker to a scratch cell
 * and look for it reappearing S bytes higher, doubling S from 16 MiB.
 *
 * Safety: the only address written below 16 MiB is the scratch cell MEM_REF. Every probe target is
 * at least MEM_REF + 16 MiB = 0x81300000, which is above everything this program uses (image
 * 0x80100000, BSS/framebuffer 0x80400000, buffers 0x80800000 and 0x80900000, abort/undef stacks
 * 0x80e00000, stack 0x80f00000). So a target either aliases back into our own scratch cell, or lands
 * in DRAM that nothing is using, or does not decode at all - and that last case aborts, which
 * mem_guarded() catches. Nothing persistent is touched: no flash, no NV, no PMIC.
 *
 * The MMU and the D-cache are off (see start.S), so these are real accesses to the memory
 * controller, with no cache or page-table aliasing to confuse the result. */

#define MEM_REF 0x80200000u
#define MARK_A  0xa5a5a5a5u
#define MARK_B  0x5a5a5a5au
#define MARK_C  0x12345678u

uint32_t mem_jmp[3];			/* used by mem_guarded() / dabt_h in start.S */

#define DSB() __asm__ volatile ("dsb" ::: "memory")

struct probe {
	uint32_t target;
	int alias;
};

static void probe_one(void *p) {
	struct probe *a = p;
	MEM4(MEM_REF) = MARK_A;
	DSB();
	MEM4(a->target) = MARK_B;
	DSB();
	if (MEM4(MEM_REF) != MARK_B) return;		/* the write went somewhere else: not an alias */
	/* confirm the other way round, so a stuck or undriven bus can't look like an alias */
	MEM4(MEM_REF) = MARK_C;
	DSB();
	a->alias = MEM4(a->target) == MARK_C;
}

uint32_t mem_probe_mb(int *status, uint32_t *at_mb) {
	uint32_t mb;
	*status = MEM_PROBE_NONE;
	*at_mb = 0;
	for (mb = 16; mb <= 256; mb <<= 1) {
		struct probe a;
		a.target = MEM_REF + mb * 1024u * 1024u;
		a.alias = 0;
		if (mem_guarded(probe_one, &a)) {	/* the target does not decode */
			*status = MEM_PROBE_ABORT;
			*at_mb = mb;
			return 0;
		}
		if (a.alias) {
			*status = MEM_PROBE_OK;
			*at_mb = mb;
			return mb;
		}
	}
	return 0;
}
