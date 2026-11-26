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
