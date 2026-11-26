/* mocor recovery: a recovery-style boot menu for the Nokia 235 4G (TA-1614).
 * Started by the custom boot0 when 0 is held at power-on (see tools/bootmenu/hook.S), or over USB for
 * testing (flashtest/stepR_usb.sh). Text menu: Up/Down move, OK (centre) or left soft key selects,
 * right soft key goes back, number keys pick an item directly. */
#include "hw.h"

#define VERSION "0.1"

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

#define LOG_LINES 4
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
	log_line("Payload: flash block 605");
	draw(&m, 0, "RSK=back");
	while (wait_key() != KEY_RSOFT);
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

static const char *const main_items[] = {
	"Reboot system now",
	"Run from SD card (fpdoom)",
	"Phone info",
	"Key test",
};
static const menu_t main_menu = { "Main menu", main_items, 4 };

int main(void) {
	uint32_t len;
	const uint32_t *pinmap = blob("PINM", &len);
	const short *keymap;
	int sel = 0;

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
		case 2: info(); break;
		case 3: key_test(); break;
		}
	}
}
