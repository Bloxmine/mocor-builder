#include "common.h"
#include "cmd_def.h"
#include "packet.h"
#include "channel.h"

#if WITH_EFUSE
#include "efuse.h"
#endif

static struct {
	uintptr_t start;
	uint32_t size, recv;
} dl_status;

#if WITH_NAND || (!FDL2 && SDRAM_INIT == 2)
// init RAM on demand
static int dram_init(void) {
#if !FDL2 && SDRAM_INIT == 2
	static int done = 0;
	if (!done && sdram_init()) return -1;
	done = 1;
#elif !FDL2 && SDRAM_INIT == 0
	return -1;
#endif
	return 0;
}
#endif

#if WITH_NAND_WRITE
// raw NAND page write: START_DATA addr = 0xf2000000 | first_page, size = n * 2112;
// every MIDST_DATA packet must carry exactly one page (spd_dump: blk_size 0x840)
#define NAND_WR_ID 0xf2000000
#define NAND_ER_ID 0xf3000000
#define NAND_AP_ID 0xf5000000 // append-only pages in the NV/FTL area (no erase, page must be blank)
#define RAW_PAGE (2048 + 64)
static int nand_wr_mode, nand_ap_mode;
extern uint32_t nand_diag[64];
void nand_probe(void);
// distinct replies per failure (details: read_flash 0xf4000000 0 0x100)
static int nand_rep(int rc) {
	switch (rc) {
	case -1: return BSL_PHONE_WAIT_INPUT_TIMEOUT; // 0x8e controller timeout
	case -2: return BSL_REP_DOWN_DEST_ERROR;      // 0x89 block outside 317..636
	case -3: return BSL_REP_VERIFY_ERROR;         // 0x8b bad-block marker
	case -4: return BSL_REP_OPERATION_FAILED;     // 0x84 chip reports erase failure (E_FAIL)
	case -6: return BSL_REP_DOWN_MULTI_START;     // 0x87 append target page is not blank
	default: return BSL_REP_NOT_VERIFY;           // 0x8c chip reports program failure (P_FAIL)
	}
}
#endif

static int data_start(uint8_t *pkt) {
	unsigned len = READ16_BE(pkt + 2);
	uint32_t addr = READ32_BE(pkt + 4);
	uint32_t size = READ32_BE(pkt + 8);

	if (len != 8)
		return BSL_REP_INVALID_CMD;
#if WITH_NAND_WRITE
	nand_ap_mode = (addr & 0xff000000) == NAND_AP_ID;
	if (nand_ap_mode) {
		if (size % RAW_PAGE || dram_init()) return BSL_REP_INVALID_CMD;
		dl_status.start = addr & 0xffffff;
		dl_status.size = size;
		dl_status.recv = 0;
		nand_wr_mode = 0;
		return BSL_REP_ACK;
	}
	nand_wr_mode = (addr & 0xff000000) == NAND_WR_ID;
	if (nand_wr_mode) {
		// whole blocks only: each block is erased right before its first page is written
		if (size % (RAW_PAGE * 64) || (addr & 63) || dram_init()) return BSL_REP_INVALID_CMD;
		dl_status.start = addr & 0xffffff;
		dl_status.size = size;
		dl_status.recv = 0;
		return BSL_REP_ACK;
	}
#endif

	dl_status.start = addr;
	dl_status.size = size;
	dl_status.recv = 0;
#if !FDL2 && SDRAM_INIT == 2
	if (addr - 0x80000000 < 64 << 20 && dram_init()) {
		dl_send_ack(BSL_REP_OPERATION_FAILED);
		for (;;);
	}
#endif
	return BSL_REP_ACK;
}

static int data_midst(uint8_t *pkt) {
	unsigned len = READ16_BE(pkt + 2);
	unsigned remain = dl_status.size - dl_status.recv;
	uint32_t addr;
	uint8_t *src = pkt + 4;

	if (len > remain)
		return BSL_REP_DOWN_SIZE_ERROR;
#if WITH_NAND_WRITE
	if (nand_ap_mode) {
		int rc;
		if (len != RAW_PAGE) return BSL_REP_DOWN_SIZE_ERROR;
		rc = nand_append_page(dl_status.start + dl_status.recv / RAW_PAGE, src);
		if (rc) return nand_rep(rc);
		dl_status.recv += len;
		return BSL_REP_ACK;
	}
	if (nand_wr_mode) {
		if (len != RAW_PAGE) return BSL_REP_DOWN_SIZE_ERROR;
		uint32_t page = dl_status.start + dl_status.recv / RAW_PAGE;
		int rc = 0;
		// erase-as-you-go: short commands and no long burst of erases (the phone runs on USB power)
		if (!(page & 63)) rc = nand_erase_block(page >> 6);
		if (!rc) rc = nand_program_page(page, src);
		if (rc) return nand_rep(rc);
		dl_status.recv += len;
		return BSL_REP_ACK;
	}
#endif

	addr = dl_status.start + dl_status.recv;
	dl_status.recv += len;
	memcpy((uint8_t*)addr, src, len);
	return BSL_REP_ACK;
}

static int data_end(void) {
	uint32_t recv = dl_status.recv;
	uint32_t size = dl_status.size;

	if (size != recv)
		return BSL_REP_DOWN_EARLY_END;
	return BSL_REP_ACK;
}

static int data_exec(void) {
	typedef void (*entry_t)(void);
	uintptr_t start = dl_status.start;

	if (start == ~0u)
		return BSL_REP_INVALID_CMD;

	start += 0x200; // skip DHTB header
	((entry_t)start)();
	return BSL_REP_ACK;
}

#if WITH_NAND_WRITE
// ERASE_FLASH addr = 0xf3000000 | first_block, size = number of blocks
static int erase_flash(uint8_t *pkt) {
	unsigned len = READ16_BE(pkt + 2);
	uint32_t addr = READ32_BE(pkt + 4);
	uint32_t n = READ32_BE(pkt + 8), b;
	if (len != 8 || (addr & 0xff000000) != NAND_ER_ID) return BSL_REP_INVALID_CMD;
	if (dram_init()) return BSL_REP_OPERATION_FAILED;
	for (b = addr & 0xffffff; n--; b++) {
		int rc = nand_erase_block(b);
		if (rc) return nand_rep(rc);
	}
	return BSL_REP_ACK;
}
#endif

static int set_baudrate(uint8_t *pkt) {
	unsigned len = READ16_BE(pkt + 2);
	uint32_t baudrate;

	if (len != 4)
		return BSL_REP_INVALID_CMD;

	baudrate = READ32_BE(pkt + 4);
	dl_channel->open(dl_channel, baudrate);
	return BSL_REP_ACK;
}

static int read_flash(uint8_t *pkt) {
	unsigned len = READ16_BE(pkt + 2);
	uint32_t addr = READ32_BE(pkt + 4);
	uint32_t size = READ32_BE(pkt + 8);
	uint32_t offs = -1;

	if ((len != 8 && len != 12) ||
			size >= MAX_PKT_PAYLOAD)
		return BSL_REP_INVALID_CMD;

	if (len == 12) offs = READ32_BE(pkt + 12);
	if (offs != ~0u) {
#if WITH_NAND
// 0xf0000000 - NAND main area, 0xf0000001 - NAND pages with spare (2048 + 64)
#define NAND_ID 0xf0000000
		if ((addr & ~1u) == NAND_ID) {
			static char msg[] = { "nand: ECC error, page 0x00000000" };
			uint8_t *src; uint32_t bad[4], *p, a, i;

			if (dram_init()) return BSL_REP_OPERATION_FAILED;
			src = nand_read(offs, size, addr & 1, bad);
			if (!src) return BSL_REP_OPERATION_FAILED;

			// one log message per bad page, before the data
			for (p = bad; ~(a = *p); p++) {
				for (i = sizeof(msg) - 2; i >= sizeof(msg) - 9; i--, a >>= 4)
					msg[i] = "0123456789abcdef"[a & 15];
				pkt = dl_send_buf();
				WRITE16_BE(pkt, BSL_REP_LOG);
				WRITE16_BE(pkt + 2, sizeof(msg) - 1);
				memcpy(pkt + 4, msg, sizeof(msg) - 1);
				dl_send_packet(pkt);
			}
			addr = (uintptr_t)src;
		}
#if WITH_NAND_WRITE
		// 0xf4000000: diagnostics (chip ID, feature registers, last erase/program details)
		// 0xf4000001: first try to erase block `offs` (317..636 only), then diagnostics
		if ((addr & ~1u) == 0xf4000000) {
			if (dram_init()) return BSL_REP_OPERATION_FAILED;
			if (size > sizeof(nand_diag)) return BSL_REP_INVALID_CMD;
			if (addr & 1) nand_erase_block(offs);
			nand_probe();
			addr = (uintptr_t)nand_diag;
		}
#endif
#endif
	}

	pkt = dl_send_buf();
	WRITE16_BE(pkt, BSL_REP_READ_FLASH);
	WRITE16_BE(pkt + 2, size);
	memcpy(pkt + 4, (void*)addr, size);
	dl_send_packet(pkt);
	return 0;
}

#if WITH_EFUSE
static int read_efuse(uint8_t *pkt) {
	unsigned len = READ16_BE(pkt + 2);
	unsigned i, n;

	if (len) return BSL_REP_INVALID_CMD;

	pkt = dl_send_buf();
	WRITE16_BE(pkt, BSL_REP_READ_FLASH);

	efuse_init();
	n = EFUSE_MAX;
	for (i = 0; i < n; i++)
		((uint32_t*)(pkt + 4))[i] = efuse_read(i, 0);
	efuse_off();

	WRITE16_BE(pkt + 2, n * 4);
	dl_send_packet(pkt);
	return 0;
}
#endif

void dl_main(void) {
	uint8_t *pkt;
#if 0
	static const char version[] = { "Spreadtrum Boot Block version 1.1" };
#else
#if FDL2
#define FDL_NAME "FDL2"
#else
#define FDL_NAME "FDL1"
#endif
	static char version[] = { "Custom " FDL_NAME ": CHIP ID = 0x00000000" };
	{
		uint32_t i = 25, t, a;
		for (t = chip_id; t; t <<= 4) {
			a = t >> 28;
			if (a >= 10) a += 'a' - '0' - 10;
			version[i++] = a + '0';
		}
	}
#endif

	dl_packet_init();
	dl_status.start = ~0;

#if FDL2
	pkt = dl_send_buf();
	WRITE16_BE(pkt, BSL_REP_LOG);
	WRITE16_BE(pkt + 2, sizeof(version));
	memcpy(pkt + 4, version, sizeof(version));
	dl_send_packet(pkt);

	dl_send_ack(BSL_REP_ACK);
#else
	for (;;) {
		int ch = dl_channel->getchar(dl_channel, 1);
		if (ch == HDLC_HEADER) break;
	}

	pkt = dl_send_buf();
	WRITE16_BE(pkt, BSL_REP_VER);
	WRITE16_BE(pkt + 2, sizeof(version));
	memcpy(pkt + 4, version, sizeof(version));
	dl_send_packet(pkt);
#endif

	for (;;) {
		pkt = dl_get_packet();
		int type = READ16_BE(pkt);
		int ret;
		switch (type) {
		case BSL_CMD_CONNECT:
			ret = BSL_REP_ACK;
			break;

		case BSL_CMD_START_DATA:
			ret = data_start(pkt);
			break;

		case BSL_CMD_MIDST_DATA:
			ret = data_midst(pkt);
			break;

		case BSL_CMD_END_DATA:
			ret = data_end();
			break;

		case BSL_CMD_EXEC_DATA:
			ret = data_exec();
			break;

		case BSL_CMD_CHANGE_BAUD:
			ret = set_baudrate(pkt);
			break;

		case BSL_CMD_READ_FLASH:
			ret = read_flash(pkt);
			break;

		case BSL_CMD_OFF_CHG:
			ret = BSL_REP_ACK;
			break;

#if WITH_NAND_WRITE
		case BSL_CMD_ERASE_FLASH:
			ret = erase_flash(pkt);
			break;
#endif

#if WITH_EFUSE
		case 0x6566: // "ef"
			ret = read_efuse(pkt);
			break;
#endif

		default:
			ret = BSL_REP_UNKNOWN_CMD;
		}
		if (ret > 0)
			dl_send_ack(ret);
	}
}

