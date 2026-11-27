/* mocor recovery: a recovery-style boot menu for the Nokia 235 4G (TA-1614).
 * Started by the custom boot0 when 0 is held at power-on (see tools/bootmenu/hook.S), or over USB for
 * testing (flashtest/stepR_usb.sh). Text menu: Up/Down move, OK (centre) or left soft key selects,
 * right soft key goes back, number keys pick an item directly. */
#include "hw.h"
#include "sd.h"
#include "nand.h"

#define VERSION "0.5.2"

/* ---- data blobs appended by tools/build_recovery.py ---- */

extern const uint32_t blob_table[];
extern char _start[];

static const void *blob(const char *tag, uint32_t *len) {
	const uint32_t *t = blob_table;
	uint32_t n, i, want = tag[0] | tag[1] << 8 | tag[2] << 16 | (uint32_t)tag[3] << 24;
	if (t[0] != 0x5643524d) return 0;	/* "MRCV" */
	n = t[1];
	for (i = 0; i < n; i++)
		if (t[2 + i * 3] == want) {
			if (len) *len = t[2 + i * 3 + 2];
			return _start + t[2 + i * 3 + 1];
		}
	return 0;
}

/* ---- drawing ---- */

static uint16_t fb[LCD_W * LCD_H] __attribute__((aligned(32)));

static const uint8_t font[96 * 16] = {
#include "font8x16.h"
};

#define RGB(r, g, b) (uint16_t)(((r) >> 3) << 11 | ((g) >> 2) << 5 | (b) >> 3)
#define C_BG     RGB(0, 0, 0)
#define C_TITLE  RGB(255, 170, 40)
#define C_SUB    RGB(150, 150, 150)
#define C_ITEM   RGB(220, 230, 240)
#define C_SEL_BG RGB(0, 150, 200)
#define C_SEL_FG RGB(255, 255, 255)
#define C_LOG    RGB(120, 200, 120)
#define C_HINT   RGB(110, 110, 110)
#define C_LINE   RGB(60, 60, 60)

static void fill(int x, int y, int w, int h, uint16_t c) {
	int i, j;
	for (j = y; j < y + h && j < LCD_H; j++)
		for (i = x; i < x + w && i < LCD_W; i++) fb[j * LCD_W + i] = c;
}

static void text(int x, int y, const char *s, uint16_t fg) {
	for (; *s && x <= LCD_W - 8; s++, x += 8) {
		unsigned ch = (uint8_t)*s, r, b;
		const uint8_t *g;
		if (ch < 0x20 || ch > 0x7f) ch = '?';
		g = font + (ch - 0x20) * 16;
		for (r = 0; r < 16; r++)
			for (b = 0; b < 8; b++)
				if (g[r] >> (7 - b) & 1) fb[(y + r) * LCD_W + x + b] = fg;
	}
}

static char *hex(char *p, uint32_t v, int digits) {
	while (digits--) *p++ = "0123456789abcdef"[v >> (digits * 4) & 15];
	*p = 0;
	return p;
}

static char *str(char *p, const char *s) {
	while (*s) *p++ = *s++;
	*p = 0;
	return p;
}

/* ---- screen layout: title, menu, log, hints ---- */

#define LOG_LINES 6
static char logbuf[LOG_LINES][31];

static void log_line(const char *s) {
	int i;
	for (i = 0; i < LOG_LINES - 1; i++) memcpy(logbuf[i], logbuf[i + 1], sizeof(logbuf[0]));
	for (i = 0; i < 30 && s[i]; i++) logbuf[LOG_LINES - 1][i] = s[i];
	logbuf[LOG_LINES - 1][i] = 0;
}

typedef struct {
	const char *title;
	const char *const *items;
	int count;
} menu_t;

static int progress = -1;		/* 0..1000 while a long job runs */
static uint32_t ram_mb;			/* DRAM size in MiB; 0 until "Memory test" has run */
static uint32_t aon0_boot;		/* AON APB reg 0 as boot0 left it, read before any of our init */

static void draw(const menu_t *m, int sel, const char *hint) {
	int i, y;
	fill(0, 0, LCD_W, LCD_H, C_BG);
	text(4, 4, "mocor recovery v" VERSION, C_TITLE);
	text(4, 22, "Nokia 235 4G - TA-1614", C_SUB);
	fill(0, 42, LCD_W, 1, C_LINE);
	text(4, 48, m->title, C_TITLE);
	for (i = 0, y = 70; i < m->count; i++, y += 20) {
		if (i == sel) {
			fill(0, y - 2, LCD_W, 20, C_SEL_BG);
			text(8, y, m->items[i], C_SEL_FG);
		} else text(8, y, m->items[i], C_ITEM);
	}
	if (progress >= 0) {
		fill(8, 150, LCD_W - 16, 14, C_LINE);
		fill(10, 152, (LCD_W - 20) * progress / 1000, 10, C_SEL_BG);
	}
	fill(0, LCD_H - 18 - LOG_LINES * 16 - 6, LCD_W, 1, C_LINE);
	for (i = 0; i < LOG_LINES; i++)
		text(4, LCD_H - 18 - (LOG_LINES - i) * 16 - 2, logbuf[i], C_LOG);
	text(4, LCD_H - 17, hint ? hint : "Up/Down  OK=select  RSK=back", C_HINT);
	lcd_show(fb);
}

static int wait_key(void) {
	int k;
	while (!(k = keypad_poll(0))) wait_ms(10);
	return k;
}

static void wait_back(void) {
	while (wait_key() != KEY_RSOFT) continue;
}

/* returns the chosen index, or -1 for back */
static int run_menu(const menu_t *m, int sel) {
	for (;;) {
		int k;
		draw(m, sel, 0);
		k = wait_key();
		if (k == KEY_UP) sel = sel ? sel - 1 : m->count - 1;
		else if (k == KEY_DOWN) sel = sel + 1 < m->count ? sel + 1 : 0;
		else if (k == KEY_CENTER || k == KEY_LSOFT || k == KEY_DIAL) return sel;
		else if (k == KEY_RSOFT) return -1;
		else if (k >= '1' && k <= '9' && k - '1' < m->count) return k - '1';
	}
}

/* ---- actions ---- */

static void message(const menu_t *m, int sel, const char *s) {
	log_line(s);
	draw(m, sel, "");
}

static void reboot(const menu_t *m, int sel) {
	message(m, sel, "Rebooting...");
	wdg_reset();
}

static void run_sd(const menu_t *m, int sel) {
	uint32_t len;
	const uint8_t *img = blob("SDBT", &len);
	if (!img) { message(m, sel, "No SD loader in this build"); return; }
	message(m, sel, "Starting fpdoom from SD...");
	/* like the boot ROM: the image goes to IRAM 0x6200 and starts at 0x6400 (ARM).
	   It loads fpbin_t117/fpmain.bin from the SD card; if that fails, it reboots. */
	memcpy((void *)0x6200, img, len);
	__asm__ __volatile__("dsb\n\tisb\n\tmov r0, #0\n\tmcr p15, 0, r0, c7, c5, 0" ::: "r0", "memory");
	((void (*)(void))0x6400)();
}

static uint32_t panel_id;

/* called from the exception vectors (start.S) */
void fault(int type, uint32_t lr, uint32_t dfar, uint32_t dfsr) {
	static const char *const none[] = { 0 };
	static const char *const names[] = { "?", "undefined instr", "prefetch abort", "data abort" };
	menu_t m = { "CRASH", none, 0 };
	char b[31], *p;
	p = str(b, names[type & 3]); log_line(b);
	p = str(b, "lr   0x"); hex(p, lr, 8); log_line(b);
	p = str(b, "addr 0x"); hex(p, dfar, 8); log_line(b);
	p = str(b, "fsr  0x"); hex(p, dfsr, 8); log_line(b);
	progress = -1;
	draw(&m, 0, "any key = reboot");
	wait_key();
	wdg_reset();
}

static char *dec(char *p, uint32_t v) {
	char t[11]; int n = 0;
	do t[n++] = '0' + v % 10; while (v /= 10);
	while (n) *p++ = t[--n];
	*p = 0;
	return p;
}

static uint32_t crc_table[256];

static uint32_t crc32(uint32_t crc, const uint8_t *p, uint32_t n) {
	if (!crc_table[1]) {
		uint32_t i, j, c;
		for (i = 0; i < 256; i++) {
			for (c = i, j = 0; j < 8; j++) c = c & 1 ? 0xedb88320 ^ c >> 1 : c >> 1;
			crc_table[i] = c;
		}
	}
	crc = ~crc;
	while (n--) crc = crc_table[(crc ^ *p++) & 0xff] ^ crc >> 8;
	return ~crc;
}

static int confirm(const char *title, const char *l1, const char *l2) {
	static const char *const none[] = { 0 };
	menu_t m = { title, none, 0 };
	int i, k;
	for (i = 0; i < LOG_LINES; i++) logbuf[i][0] = 0;
	log_line(l1); log_line(l2);
	draw(&m, 0, "OK=start  RSK=cancel");
	while ((k = wait_key()) != KEY_CENTER && k != KEY_LSOFT && k != KEY_RSOFT);
	for (i = 0; i < LOG_LINES; i++) logbuf[i][0] = 0;
	return k != KEY_RSOFT;
}

/* Whole flash, raw (on-die ECC off), 2048 + 64 bytes per page: the same format as the PC dump
   (dump/nand_raw_oob.bin), so tools/split_oob.py and the restore scripts take it as is. */
#define BACKUP_BUF ((uint8_t *)0x80800000)
#define BLOCK_RAW (NAND_PAGES_PER_BLOCK * (NAND_PAGE + NAND_SPARE))

static const menu_t *status_menu;

static void sd_status(const char *s) {
	char b[31], *p;
	uint32_t t = timer_ms();
	p = str(b, s); p = str(p, " @"); dec(p, t);
	log_line(b);
	draw(status_menu, 0, "");
}

static void sd_trace(unsigned cmd, uint32_t arg) {
	char b[31], *p;
	p = str(b, "  CMD"); p = dec(p, cmd); p = str(p, " "); p = hex(p, arg, 8); p = str(p, " @"); dec(p, timer_ms());
	log_line(b);
	draw(status_menu, 0, "");
}

static void backup(const menu_t *mm, int sel) {
	static const char *const none[] = { 0 };
	menu_t m = { "Back up to SD card", none, 0 };
	char name[24], b[40], *p;
	void *f;
	uint32_t blk, crc = 0, t0, i;
	int r, err = 0;

	if (!confirm("Back up to SD card", "Whole flash, 135 MB, raw.", "Takes several minutes.")) return;
	log_line("Mounting the SD card...");
	draw(&m, 0, "");
	status_menu = &m;
	if ((r = sd_mount(sd_status, sd_trace))) {
		log_line(r == -1 ? "No SD card (or init failed)" : "SD card is not FAT32");
		draw(&m, 0, "RSK=back"); wait_back(); return;
	}
	sd_set_trace(sd_trace);
	sd_status("folder MOCOR");
	if (sd_mkdir("MOCOR")) { log_line("Can't make MOCOR folder"); err = 1; }
	sd_status("finding a free name");
	for (i = 1; !err && i < 10000; i++) {
		p = str(name, "MOCOR/NAND"); p = dec(p, i);
		/* zero-pad to 4 digits */
		{ int len = p - (name + 10); if (len < 4) { memmove(name + 10 + 4 - len, name + 10, len + 1); memset(name + 10, '0', 4 - len); } }
		str(name + 14, ".BIN");
		if (!sd_exists(name)) break;
	}
	if (!err) sd_status("creating the file");
	if (!err && !(f = sd_create(name))) { log_line("Can't create the file"); err = 1; }
	sd_set_trace(0);
	if (err) { draw(&m, 0, "RSK=back"); wait_back(); return; }

	p = str(b, "Writing "); str(p, name); log_line(b);
	t0 = timer_ms();
	progress = 0;
	for (blk = 0; blk < NAND_BLOCKS; blk++) {
		uint32_t pg;
		for (pg = 0; pg < NAND_PAGES_PER_BLOCK; pg++) {
			uint8_t *d = BACKUP_BUF + pg * (NAND_PAGE + NAND_SPARE);
			if (nand_read_page(blk * NAND_PAGES_PER_BLOCK + pg, d, d + NAND_PAGE, 0) < 0) { err = 2; break; }
		}
		if (err) break;
		crc = crc32(crc, BACKUP_BUF, BLOCK_RAW);
		if (sd_write(f, BACKUP_BUF, BLOCK_RAW)) { err = 3; break; }
		if (keypad_poll(0) == KEY_RSOFT) { err = 4; break; }
		if (!blk || (blk & 3) == 3 || blk == NAND_BLOCKS - 1) {
			uint32_t el = (timer_ms() - t0) / 1000, left = el * (NAND_BLOCKS - blk - 1) / (blk + 1);
			progress = (blk + 1) * 1000 / NAND_BLOCKS;
			p = str(b, "block "); p = dec(p, blk + 1); p = str(p, "/1024, "); p = dec(p, left / 60);
			p = str(p, " min left");
			memcpy(logbuf[LOG_LINES - 1], b, 31); logbuf[LOG_LINES - 1][30] = 0;
			draw(&m, 0, "RSK=cancel");
		}
	}
	{ uint8_t tmp[NAND_PAGE + NAND_SPARE] __attribute__((aligned(32)));
	  nand_read_page(0, tmp, tmp + NAND_PAGE, 0x10); }	/* back to the boot ROM's setting (on-die ECC on) */
	sd_close(f);
	progress = -1;
	if (err) {
		log_line(err == 2 ? "NAND read timeout - stopped" : err == 3 ? "SD write failed (card full?)" :
			"Cancelled");
		log_line("The file is incomplete.");
	} else {
		/* a small text file next to it, with the CRC32 to check on the PC */
		char info[200];
		void *t;
		p = str(info, "mocor recovery " VERSION " backup\r\nfile: "); p = str(p, name + 6);
		p = str(p, "\r\nformat: raw NAND pages, 2048 data + 64 spare (like dump/nand_raw_oob.bin)\r\nsize: ");
		p = dec(p, NAND_BLOCKS * BLOCK_RAW); p = str(p, "\r\ncrc32: "); p = hex(p, crc, 8);
		p = str(p, "\r\nchip id: "); p = hex(p, chip_id(), 8); p = str(p, "\r\n");
		str(name + 15, "TXT");
		if ((t = sd_create(name))) { sd_write(t, info, p - info); sd_close(t); }
		p = str(b, "Done. crc32 "); hex(p, crc, 8); log_line(b);
		p = str(b, "Info: "); str(p, name + 6); log_line(b);
	}
	p = str(b, "Took "); p = dec(p, (timer_ms() - t0) / 1000); str(p, " s"); log_line(b);
	draw(&m, 0, "RSK=back");
	wait_back();
	(void)mm; (void)sel;
}

static void info(void) {
	static const char *const none[] = { 0 };
	menu_t m = { "Phone info", none, 0 };
	char b[31], *p;
	int i;
	for (i = 0; i < LOG_LINES; i++) logbuf[i][0] = 0;
	p = str(b, "Chip id:  0x"); hex(p, chip_id(), 8); log_line(b);
	p = str(b, "Panel id: 0x"); hex(p, panel_id, 6); log_line(b);
	p = str(b, "boot0 keys: "); p = hex(p, MEM4(0x1048), 2); p = str(p, " "); hex(p, MEM4(0x104c), 8);
	log_line(b);
	if (ram_mb) {
		p = str(b, "DRAM:     "); p = dec(p, ram_mb); str(p, " MiB");
		log_line(b);
	}
	/* bits 17-18 are the audio codec's enable gate (set by the stock codec driver through the
	 * 0x402e1000 SET alias); read only - nothing here writes them */
	p = str(b, "AON reg0: 0x"); p = hex(p, aon0_boot, 8); p = str(p, " aud "); dec(p, aon0_boot >> 17 & 3);
	log_line(b);
	log_line("Payload: flash block 605");
	draw(&m, 0, "RSK=back");
	wait_back();
	for (i = 0; i < LOG_LINES; i++) logbuf[i][0] = 0;
}

static void mem_test(void) {
	static const char *const none[] = { 0 };
	menu_t m = { "Memory test", none, 0 };
	char b[31], *p;
	int i, status;
	uint32_t at;
	for (i = 0; i < LOG_LINES; i++) logbuf[i][0] = 0;
	log_line("Probing DRAM size...");
	draw(&m, 0, "");
	ram_mb = mem_probe_mb(&status, &at);
	if (status == MEM_PROBE_OK) {
		p = str(b, "DRAM size: "); p = dec(p, ram_mb); str(p, " MiB");
		log_line(b);
		p = str(b, "aliases at 0x"); hex(p, 0x80200000u + ram_mb * 1024u * 1024u, 8);
		log_line(b);
	} else if (status == MEM_PROBE_ABORT) {
		p = str(b, "No decode at 0x");
		hex(p, 0x80200000u + at * 1024u * 1024u, 8);
		log_line(b);
		p = str(b, "so DRAM is under "); p = dec(p, at + 2); str(p, " MiB");
		log_line(b);
	} else {
		log_line("No alias up to 256 MiB:");
		log_line("DRAM is 256 MiB or more.");
	}
	draw(&m, 0, "RSK=back");
	wait_back();
	for (i = 0; i < LOG_LINES; i++) logbuf[i][0] = 0;
}

static void key_test(void) {
	static const char *const none[] = { 0 };
	menu_t m = { "Key test (RSK twice = back)", none, 0 };
	int i, k, raw = 0, last = 0;
	char b[31], *p;
	for (i = 0; i < LOG_LINES; i++) logbuf[i][0] = 0;
	draw(&m, 0, "Press any key");
	for (;;) {
		while (!(k = keypad_poll(&raw))) wait_ms(10);
		p = str(b, "code 0x"); p = hex(p, raw, 2); p = str(p, "  key 0x"); p = hex(p, k, 2);
		if (k >= 0x20 && k < 0x7f) { p = str(p, " '"); *p++ = k; *p++ = '\''; *p = 0; }
		log_line(b);
		draw(&m, 0, "Press any key");
		if (k == KEY_RSOFT && last == KEY_RSOFT) break;
		last = k;
	}
	for (i = 0; i < LOG_LINES; i++) logbuf[i][0] = 0;
}


/* ---- restore / install from SD: resource partition only (blocks 445..604, see nand.h) ---- */

#define CUR_BUF ((uint8_t *)0x80900000)
#define MAX_FILES 10

typedef struct { char name[40]; uint32_t size; int kind; } sdfile_t;	/* kind 1 theme, 2 backup */
static sdfile_t files[MAX_FILES];
static char file_text[MAX_FILES][31];
static const char *file_items[MAX_FILES];
static int nfiles;

static int ends_with(const char *s, const char *ext) {
	size_t n = strlen(s), m = strlen(ext), i;
	if (n < m) return 0;
	for (i = 0; i < m; i++) {
		char a = s[n - m + i];
		if (a >= 'a' && a <= 'z') a -= 32;
		if (a != ext[i]) return 0;
	}
	return 1;
}

static int collect(void *d, const char *name, uint32_t size) {
	sdfile_t *f = &files[nfiles];
	char *p;
	int kind = 0;
	(void)d;
	if (ends_with(name, ".THM") && size && !(size % BLOCK_RAW) &&
			size / BLOCK_RAW <= NAND_WR_LAST - NAND_WR_FIRST + 1) kind = 1;
	else if (ends_with(name, ".BIN") && size == NAND_BLOCKS * BLOCK_RAW) kind = 2;
	if (!kind || strlen(name) >= sizeof(f->name)) return 0;
	str(f->name, name);
	f->size = size;
	f->kind = kind;
	p = str(file_text[nfiles], kind == 1 ? "Theme " : "Resources from ");
	{ int i; for (i = 0; name[i] && p < file_text[nfiles] + 30; i++) *p++ = name[i]; *p = 0; }
	file_items[nfiles] = file_text[nfiles];
	return ++nfiles == MAX_FILES;
}

static int blank(const uint8_t *p, uint32_t n) {
	const uint32_t *w = (const uint32_t *)p;
	for (n /= 4; n; n--) if (*w++ != ~0u) return 0;
	return 1;
}

static int same(const uint8_t *a, const uint8_t *b, uint32_t n) {
	const uint32_t *x = (const uint32_t *)a, *y = (const uint32_t *)b;
	for (n /= 4; n; n--) if (*x++ != *y++) return 0;
	return 1;
}

static void read_block(uint32_t blk, uint8_t *dst) {
	uint32_t pg;
	for (pg = 0; pg < NAND_PAGES_PER_BLOCK; pg++) {
		uint8_t *d = dst + pg * (NAND_PAGE + NAND_SPARE);
		if (nand_read_page(blk * NAND_PAGES_PER_BLOCK + pg, d, d + NAND_PAGE, 0) < 0)
			memset(d, 0, NAND_PAGE + NAND_SPARE);	/* timeout: forces a mismatch */
	}
}

static const char *nand_err(int r) {
	return r == -3 ? "bad block" : r == -4 ? "erase failed" : r == -5 ? "program failed" :
		r == -2 ? "block not allowed" : "NAND timeout";
}

static void restore_file(const sdfile_t *sf) {
	static const char *const none[] = { 0 };
	menu_t m = { "Restore from SD card", none, 0 };
	char path[48], b[40], *p;
	void *f;
	uint32_t n, i, written = 0, skipped = 0, t0;
	int err = 0;

	p = str(path, "MOCOR/"); str(p, sf->name);
	n = sf->kind == 1 ? sf->size / BLOCK_RAW : NAND_WR_LAST - NAND_WR_FIRST + 1;
	if (!(f = sd_open(path))) { log_line("Can't open the file"); goto out; }
	if (sf->kind == 2 && sd_seek(f, NAND_WR_FIRST * BLOCK_RAW)) { log_line("Seek failed"); goto out; }
	if (sd_read(f, BACKUP_BUF, BLOCK_RAW)) { log_line("Read failed"); goto out; }
	/* a resource partition starts with the sres container, in the static-partition page format */
	if (memcmp(BACKUP_BUF, "sres0001", 8) || memcmp(BACKUP_BUF + NAND_PAGE, "\xff\xd4\x40\xff", 4)) {
		log_line("Not a resource image - refused");
		goto out;
	}
	p = str(b, "Write "); p = dec(p, n); p = str(p, " blocks from "); dec(p, NAND_WR_FIRST);
	{
		char b2[31];
		p = str(b2, "(to "); p = dec(p, NAND_WR_FIRST + n - 1); str(p, "), verify each");
		if (!confirm("Restore resources", b, b2)) { sd_close(f); return; }
	}
	log_line(sf->name);
	t0 = timer_ms();
	progress = 0;
	for (i = 0; i < n && !err; i++) {
		uint32_t blk = NAND_WR_FIRST + i, pg, attempt;
		if (i && sd_read(f, BACKUP_BUF, BLOCK_RAW)) { log_line("SD read failed"); err = 1; break; }
		read_block(blk, CUR_BUF);
		if (same(BACKUP_BUF, CUR_BUF, BLOCK_RAW)) { skipped++; goto next; }
		for (attempt = 0; attempt < 2; attempt++) {
			int r = nand_erase_block(blk);
			if (r) { p = str(b, "block "); p = dec(p, blk); p = str(p, ": "); str(p, nand_err(r));
				log_line(b); err = 1; break; }
			for (pg = 0; pg < NAND_PAGES_PER_BLOCK && !err; pg++) {
				const uint8_t *d = BACKUP_BUF + pg * (NAND_PAGE + NAND_SPARE);
				if (blank(d, NAND_PAGE + NAND_SPARE)) continue;
				r = nand_program_page(blk * NAND_PAGES_PER_BLOCK + pg, d);
				if (r) { p = str(b, "page "); p = dec(p, pg); p = str(p, ": "); str(p, nand_err(r));
					log_line(b); err = 1; }
			}
			if (err) break;
			read_block(blk, CUR_BUF);
			if (same(BACKUP_BUF, CUR_BUF, BLOCK_RAW)) break;
		}
		if (!err && attempt == 2) {
			p = str(b, "block "); p = dec(p, blk); str(p, ": verify failed"); log_line(b); err = 1;
		}
		if (!err) written++;
next:
		progress = (i + 1) * 1000 / n;
		p = str(b, "block "); p = dec(p, i + 1); p = str(p, "/"); p = dec(p, n); p = str(p, " written ");
		dec(p, written);
		memcpy(logbuf[LOG_LINES - 1], b, 31); logbuf[LOG_LINES - 1][30] = 0;
		draw(&m, 0, "");
	}
	{ uint8_t tmp[NAND_PAGE + NAND_SPARE] __attribute__((aligned(64)));
	  nand_read_page(0, tmp, tmp + NAND_PAGE, 0x10); }	/* back to the boot ROM's setting */
	sd_close(f);
	progress = -1;
	if (err) {
		log_line("STOPPED. The resources may be");
		log_line("incomplete: restore a backup.");
	} else {
		p = str(b, "Done: "); p = dec(p, written); p = str(p, " written, "); dec(p, skipped);
		log_line(b);
		log_line("Reboot to see it.");
	}
	p = str(b, "Took "); p = dec(p, (timer_ms() - t0) / 1000); str(p, " s"); log_line(b);
out:
	draw(&m, 0, "RSK=back");
	wait_back();
}

static void restore(void) {
	static const char *const none[] = { 0 };
	menu_t m = { "Restore from SD card", none, 0 };
	int r, i, c;
	for (i = 0; i < LOG_LINES; i++) logbuf[i][0] = 0;
	log_line("Mounting the SD card...");
	draw(&m, 0, "");
	if ((r = sd_mount(0, 0))) {
		log_line(r == -1 ? "No SD card (or init failed)" : "SD card is not FAT32");
		draw(&m, 0, "RSK=back"); wait_back(); return;
	}
	nfiles = 0;
	sd_list("MOCOR", collect, 0);
	if (!nfiles) {
		log_line("Nothing to restore in MOCOR/:");
		log_line(" NAME.THM = a theme build");
		log_line("  (mmires_pages.bin)");
		log_line(" NANDxxxx.BIN = a backup");
		draw(&m, 0, "RSK=back"); wait_back(); return;
	}
	for (i = 0; i < LOG_LINES; i++) logbuf[i][0] = 0;
	log_line("Writes the resource partition");
	log_line("only (theme, texts, sounds).");
	{
		menu_t fm = { "Restore from SD card", file_items, nfiles };
		c = run_menu(&fm, 0);
	}
	for (i = 0; i < LOG_LINES; i++) logbuf[i][0] = 0;
	if (c >= 0) restore_file(&files[c]);
	for (i = 0; i < LOG_LINES; i++) logbuf[i][0] = 0;
}

/* ---- audio gate probe ----
 * The first write in the audio work, kept as small as possible. It sets AON APB register 0 bits 17-18
 * through the register's SET alias 0x402e1000 - exactly what the stock codec driver does (0x80a36b36,
 * sprd_codec_state_v0.c) - reads the codec's AP-side block at 0x40000000 (+0x00..+0x3c) with data
 * aborts caught, then clears only the bits it set through the CLR alias 0x402e2000. Nothing else is
 * written: no flash, no NV, no analog-die (PMIC) register.
 * A bus *stall* (as opposed to an abort) cannot be caught; if the phone freezes, take the battery out -
 * nothing persistent has changed. */
#define AON_REG0 0x402e0000u
#define AON_SET  0x402e1000u
#define AON_CLR  0x402e2000u
#define AUD_GATE 0x00060000u			/* bits 17-18 */
#define CODEC_AP 0x40000000u
#define CODEC_N  16

struct codec_read {
	volatile uint32_t v[CODEC_N];
	volatile int n;				/* words read so far: still right after a long jump */
};

static void codec_read_fn(void *p) {
	struct codec_read *r = p;
	while (r->n < CODEC_N) {
		r->v[r->n] = MEM4(CODEC_AP + r->n * 4);
		r->n = r->n + 1;
	}
}

static void audio_probe(void) {
	static char lines[6][31];
	static const char *items[6];
	menu_t m = { "Audio gate probe", items, 0 };
	struct codec_read r;
	uint32_t before, on, after, set;
	int i, j, faulted;
	char b[31], *p;
	if (!confirm("Audio gate probe", "Sets AON bits 17-18, reads", "0x40000000..3c, clears them.")) return;
	before = MEM4(AON_REG0);
	set = AUD_GATE & ~before;		/* only the bits that were off; leave the rest alone */
	MEM4(AON_SET) = set;
	__asm__ volatile ("dsb" ::: "memory");
	wait_ms(1);				/* let the gated clock start */
	on = MEM4(AON_REG0);
	r.n = 0;
	faulted = mem_guarded(codec_read_fn, &r);
	MEM4(AON_CLR) = set;
	__asm__ volatile ("dsb" ::: "memory");
	after = MEM4(AON_REG0);

	for (i = 0; i < 6 && i * 3 < r.n; i++) {	/* "OO vvvvvvvv vvvvvvvv vvvvvvvv": 29 chars */
		p = hex(lines[i], i * 12, 2);
		for (j = 0; j < 3 && i * 3 + j < r.n; j++) { *p++ = ' '; p = hex(p, r.v[i * 3 + j], 8); }
		items[i] = lines[i];
	}
	m.count = i;
	for (i = 0; i < LOG_LINES; i++) logbuf[i][0] = 0;
	p = str(b, "AON before 0x"); p = hex(p, before, 8); p = str(p, " aud "); dec(p, before >> 17 & 3);
	log_line(b);
	p = str(b, "AON on     0x"); p = hex(p, on, 8); p = str(p, " aud "); dec(p, on >> 17 & 3);
	log_line(b);
	p = str(b, "AON after  0x"); p = hex(p, after, 8); p = str(p, " aud "); dec(p, after >> 17 & 3);
	log_line(b);
	if (faulted) { p = str(b, "ABORT after "); p = dec(p, r.n); str(p, " words"); }
	else str(b, "Read 16 words, no abort");
	log_line(b);
	draw(&m, -1, "RSK=back");
	wait_back();
	for (i = 0; i < LOG_LINES; i++) logbuf[i][0] = 0;
}

/* ---- analog codec dump (read only) ----
 * The SC2720 codec's analog-die registers, as the stock driver addresses them: the analog bank
 * 0x40608700-0x4060877c, the second bank 0x40608800-0x4060883c, and the enable / reset registers
 * 0x40608c00-0x40608c14 (codec power is 0x40608c08 bit 0x10). 16-bit registers, read with the bounded
 * adi_read_to(); a read that does not complete shows as "----". Nothing is written. */
static const struct { uint32_t first, n; } dump_ranges[] = {
	{ 0x40608700, 32 }, { 0x40608800, 16 }, { 0x40608c00, 6 },
};
#define DUMP_PER_LINE 4
#define DUMP_LINES 14			/* 8 + 4 + 2 lines of up to four registers */

/* rows of DUMP_PER_LINE registers ("off v v v v"), read with the bounded adi_read_to(); returns the
 * row count and adds read failures to *timeouts and non-zero values to *nonzero */
static int dump_rows(char (*lines)[31], unsigned first_range, unsigned n_ranges, int *timeouts, int *nonzero) {
	int nl = 0, i, k;
	unsigned r;
	char *p;
	for (r = first_range; r < first_range + n_ranges; r++)
		for (i = 0; i < (int)dump_ranges[r].n; i += DUMP_PER_LINE) {
			uint32_t a0 = dump_ranges[r].first + i * 4, v;
			p = hex(lines[nl], a0 & 0xfff, 3);
			for (k = 0; k < DUMP_PER_LINE && i + k < (int)dump_ranges[r].n; k++) {
				*p++ = ' ';
				if (adi_read_to(a0 + k * 4, &v)) { p = str(p, "----"); (*timeouts)++; }
				else { p = hex(p, v, 4); if (v) (*nonzero)++; }
			}
			nl++;
		}
	return nl;
}

/* page through rows six at a time under the current log lines; RSK leaves */
static void dump_pages(const char *title, char (*lines)[31], int nl) {
	static const char *items[6];
	menu_t m = { title, items, 0 };
	int page = 0, pages = (nl + 5) / 6, i, k;
	char b[31], *p;
	for (;;) {
		m.count = 0;
		for (i = page * 6; i < nl && i < page * 6 + 6; i++) items[m.count++] = lines[i];
		p = str(b, "Page "); p = dec(p, page + 1); p = str(p, "/"); p = dec(p, pages);
		str(p, "  OK=next RSK=back");
		draw(&m, -1, b);
		k = wait_key();
		if (k == KEY_RSOFT) break;
		if (k == KEY_UP || k == KEY_LEFT) page = page ? page - 1 : pages - 1;
		else page = page + 1 < pages ? page + 1 : 0;
	}
	for (i = 0; i < LOG_LINES; i++) logbuf[i][0] = 0;
}

static void analog_dump(void) {
	static char lines[DUMP_LINES][31];
	int nl, timeouts = 0, nonzero = 0, i;
	char b[31], *p;
	nl = dump_rows(lines, 0, sizeof(dump_ranges) / sizeof(dump_ranges[0]), &timeouts, &nonzero);
	for (i = 0; i < LOG_LINES; i++) logbuf[i][0] = 0;
	log_line("ADI regs, 16 bit, read only");
	log_line("row 40608xxx, +4 per column");
	p = str(b, "Timeouts: "); dec(p, timeouts); log_line(b);
	dump_pages("Analog codec dump", lines, nl);
}

/* ---- codec power probe ----
 * PWR_S step 0 of the stock codec driver (0x80a3221a): 0x40608c08 |= 0x10, the codec's power bit.
 * Read-change-write of that one register only - the same kind of access recovery already makes to it
 * on every start (fpdoom's backlight init: 0x40608c08 |= 0x200) - then the two codec banks are read
 * with the bounded adi_read_to(), and the bit is cleared again if this probe set it. Every other bit
 * of 0x40608c08 is written back as read. No other analog-die register is written. */
#define PMU_EN   0x40608c08u
#define CODEC_PD 0x10u

static void codec_power_probe(void) {
	static char lines[12][31];
	uint32_t before, on, cur, after = 0, set;
	int nl, timeouts = 0, nonzero = 0, i;
	char b[31], *p;
	if (!confirm("Codec power probe", "Sets 0x40608c08 bit 0x10,", "reads codec banks, clears it.")) return;
	for (i = 0; i < LOG_LINES; i++) logbuf[i][0] = 0;
	if (adi_read_to(PMU_EN, &before)) {
		static const char *const none[] = { 0 };
		menu_t m = { "Codec power probe", none, 0 };
		log_line("Can't read 0x40608c08 -");
		log_line("nothing written.");
		draw(&m, -1, "RSK=back");
		wait_back();
		for (i = 0; i < LOG_LINES; i++) logbuf[i][0] = 0;
		return;
	}
	set = CODEC_PD & ~before;		/* only if it was off */
	adi_write(PMU_EN, (before | CODEC_PD) & 0xffff);
	wait_ms(5);				/* let the domain come up (the stock driver waits a tick) */
	if (adi_read_to(PMU_EN, &on)) on = 0xffffffff;
	nl = dump_rows(lines, 0, 2, &timeouts, &nonzero);	/* 0x40608700-77c and 0x40608800-83c */
	if (set && !adi_read_to(PMU_EN, &cur)) adi_write(PMU_EN, cur & ~set & 0xffff);
	adi_read_to(PMU_EN, &after);

	p = str(b, "c08 before "); p = hex(p, before, 4); log_line(b);
	p = str(b, "c08 on     "); p = hex(p, on, 4); log_line(b);
	p = str(b, "c08 after  "); p = hex(p, after, 4); log_line(b);
	p = str(b, "Non-zero: "); p = dec(p, nonzero); p = str(p, " timeouts: "); dec(p, timeouts);
	log_line(b);
	dump_pages("Codec power probe", lines, nl);
}

static void advanced(void) {
	static const char *const items[] = { "Memory test", "Audio gate probe", "Analog codec dump",
		"Codec power probe", "Key test" };
	static const menu_t am = { "Advanced", items, 5 };
	int sel = 0;
	for (;;) {
		int c = run_menu(&am, sel);
		if (c < 0) return;
		sel = c;
		if (c == 0) mem_test();
		else if (c == 1) audio_probe();
		else if (c == 2) analog_dump();
		else if (c == 3) codec_power_probe();
		else key_test();
	}
}

static const char *const main_items[] = {
	"Reboot system now",
	"Run from SD card (fpdoom)",
	"Back up to SD card",
	"Restore from SD card",
	"Phone info",
	"Advanced >",
};
static const menu_t main_menu = { "Main menu", main_items, 6 };

int main(void) {
	uint32_t len;
	const uint32_t *pinmap = blob("PINM", &len);
	const short *keymap;
	int sel = 0;

	aon0_boot = MEM4(0x402e0000);		/* first, before chip_init() and pin_init() set bits */
	chip_init();				/* clocks/PMU as fpdoom's sdboot sets them (SD needs it) */
	if (pinmap) pin_init(pinmap, len);
	panel_id = lcd_init();
	backlight(60);
	keymap = blob("KEYM", 0);
	if (!keymap) {
		/* without a keymap there is no way to choose: show it and reboot normally */
		log_line("keymap.bin missing - rebooting");
		draw(&main_menu, -1, "");
		wait_ms(3000);
		wdg_reset();
	}
	keypad_init(keymap);
	log_line("Release 0. Choose an action.");

	for (;;) {
		int c = run_menu(&main_menu, sel);
		if (c < 0) continue;
		sel = c;
		switch (c) {
		case 0: reboot(&main_menu, sel); break;
		case 1: run_sd(&main_menu, sel); break;
		case 2: backup(&main_menu, sel); break;
		case 3: restore(); break;
		case 4: info(); break;
		case 5: advanced(); break;
		}
	}
}
