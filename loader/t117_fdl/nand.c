#include "common.h"

// SPI-NAND read via the NANDC with on-die ECC, ported from the boot ROM.

#define NANDC 0x21a00000                    // NAND controller base address
#define SCRATCH 0x80400000                  // DRAM buffer for the pages
#ifndef NAND_CFG_B0
#define NAND_CFG_B0 0x10                    // SPI-NAND feature 0xB0: 0x10 = on-die ECC enabled
#endif
#define NAND_PAGE 2048                      // page size
#define OOB 64                              // spare bytes per page
#define SPARE_SCRATCH (SCRATCH + NAND_PAGE) // DRAM buffer for spare/OOB
#define STAGE (SCRATCH + 0x1000)            // DRAM buffer for the reply data

// program the NANDC registers like the boot ROM does, partly not documented
static void nand_init(void) {
	// clock + reset (AP_AHB)
	MEM4(0x20e00000) |= 0x200;  // AP_AHB_EB: set bit9 -> NANDC AHB clock on
	MEM4(0x20e00004) &= ~0x70;  // AP_AHB_RST: clear bits[6:4] -> release NANDC reset
	MEM4(0x20e00000) &= ~0xd00; // AP_AHB_EB: clear bits 8/10/11 (other AHB gates)
	// AON clock-enables
	MEM4(0x402e0000) |= 0x100000; // AON_APB_EB0: set bit20 (NAND-side AON clock)
	MEM4(0x402e00b0) |= 0x1000;   // AON_APB_EB2: set bit12
	// NAND PHY pad mux
	MEM4(0x402a0024) |= 0x1000;   // IO_MUX ctrl: set bit12 (enable NAND pad group)
	for (uint32_t a = 0x402a0154; a < 0x402a0198; a += 4) MEM4(a) = 0;        // NAND pin-ctrl regs -> 0
	for (uint32_t a = 0x402a0554; a < 0x402a0598; a += 4) MEM4(a) = 0x300000; // NAND pad-drive regs -> 0x300000
	MEM4(0x402a0558) = 0x301000; // NF_CLE pad override
	MEM4(0x402a0574) = 0x300080; // NF_DQS pad override
	// AP_CKG: NAND clock
	MEM4(0x21500060) = 0x308; // NAND clock config = 0x308 (0x300 = SPI mode, 0x08 = source/div)
	MEM4(0x21500024) = 0x2;   // AP_CKG select = 2
	// NANDC timing / PHY / ECC-poly
	MEM4(NANDC + 0x14) = 0x3a493146; // TIMING0
	MEM4(NANDC + 0x18) = 0x192a0000; // TIMING1
	MEM4(NANDC + 0x34) = 0x81000000; // TIMEOUT
	MEM4(NANDC + 0x38) = 0x00030005; // CFG3
	MEM4(NANDC + 0xb0) = 0x00001004; // POLY0
	MEM4(NANDC + 0xb4) = 0x00001004; // POLY1
	MEM4(NANDC + 0xb8) = 0x00004013; // POLY2
	MEM4(NANDC + 0xbc) = 0x00400010; // POLY3
	MEM4(NANDC + 0xdc) = 0x00000006; // PHY_CFG
	MEM4(NANDC + 0xe0) = 0x00000100; // (undocumented)
	MEM4(NANDC + 0xe4) = 0x00000100; // (undocumented)
	MEM4(NANDC + 0xe8) = 0x000000bf; // (undocumented)
	MEM4(NANDC + 0x180) = 0x00000680; // (undocumented)
	MEM4(NANDC + 0x188) = 0x00000003; // (undocumented)
	MEM4(NANDC + 0x12c) = 0x0000548a; // (undocumented)
	// SPI-NAND geometry + timing
	MEM4(NANDC + 0x08) = 0x0a1f33ff; // CFG1: INTF_TYPE=3 (SPI), MAIN_SIZE=1K, 2 sectors, 32B spare
	MEM4(NANDC + 0x0c) = 0x2101000b; // CFG2
	MEM4(NANDC + 0xec) = 0x00040002; // DLL
	MEM4(NANDC + 0xf8) |= 0x2;       // CFG4: set bit1
}

// the page currently in SCRATCH
static uint32_t cur_page = ~0u;

// read one page into SCRATCH + its 64B spare right after it,
// returns the 0xC0 status (on-die ECC result) or -1 on timeout
// .bss isn't cleared (it has random data in FDL2), so keep this in .data
static int nand_ready __attribute__((section(".data"))) = 0;

static void nand_ensure_init(void) {
	if (!nand_ready) {
		nand_init();
		nand_ready = 1;
	}
}

static int nand_read_page(uint32_t page) {
	static int cur_status;
	uint16_t insts[] = {
		0x001f, 0x00b0, NAND_CFG_B0, 0xe000, // SET_FEATURE: write cfg-reg 0xB0 (0x10 = on-die ECC on, 0x00 = raw)
		0x0013, page >> 16 & 0xff, page >> 8 & 0xff, page & 0xff, 0xe000, // page read -> load page into cache
		0x000f, 0x00c0, 0x1000, 0xe001, // GET_FEATURE: 0xC0 (status) -> wait until the load finished
		0x0003, NAND_PAGE >> 8, NAND_PAGE & 0xff, 0x6000, 0x5000, 0xe000, // READ-FROM-CACHE: col 2048 (spare)
		0x0003, 0x0000, 0x0000, 0x6000, 0x3000, 0xe000,                   // READ-FROM-CACHE: col 0 (main)
		0x000f, 0x00c0, 0x1000, 0xe200, // GET_FEATURE 0xC0 again -> copy the 0xC0 byte into STATUS0
		0xf000,                         // end of the micro-program
	};
	unsigned n = sizeof(insts) / sizeof(*insts), i;

	// the same page is requested again when reading in blocks < 2K
	if (page == cur_page) return cur_status;
	cur_page = ~0u;

	nand_ensure_init();

	MEM4(NANDC + 0x200) = 0;             // MAIN_ADDRH = 0 (main DMA target, high 32b)
	MEM4(NANDC + 0x204) = SCRATCH;       // MAIN_ADDRL = SCRATCH
	MEM4(NANDC + 0x208) = 0;             // SPAR_ADDRH = 0 (spare DMA target, high 32b)
	MEM4(NANDC + 0x20c) = SPARE_SCRATCH; // SPAR_ADDRL = SPARE_SCRATCH
	MEM4(NANDC + 0x210) = ~0u;           // STAT_ADDRH = ~0 (no move: don't write ECC-status to DRAM)
	MEM4(NANDC + 0x214) = ~0u;           // STAT_ADDRL = ~0
	// load the micro-insts into INSTRUCTION memory (0x220+), 2 per 32-bit word
	for (i = 0; i < n; i += 2)
		MEM4(NANDC + 0x220 + 2 * i) = insts[i] | (uint32_t)(i + 1 < n ? insts[i + 1] : 0) << 16;
	MEM4(NANDC + 0x04) = 0x01000070; // CFG0: MODE=auto, MAIN+SPAR apart, 2 sectors, controller ECC off

	MEM4(NANDC + 0x00) = 1;          // START = 1: run the micro-program
	for (i = 0; MEM4(NANDC) >> 31 & 1; i++) // poll START bit31 until done (busy wait)
		if (i >= 1000000) return -1;

	cur_status = MEM4(NANDC + 0x40) & 0xff; // STATUS0 = 0xC0 status (ECC result)
	cur_page = page;
	return cur_status;
}

// Read size bytes at offs, from the main area only (rec = 2048)
// or from pages with spare appended (rec = 2048 + 64).
// Returns the data (valid until the next call) or NULL on timeout.
// Pages with an uncorrectable ECC error are stored in bad[], terminated by ~0.
uint8_t *nand_read(uint32_t offs, uint32_t size, int oob, uint32_t bad[4]) {
	unsigned rec = oob ? NAND_PAGE + OOB : NAND_PAGE;
	uint8_t *dst = (uint8_t*)STAGE;

	while (size) {
		uint32_t page = offs / rec, col = offs % rec, n = rec - col;
		int fresh = page != cur_page;
		int st = nand_read_page(page);
		if (st < 0) return NULL;
		// report uncorrectable pages once: on the flash read or when a read starts at the page
		if ((st >> 4 & 7) == 2 && (fresh || !col)) *bad++ = page;
		if (n > size) n = size;
		memcpy(dst, (uint8_t*)SCRATCH + col, n);
		dst += n; offs += n; size -= n;
	}
	*bad = ~0u;
	return (uint8_t*)STAGE;
}

#if WITH_NAND_WRITE
/*
 * Raw erase/program, modelled on the stock kernel NAND driver (NANDCTL micro-programs):
 *   erase:   06 (WREN) e000 | d8 row[3] e000 | poll 0xC0
 *   program: 06 e000 | 02 col[2] 2000 (DMA main) e000 | 84 col[2] 4000 (DMA spare) e000 |
 *            10 row[3] e000 | poll 0xC0
 * The host supplies complete pages (2048 data + 64 spare incl. BCH parity, see tools/nand_ecc.py),
 * so controller and on-die ECC stay off. Only blocks inside [NAND_WR_FIRST_BLOCK, NAND_WR_LAST_BLOCK]
 * may be touched; the default range is the MMI app + MMIRes partitions (blocks 317..636).
 */
#ifndef NAND_WR_FIRST_BLOCK
#define NAND_WR_FIRST_BLOCK 317 /* MMI app (317..444) + MMIRes (445..636); boot, NV, kernel stay locked */
#endif
#ifndef NAND_WR_LAST_BLOCK
#define NAND_WR_LAST_BLOCK 636
#endif
#define PAGES_PER_BLOCK 64

// Diagnostics, read back with read_flash 0xf4000000 (see main.c). Word layout:
//  [0] 'DIAG'  [1] erase block  [2] bad-block marker byte  [3] erase rc
//  [4] unlock rc  [5] A0 after unlock  [6] B0 after unlock  [8] status after erase
//  [12] program page  [13] program rc  [14] status after program
//  [20] ID result reg 0x19c  [21] reg 0x1a0  [28..32] features A0 B0 C0 D0 F0  [48] last INT status
uint32_t nand_diag[64] __attribute__((section(".data"))) = { 0x47414944 };

// Run a micro-program the way the stock kernel driver (nfc_drv.c) does for non-read operations:
// clear the done/error flags (INT 0x10 bits 8..11), set mode [4], geometry [8] and [0xf8], start,
// then wait for done (INT bit 24) or error (bit 27). The page-read path (boot ROM style, auto DMA
// mode) is left as it was; its geometry/0xf8 values are restored afterwards.
// Returns the RESULT register (0x19c, the byte(s) read by 0x1000) or -1 on timeout/error.
static uint32_t read_cfg1, read_f8;
static int nand_ctl(const uint16_t *insts, unsigned n, uint32_t cfg0, uint32_t cfg1, uint32_t f8) {
	unsigned i;
	uint32_t v;
	int ret;
	nand_ensure_init();
	if (!read_cfg1) { read_cfg1 = MEM4(NANDC + 0x08); read_f8 = MEM4(NANDC + 0xf8); }
	cur_page = ~0u; // invalidate the read cache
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
		if ((v & (1u << 27)) || i >= 5000000) { MEM4(NANDC + 0x00) = 2; ret = -1; break; } // error/timeout: abort
	}
	nand_diag[48] = v; // last INT status
	MEM4(NANDC + 0x10) |= 0xf00;
	MEM4(NANDC + 0x08) = read_cfg1;
	MEM4(NANDC + 0xf8) = read_f8;
	return ret;
}
#define CTL_FEATURE 0x2, 0x3000, 0x2
#define CTL_WRITE   0x8102, 0x3000, 0x3a
#define CTL_STATUS  0x8002, 0x3000, 0x2

static int get_feature(uint8_t reg) {
	uint16_t f[] = { 0x000f, reg, 0x1000, 0xe000, 0xf000 };
	int r = nand_ctl(f, 5, CTL_FEATURE);
	return r < 0 ? r : (r & 0xff);
}
static int set_feature(uint8_t reg, uint8_t val) {
	uint16_t f[] = { 0x001f, reg, val, 0xe000, 0xf000 };
	return nand_ctl(f, 5, CTL_FEATURE) < 0 ? -1 : 0;
}
// wait until the chip is no longer busy, then return its 0xC0 status byte
static int wait_status(void) {
	static const uint16_t poll[] = { 0x000f, 0x00c0, 0x1000, 0xe001, 0xf000 };
	static const uint16_t st[] = { 0x000f, 0x00c0, 0x1000, 0xe000, 0xf000 };
	int r;
	if (nand_ctl(poll, 5, CTL_WRITE) < 0) return -1;
	r = nand_ctl(st, 5, CTL_STATUS);
	return r < 0 ? r : (r & 0xff);
}

static int nand_unlock(void) {
	// like the stock erase: block lock 0xA0 = 0, config 0xB0 = raw (on-die ECC off)
	if (set_feature(0xa0, 0) || set_feature(0xb0, NAND_CFG_B0)) return -1;
	return 0;
}

static int block_allowed(uint32_t block) {
#if WITH_BOOT_WRITE
	// separate loader build (t117_fdl1_boot.bin) for the boot chain: boot0 x2 + boot1 (0..2), kernel (205..316)
	if (block <= 2 || (block >= 205 && block <= 316)) return 1;
#endif
	return block >= NAND_WR_FIRST_BLOCK && block <= NAND_WR_LAST_BLOCK;
}

// Append-only area: the FTL/NV region 0xfa0000..0x19a0000 (blocks 125..204). Pages there are only
// ever programmed when they are completely blank (data + spare all 0xff); never erased.
#define NAND_AP_FIRST_BLOCK 125
#define NAND_AP_LAST_BLOCK 204
static int append_allowed(uint32_t page) {
	uint32_t b = page / PAGES_PER_BLOCK;
	return b >= NAND_AP_FIRST_BLOCK && b <= NAND_AP_LAST_BLOCK;
}

// returns 0 ok, -1 timeout, -2 not allowed, -3 bad block, -4 erase failed
int nand_erase_block(uint32_t block) {
	uint32_t row = block * PAGES_PER_BLOCK;
	uint32_t bad[4];
	uint8_t *p;
	int st;
	uint16_t insts[] = {
		0x0006, 0xe000,                                                // WRITE ENABLE
		0x00d8, row >> 16 & 0xff, row >> 8 & 0xff, row & 0xff, 0xe000, // BLOCK ERASE
		0xf000,
	};
	nand_diag[1] = block; nand_diag[2] = ~0u; nand_diag[3] = -2;
	if (!block_allowed(block)) return -2;
	// factory bad-block marker: first spare byte of the block's first page must be 0xff
	nand_diag[3] = -1;
	p = nand_read(row * (NAND_PAGE + OOB) + NAND_PAGE, 1, 1, bad);
	if (!p) return -1;
	nand_diag[2] = p[0];
	nand_diag[3] = -3;
	if (p[0] != 0xff) return -3;
	nand_diag[3] = -1;
	st = nand_unlock();
	nand_diag[4] = st; nand_diag[5] = get_feature(0xa0); nand_diag[6] = get_feature(0xb0);
	if (st < 0) return -1;
	if (nand_ctl(insts, sizeof(insts) / sizeof(*insts), CTL_WRITE) < 0) return -1;
	st = wait_status();
	nand_diag[8] = st;
	if (st < 0) return -1;
	nand_diag[3] = -4;
	if (st & 0x04) return -4; // E_FAIL
	nand_diag[3] = 0;
	return 0;
}

static int nand_program_raw(uint32_t page, const uint8_t *data);

// page = absolute page number; data = 2048 main + 64 spare. returns 0 ok, <0 error (see above, -5 = P_FAIL)
int nand_program_page(uint32_t page, const uint8_t *data) {
	nand_diag[12] = page; nand_diag[13] = -2;
	if (!block_allowed(page / PAGES_PER_BLOCK)) return -2;
	return nand_program_raw(page, data);
}

// Append: program one page in the FTL/NV area, only if it is completely blank. -6 = page not blank.
int nand_append_page(uint32_t page, const uint8_t *data) {
	uint32_t bad[4], i;
	uint8_t *p;
	nand_diag[12] = page; nand_diag[13] = -2;
	if (!append_allowed(page)) return -2;
	nand_diag[13] = -1;
	p = nand_read(page * (NAND_PAGE + OOB), NAND_PAGE + OOB, 1, bad);
	if (!p) return -1;
	nand_diag[13] = -6;
	for (i = 0; i < NAND_PAGE + OOB; i++)
		if (p[i] != 0xff) return -6;
	return nand_program_raw(page, data);
}

static int nand_program_raw(uint32_t page, const uint8_t *data) {
	int st;
	uint16_t insts[] = {
		0x0006, 0xe000,                                                  // WRITE ENABLE
		0x0002, 0x0000, 0x0000, 0x2000, 0xe000,                          // PROGRAM LOAD col 0: DMA main
		0x0084, NAND_PAGE >> 8, NAND_PAGE & 0xff, 0x4000, 0xe000,         // RANDOM PROGRAM LOAD col 2048: DMA spare
		0x0010, page >> 16 & 0xff, page >> 8 & 0xff, page & 0xff, 0xe000, // PROGRAM EXECUTE
		0xf000,
	};
	memcpy((uint8_t*)SCRATCH, data, NAND_PAGE);
	memcpy((uint8_t*)SPARE_SCRATCH, data + NAND_PAGE, OOB);
	nand_diag[13] = -1;
	if (nand_unlock() < 0) return -1;
	nand_ensure_init();
	MEM4(NANDC + 0x200) = 0;
	MEM4(NANDC + 0x204) = SCRATCH;
	MEM4(NANDC + 0x208) = 0;
	MEM4(NANDC + 0x20c) = SPARE_SCRATCH;
	MEM4(NANDC + 0x210) = ~0u;
	MEM4(NANDC + 0x214) = ~0u;
	// stock program mode: 2 sectors (0x01 << 24), 0x8108 = program, 0x70 = main + spare, kept apart.
	// No ECC mode in [0], so the controller sends our spare bytes (with our BCH parity) unchanged.
	if (nand_ctl(insts, sizeof(insts) / sizeof(*insts), 0x01008178, read_cfg1 ? read_cfg1 : MEM4(NANDC + 0x08), 0x3a) < 0)
		return -1;
	st = wait_status();
	nand_diag[14] = st;
	if (st < 0) return -1;
	nand_diag[13] = -5;
	if (st & 0x08) return -5; // P_FAIL
	nand_diag[13] = 0;
	return 0;
}

// read-only probe: JEDEC ID and the feature registers, into nand_diag
void nand_probe(void) {
	static const uint16_t id[] = { 0x009f, 0x0000, 0x1000, 0x1000, 0x1000, 0x1000, 0xe000, 0xf000 };
	static const uint8_t feat[] = { 0xa0, 0xb0, 0xc0, 0xd0, 0xf0 };
	unsigned i;
	nand_diag[20] = nand_ctl(id, 8, CTL_FEATURE);
	nand_diag[21] = MEM4(NANDC + 0x1a0);
	for (i = 0; i < sizeof(feat); i++) nand_diag[28 + i] = get_feature(feat[i]);
}
#endif
