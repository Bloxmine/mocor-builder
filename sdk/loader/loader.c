/* App SDK loader / App manager v0.3 (milestone M3): lists and runs app packages from the memory card.
 *
 * Reached from a main-menu entry (the row's handler points at menu_entry, 0x88c00000).
 *   List window ("Apps", Torch's window id): a stock list control (type 3, item style 6) filled with
 *     every E:\APPS\*.APP and focused, so the arrow keys move the highlight natively. Left softkey,
 *     middle softkey or centre key (0xe001 / 0xe004 / 0xfa1b, as the stock Settings lists) open the
 *     highlighted app in an app window. Back frees the state and closes.
 *   App window (the stock Help window's id and text control): when it opens, the app is read, checked
 *     (header, CRC-32), the D-cache cleaned and the I-cache invalidated, app_main(api, win, text_ctrl)
 *     called, and the buffer freed (the text control copies its strings). Back closes it and MOCOR's
 *     window stack shows the list again. Failures are shown as text.
 * Both windows get the same heap state block as add_data, fetched with 0x88565866 and validated (DRAM
 * range, alignment, magic, self pointer). Big buffers live in that block; stack frames stay small.
 *
 * History on hardware (2026-11-27): v0 used a text control for the list - a focused text control takes
 * every key for scrolling, and MOCOR focuses a window's only control anyway, so only labelled softkeys
 * reached the window (v0.2 navigated with them; 0xe001 = left softkey). v0.3 uses the list control.
 *
 * Stock functions (firmware of the Nokia 235 4G TA-1614; NOTES.md "App SDK"), Thumb unless noted:
 *   MMK_CreateWin(table, add) 0x885644e0   MMK_CloseWin(win) 0x880e75ae   get_add_data(win) 0x88565866
 *   set_active_ctrl(win, ctrl) 0x88a0af24  set_title(win, w, len, f) 0x88a0ddc4
 *   set_text(ctrl, w, len, upd) 0x880d8ca8
 *   list: set_max(ctrl, max, dyn) 0x880df5dc  set_cur(ctrl, i) 0x880da9d4  get_cur(ctrl) 0x880dfa3e
 *         append_str(w, len, user, skl, [skm, skr, ctrl, style]) 0x8831c3c4 (builds the item, content
 *         type 2 = string buffer, and calls append_item 0x8853ca74)
 *   open(path, mode, 0, 0) 0x88a078ba  size(h, &n) 0x8809e3e4  read(h, b, n, &got, 0) 0x8809e242
 *   close(h) 0x88a07820   SFS_FindFirstFile(pat, &fd) 0x8809e3e8   SFS_FindNextFile(h, &fd) 0x8809e6e8
 *   SFS_FindClose(h) 0x8809e726   find data: 0x22c bytes, UTF-16 name at +0x1c
 *   alloc(size, 0x44444444, file, line) 0x81098b98   free(p) 0x81098eca   (kernel)
 *   D-cache clean range(addr, len) 0x8147ca10 (ARM)   I-cache invalidate all 0x8147c9e0 (ARM)
 */
#include "sdk.h"

#define MMK_CreateWin         ((u32 (*)(const u32 *table, void *add_data))0x885644e1)
#define MMK_CloseWin          ((u32 (*)(u32 win_id))0x880e75af)
#define stock_send_msg        ((u32 (*)(u32 win_id, u32 msg, void *param))0x88535865)
#define stock_get_add_data    ((void *(*)(u32 win_id))0x88565867)
#define stock_set_active_ctrl ((u32 (*)(u32 win_id, u32 ctrl_id))0x88a0af25)
#define stock_set_title       ((u32 (*)(u32 win_id, const u16 *wstr, u16 len, u32 flush))0x88a0ddc5)
#define stock_set_text        ((u32 (*)(u32 ctrl_id, const u16 *wstr, u16 len, u32 update))0x880d8ca9)
/* list control (stock Settings lists 0x880c3456 and the string helper's callers) */
#define list_set_max          ((u32 (*)(u32 ctrl_id, u32 max, u32 is_dynamic))0x880df5dd)
#define list_set_cur          ((u32 (*)(u32 ctrl_id, u32 index))0x880da9d5)
#define list_get_cur          ((u32 (*)(u32 ctrl_id))0x880dfa3f)
#define list_append_str       ((void (*)(const u16 *wstr, u32 len, u32 user_data, u32 sk_l, u32 sk_m, \
                                         u32 sk_r, u32 ctrl_id, u32 style))0x8831c3c5)
#define fs_open               ((u32 (*)(const u16 *path, u32 mode, u32 a, u32 b))0x88a078bb)
#define fs_size               ((u32 (*)(u32 h, u32 *size))0x8809e3e5)
#define fs_read               ((u32 (*)(u32 h, void *buf, u32 n, u32 *got, void *overlapped))0x8809e243)
#define fs_close              ((u32 (*)(u32 h))0x88a07821)
#define fs_find_first         ((u32 (*)(const u16 *pattern, void *find_data))0x8809e3e9)
#define fs_find_next          ((u32 (*)(u32 h, void *find_data))0x8809e6e9)
#define fs_find_close         ((u32 (*)(u32 h))0x8809e727)
#define k_alloc               ((void *(*)(u32 size, u32 tag, const char *file, u32 line))0x81098b99)
#define k_free                ((void (*)(void *p))0x81098ecb)
#define dcache_clean          ((void (*)(u32 addr, u32 len))0x8147ca10)	/* ARM state */
#define icache_inv_all        ((void (*)(void))0x8147c9e0)			/* ARM state */

#define MSG_OPEN_WINDOW    0xf021u
#define MSG_FULL_PAINT     0xf025u
#define MSG_LEFT_SOFTKEY   0xe001u	/* taken to be the left softkey (Torch's first pair) - "Next" */
#define MSG_LEFT_KEY       0xfa16u
#define MSG_MID_SOFTKEY    0xe004u	/* taken to be the middle softkey / centre key - "Open" */
#define MSG_MID_KEY        0xfa1bu
#define MSG_CANCEL_SOFTKEY 0xe002u
#define MSG_CANCEL_KEY     0xfa17u
#define FS_OPEN_READ       0x31u
#define FIND_DATA_SIZE     0x22c
#define FIND_NAME          0x1c

#define WIN_ID    0x00150022u
#define CTRL_TEXT 0x0008002eu	/* the stock Help window's text control */
#define APP_WIN_ID 0x0008000au	/* the stock Help window's id (table 0x883f7504) */
#define CTRL_LIST 0x00110177u	/* a stock type-3 list control id (window 0x88633b90) */
#define LIST_TYPE_TEXT 3u	/* f009 type used with item style 6 */
#define ITEM_STYLE_TEXT 6u
#define SK_L 0x40110001u		/* softkey arguments as the stock caller passes them; the helper */
#define SK_M 0x40000001u		/* sets its own item softkeys and ignores these */
#define SK_R 0x4000118fu
#define TXT_HELLO 0x40000813u
#define TXT_NONE  0x40000001u
#define TXT_BACK  0x40000012u
#define TXT_NEXT  0x40000d48u	/* "Next" */
#define TXT_OPEN  0x40000cbcu	/* "Open" */
#define MAX_APP   (512u * 1024)
#define MAX_APPS  9
#define NAME_LEN  40
#define STATE_MAGIC 0x4d505041u		/* "APPM" */

struct msg { u16 w[640]; u32 n; };

/* everything big lives here, in the heap block, so the UI task's stack only carries small frames */
struct state {
	u32 magic;
	struct state *self;
	u32 n, sel;
	u16 names[MAX_APPS][NAME_LEN];
	struct msg text;
	u8 fd[FIND_DATA_SIZE];
};

static void *api_alloc(u32 size) { return k_alloc(size, 0x44444444u, "sdk app", 0); }

static const struct sdk_api api = {
	.version = SDK_API_VERSION,
	.size = sizeof(struct sdk_api),
	.set_title = stock_set_title,
	.set_text = stock_set_text,
	.alloc = api_alloc,
	.free = k_free,
};

/* ---- text composed on the stack (no writable globals in this image) ---- */

static void put(struct msg *m, const char *s) { while (*s && m->n < 639) m->w[m->n++] = (u8)*s++; }
static void putw(struct msg *m, const u16 *s) { while (*s && m->n < 639) m->w[m->n++] = *s++; }
static void put_hex(struct msg *m, u32 v, int digits)
{
	put(m, "0x");
	while (digits--) {
		u32 d = v >> (digits * 4) & 15;
		if (m->n < 639) m->w[m->n++] = (u16)(d < 10 ? '0' + d : 'a' + d - 10);
	}
}

static void show(u32 win_id, const char *title, struct msg *m, int repaint)
{
	u16 t[24];
	u32 i = 0;
	while (title[i] && i < 23) { t[i] = (u8)title[i]; i++; }
	t[i] = 0;
	m->w[m->n] = 0;
	stock_set_title(win_id, t, (u16)i, 0);
	stock_set_text(CTRL_TEXT, m->w, (u16)m->n, 0);
	if (repaint)
		stock_send_msg(win_id, MSG_FULL_PAINT, 0);	/* as Torch does after changing its screen */
}

static u32 crc32(const u8 *p, u32 n)
{
	u32 c = 0xffffffffu;
	int k;
	while (n--) {
		c ^= *p++;
		for (k = 0; k < 8; k++) c = c >> 1 ^ (0xedb88320u & -(c & 1));
	}
	return ~c;
}

static struct state *state_of(u32 win_id)
{
	struct state *s = stock_get_add_data(win_id);
	u32 a = (u32)s;
	if (a < 0x80000000u || a >= 0x84000000u || (a & 3)) return 0;
	if (s->magic != STATE_MAGIC || s->self != s) return 0;
	return s;
}

/* ---- the app list ---- */

static void scan(struct state *st)
{
	static const u16 pattern[] = u"E:\\APPS\\*.APP";
	u8 *fd = st->fd;
	u32 h, i;
	st->n = 0;
	for (i = 0; i < FIND_DATA_SIZE; i++) fd[i] = 0;
	h = fs_find_first(pattern, fd);
	if (!h) return;
	do {
		const u16 *name = (const u16 *)(fd + FIND_NAME);
		for (i = 0; i < NAME_LEN - 1 && name[i]; i++) st->names[st->n][i] = name[i];
		st->names[st->n][i] = 0;
		if (i) st->n++;
		for (i = 0; i < FIND_DATA_SIZE; i++) fd[i] = 0;
	} while (st->n < MAX_APPS && fs_find_next(h, fd) == 0);
	fs_find_close(h);
}

static u16 wlen(const u16 *s) { u16 n = 0; while (s[n]) n++; return n; }

/* fill the stock list control, the way the stock windows do: set max items, append each name through
 * the stock string helper (list type 3 + item style 6, as window 0x88633b90 uses them), set the current
 * item, focus the list so the arrow keys move its highlight */
static void fill_list(u32 win_id, struct state *st)
{
	static const u16 title[] = u"Apps";
	static const u16 none[] = u"No apps in E:\\APPS";
	u32 i;
	stock_set_title(win_id, title, SDK_WLEN(title), 0);
	list_set_max(CTRL_LIST, st->n ? st->n : 1, 0);
	if (!st->n)
		list_append_str(none, SDK_WLEN(none), 0, SK_L, SK_M, SK_R, CTRL_LIST, ITEM_STYLE_TEXT);
	for (i = 0; i < st->n; i++)
		list_append_str(st->names[i], wlen(st->names[i]), i, SK_L, SK_M, SK_R, CTRL_LIST, ITEM_STYLE_TEXT);
	list_set_cur(CTRL_LIST, 0);
	stock_set_active_ctrl(win_id, CTRL_LIST);
}

/* ---- loading and running one app ---- */

static int run_app(u32 win_id, const u16 *file, struct msg *m)
{
	u16 path[64];
	static const u16 dir[] = u"E:\\APPS\\";
	u32 h, size = 0, got = 0, start, end, i, k;
	u8 *buf;
	const struct sdk_app_header *hd;
	int (*entry)(const struct sdk_api *, u32, u32);
	int rc;

	for (i = 0; dir[i]; i++) path[i] = dir[i];
	for (k = 0; file[k] && i < 63; k++) path[i++] = file[k];
	path[i] = 0;
	h = fs_open(path, FS_OPEN_READ, 0, 0);
	if (!h) { put(m, "Can't open "); putw(m, path); return -1; }
	fs_size(h, &size);
	if (size < sizeof(struct sdk_app_header) || size > MAX_APP) {
		fs_close(h); put(m, "Bad size: "); put_hex(m, size, 8); return -1;
	}
	buf = k_alloc(size, 0x44444444u, "sdk loader", __LINE__);
	if (!buf) { fs_close(h); put(m, "Out of memory for "); put_hex(m, size, 8); return -1; }
	rc = (int)fs_read(h, buf, size, &got, 0);
	fs_close(h);
	if (rc || got != size) {
		put(m, "Read failed: rc "); put_hex(m, (u32)rc, 8); put(m, ", got "); put_hex(m, got, 8);
		k_free(buf); return -1;
	}
	hd = (const struct sdk_app_header *)buf;
	if (hd->magic != SDK_APP_MAGIC || hd->header_size != sizeof(*hd) ||
	    hd->code_size != size - sizeof(*hd) || (hd->entry & ~1u) >= hd->code_size || !(hd->entry & 1)) {
		put(m, "Not an SDK app (bad header)"); k_free(buf); return -1;
	}
	if (hd->api_version > SDK_API_VERSION) {
		put(m, "App needs a newer loader (API "); put_hex(m, hd->api_version, 4); put(m, ")");
		k_free(buf); return -1;
	}
	if (crc32(buf + sizeof(*hd), hd->code_size) != hd->crc32) {
		put(m, "The app is damaged (CRC mismatch)"); k_free(buf); return -1;
	}
	start = (u32)buf & ~31u;
	end = ((u32)buf + size + 31) & ~31u;
	dcache_clean(start, end - start);
	icache_inv_all();
	__asm__ volatile ("dsb\n\tisb" ::: "memory");
	entry = (int (*)(const struct sdk_api *, u32, u32))((u32)buf + sizeof(*hd) + hd->entry);
	rc = entry(&api, win_id, CTRL_TEXT);
	k_free(buf);
	if (rc) { put(m, "The app returned "); put_hex(m, (u32)rc, 8); return -1; }
	return 0;
}

/* ---- the windows ---- */

static const u32 app_window[13];	/* defined below; 13 words */

static u32 list_msg(u32 win_id, u32 msg_id, void *param)
{
	struct state *st = state_of(win_id);
	(void)param;
	if (msg_id == MSG_CANCEL_SOFTKEY || msg_id == MSG_CANCEL_KEY) {
		if (st) { st->magic = 0; k_free(st); }
		MMK_CloseWin(win_id);
		return 1;
	}
	if (msg_id == MSG_OPEN_WINDOW) {
		if (st) {
			scan(st);
			fill_list(win_id, st);
		}
		return 1;
	}
	if (st && (msg_id == MSG_LEFT_SOFTKEY || msg_id == MSG_MID_SOFTKEY || msg_id == MSG_MID_KEY)) {
		u32 i = list_get_cur(CTRL_LIST);	/* what the stock Settings list does on these */
		if (i < st->n) {
			st->sel = i;
			MMK_CreateWin(app_window, st);
		}
		return 1;
	}
	return 0;
}

static u32 app_msg(u32 win_id, u32 msg_id, void *param)
{
	struct state *st = state_of(win_id);
	(void)param;
	if (msg_id == MSG_CANCEL_SOFTKEY || msg_id == MSG_CANCEL_KEY) {
		MMK_CloseWin(win_id);		/* back to the list window; the state belongs to it */
		return 1;
	}
	if (msg_id == MSG_OPEN_WINDOW) {
		if (!st) {
			static const u16 e[] = u"State lookup failed.";
			stock_set_text(CTRL_TEXT, e, SDK_WLEN(e), 0);
		} else {
			st->text.n = 0;
			if (run_app(win_id, st->names[st->sel], &st->text))
				show(win_id, "Apps", &st->text, 0);
		}
		return 1;
	}
	return 0;
}

/* the list of apps: Torch's window id, one list control (type 3) */
static const u32 list_window[] = {
	0xf001, (u32)list_msg,
	0xf002, WIN_ID,
	0xf021, TXT_HELLO,
	0xf009, LIST_TYPE_TEXT, CTRL_LIST,
	0xf020, TXT_NONE, TXT_OPEN, TXT_BACK,
	0xf030,
};

/* one running app: the stock Help window's id with its own text control */
static const u32 app_window[] = {
	0xf001, (u32)app_msg,
	0xf002, APP_WIN_ID,
	0xf021, TXT_HELLO,
	0xf008, CTRL_TEXT,
	0xf020, TXT_NONE, TXT_NONE, TXT_BACK,
	0xf030,
};

/* the main-menu row's handler: first in the image, at the link address 0x88c00000 */
__attribute__((section(".entry"), used))
void menu_entry(void)
{
	struct state *st = k_alloc(sizeof(struct state), 0x44444444u, "sdk appmgr", __LINE__);
	u32 i;
	if (st) {
		u8 *p = (u8 *)st;
		for (i = 0; i < sizeof(*st); i++) p[i] = 0;
		st->magic = STATE_MAGIC;
		st->self = st;
	}
	MMK_CreateWin(list_window, st);
}
