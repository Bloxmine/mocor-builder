/* mocor recovery: read-only SPI-NAND access (the same micro-program as loader/t117_fdl/nand.c, which is
 * ported from the boot ROM). The controller's DMA writes main data and spare straight to the caller's
 * buffers, so a page lands in the dump format (2048 data + 64 spare) without copying. */
#include "hw.h"
#include "nand.h"

#define NANDC 0x21a00000

static void nand_init(void) {
	uint32_t a;
	MEM4(0x20e00000) |= 0x200;		/* NANDC AHB clock */
	MEM4(0x20e00004) &= ~0x70;		/* release reset */
	/* (the boot ROM also clears AHB enables 0xd00 here; not done: bit 11 is the LCD controller,
	   gating it while the menu uses the display stalls the bus) */
	MEM4(0x402e0000) |= 0x100000;
	MEM4(0x402e00b0) |= 0x1000;
	MEM4(0x402a0024) |= 0x1000;		/* NAND pad group */
	for (a = 0x402a0154; a < 0x402a0198; a += 4) MEM4(a) = 0;
	for (a = 0x402a0554; a < 0x402a0598; a += 4) MEM4(a) = 0x300000;
	MEM4(0x402a0558) = 0x301000;
	MEM4(0x402a0574) = 0x300080;
	MEM4(0x21500060) = 0x308;		/* NAND clock */
	MEM4(0x21500024) = 0x2;
	MEM4(NANDC + 0x14) = 0x3a493146;
	MEM4(NANDC + 0x18) = 0x192a0000;
	MEM4(NANDC + 0x34) = 0x81000000;
	MEM4(NANDC + 0x38) = 0x00030005;
	MEM4(NANDC + 0xb0) = 0x00001004;
	MEM4(NANDC + 0xb4) = 0x00001004;
	MEM4(NANDC + 0xb8) = 0x00004013;
	MEM4(NANDC + 0xbc) = 0x00400010;
	MEM4(NANDC + 0xdc) = 0x00000006;
	MEM4(NANDC + 0xe0) = 0x00000100;
	MEM4(NANDC + 0xe4) = 0x00000100;
	MEM4(NANDC + 0xe8) = 0x000000bf;
	MEM4(NANDC + 0x180) = 0x00000680;
	MEM4(NANDC + 0x188) = 0x00000003;
	MEM4(NANDC + 0x12c) = 0x0000548a;
	MEM4(NANDC + 0x08) = 0x0a1f33ff;	/* SPI-NAND, 2 x 1K sectors, 32 B spare each */
	MEM4(NANDC + 0x0c) = 0x2101000b;
	MEM4(NANDC + 0xec) = 0x00040002;
	MEM4(NANDC + 0xf8) |= 0x2;
}

static int ready;

/* cfg_b0: SPI-NAND feature 0xB0 (0x10 = on-die ECC on, as the boot ROM uses; 0x00 = raw).
 * Returns the 0xC0 status byte, or -1 on timeout. */
int nand_read_page(uint32_t page, uint8_t *main, uint8_t *spare, int cfg_b0) {
	uint16_t insts[] = {
		0x001f, 0x00b0, cfg_b0, 0xe000,				/* SET_FEATURE 0xB0 */
		0x0013, page >> 16 & 0xff, page >> 8 & 0xff, page & 0xff, 0xe000,	/* PAGE READ to cache */
		0x000f, 0x00c0, 0x1000, 0xe001,				/* wait until loaded */
		0x0003, 2048 >> 8, 2048 & 0xff, 0x6000, 0x5000, 0xe000,	/* read cache col 2048: spare */
		0x0003, 0x0000, 0x0000, 0x6000, 0x3000, 0xe000,		/* read cache col 0: main */
		0x000f, 0x00c0, 0x1000, 0xe200,				/* status -> STATUS0 */
		0xf000,
	};
	unsigned n = sizeof(insts) / sizeof(*insts), i;
	if (!ready) { nand_init(); ready = 1; }
	MEM4(NANDC + 0x200) = 0;
	MEM4(NANDC + 0x204) = (uint32_t)main;
	MEM4(NANDC + 0x208) = 0;
	MEM4(NANDC + 0x20c) = (uint32_t)spare;
	MEM4(NANDC + 0x210) = ~0u;
	MEM4(NANDC + 0x214) = ~0u;
	for (i = 0; i < n; i += 2)
		MEM4(NANDC + 0x220 + 2 * i) = insts[i] | (uint32_t)(i + 1 < n ? insts[i + 1] : 0) << 16;
	MEM4(NANDC + 0x04) = 0x01000070;
	MEM4(NANDC + 0x00) = 1;
	for (i = 0; MEM4(NANDC) >> 31 & 1; i++)
		if (i >= 1000000) return -1;
	return MEM4(NANDC + 0x40) & 0xff;
}

/* ---- erase / program (from loader/t117_fdl/nand.c, hardware-verified there) ----
 * Micro-programs run the way the stock kernel driver does for non-read operations; pages are programmed
 * raw (data + spare with the BCH parity already in the spare), controller and on-die ECC off.
 * Hard limit: only blocks NAND_WR_FIRST..NAND_WR_LAST (the resource partition without the boot-menu
 * payload) can be erased or programmed. */

static uint32_t read_cfg1, read_f8;

static int nand_ctl(const uint16_t *insts, unsigned n, uint32_t cfg0, uint32_t cfg1, uint32_t f8) {
	unsigned i;
	uint32_t v;
	int ret;
	if (!ready) { nand_init(); ready = 1; }
	if (!read_cfg1) { read_cfg1 = MEM4(NANDC + 0x08); read_f8 = MEM4(NANDC + 0xf8); }
	MEM4(NANDC + 0x10) |= 0xf00;
	for (i = 0; i < n; i += 2)
		MEM4(NANDC + 0x220 + 2 * i) = insts[i] | (uint32_t)(i + 1 < n ? insts[i + 1] : 0xf000) << 16;
	MEM4(NANDC + 0x04) = cfg0;
	MEM4(NANDC + 0x08) = cfg1;
	MEM4(NANDC + 0xf8) = f8;
	MEM4(NANDC + 0x00) = 1;
	for (i = 0;; i++) {
		v = MEM4(NANDC + 0x10);
		if (v & (1u << 24)) { ret = MEM4(NANDC + 0x19c); break; }
		if ((v & (1u << 27)) || i >= 5000000) { MEM4(NANDC + 0x00) = 2; ret = -1; break; }
	}
	MEM4(NANDC + 0x10) |= 0xf00;
	MEM4(NANDC + 0x08) = read_cfg1;
	MEM4(NANDC + 0xf8) = read_f8;
	return ret;
}
#define CTL_FEATURE 0x2, 0x3000, 0x2
#define CTL_WRITE   0x8102, 0x3000, 0x3a
#define CTL_STATUS  0x8002, 0x3000, 0x2

static int set_feature(uint8_t reg, uint8_t val) {
	uint16_t f[] = { 0x001f, reg, val, 0xe000, 0xf000 };
	return nand_ctl(f, 5, CTL_FEATURE) < 0 ? -1 : 0;
}

static int wait_status(void) {
	static const uint16_t poll[] = { 0x000f, 0x00c0, 0x1000, 0xe001, 0xf000 };
	static const uint16_t st[] = { 0x000f, 0x00c0, 0x1000, 0xe000, 0xf000 };
	int r;
	if (nand_ctl(poll, 5, CTL_WRITE) < 0) return -1;
	r = nand_ctl(st, 5, CTL_STATUS);
	return r < 0 ? r : (r & 0xff);
}

static int nand_unlock(void) {
	/* like the stock erase: block lock 0xA0 = 0, config 0xB0 = raw */
	return set_feature(0xa0, 0) || set_feature(0xb0, 0) ? -1 : 0;
}

static int allowed(uint32_t block) { return block >= NAND_WR_FIRST && block <= NAND_WR_LAST; }

static uint8_t probe[NAND_PAGE + NAND_SPARE] __attribute__((aligned(64)));

int nand_erase_block(uint32_t block) {
	uint32_t row = block * NAND_PAGES_PER_BLOCK;
	int st;
	uint16_t insts[] = {
		0x0006, 0xe000,							/* WRITE ENABLE */
		0x00d8, row >> 16 & 0xff, row >> 8 & 0xff, row & 0xff, 0xe000,	/* BLOCK ERASE */
		0xf000,
	};
	if (!allowed(block)) return -2;
	/* factory bad-block marker: first spare byte of the block's first page */
	if (nand_read_page(row, probe, probe + NAND_PAGE, 0) < 0) return -1;
	if (probe[NAND_PAGE] != 0xff) return -3;
	if (nand_unlock() < 0) return -1;
	if (nand_ctl(insts, sizeof(insts) / sizeof(*insts), CTL_WRITE) < 0) return -1;
	st = wait_status();
	if (st < 0) return -1;
	return st & 0x04 ? -4 : 0;					/* E_FAIL */
}

int nand_program_page(uint32_t page, const uint8_t *data) {
	int st;
	uint16_t insts[] = {
		0x0006, 0xe000,							/* WRITE ENABLE */
		0x0002, 0x0000, 0x0000, 0x2000, 0xe000,				/* PROGRAM LOAD col 0: DMA main */
		0x0084, NAND_PAGE >> 8, NAND_PAGE & 0xff, 0x4000, 0xe000,	/* RANDOM PROGRAM LOAD col 2048: spare */
		0x0010, page >> 16 & 0xff, page >> 8 & 0xff, page & 0xff, 0xe000,	/* PROGRAM EXECUTE */
		0xf000,
	};
	if (!allowed(page / NAND_PAGES_PER_BLOCK)) return -2;
	if (nand_unlock() < 0) return -1;
	MEM4(NANDC + 0x200) = 0;
	MEM4(NANDC + 0x204) = (uint32_t)data;
	MEM4(NANDC + 0x208) = 0;
	MEM4(NANDC + 0x20c) = (uint32_t)(data + NAND_PAGE);
	MEM4(NANDC + 0x210) = ~0u;
	MEM4(NANDC + 0x214) = ~0u;
	if (nand_ctl(insts, sizeof(insts) / sizeof(*insts), 0x01008178,
			read_cfg1 ? read_cfg1 : MEM4(NANDC + 0x08), 0x3a) < 0)
		return -1;
	st = wait_status();
	if (st < 0) return -1;
	return st & 0x08 ? -5 : 0;					/* P_FAIL */
}
