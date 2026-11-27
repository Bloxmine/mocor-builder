/* App SDK loader / App manager v0.5.1 (milestone M3, API v2): lists and runs app packages from the memory card.
 *
 * Reached from a main-menu entry (the row's handler points at menu_entry, 0x88c00000).
 *   List window ("Apps", Torch's window id): a stock list control (type 3, item style 6) filled with
 *     every E:\APPS\*.APP and focused, so the arrow keys move the highlight natively. Left softkey,
 *     middle softkey or centre key (0xe001 / 0xe004 / 0xfa1b, as the stock Settings lists) load the
 *     highlighted app: read, header and CRC-32 checked, D-cache cleaned, I-cache invalidated.
 *   The app's header picks its window:
 *     API v0 -> text window (the stock Help window's id and text control): app_main(api, win, ctrl) is
 *       called when it opens and the code is freed straight after (the control copies its strings).
 *     API v1 -> canvas window (same id, no controls, so every key reaches the window): app_main
 *       registers an event handler and the code stays loaded. The loader forwards full paint (after
 *       clearing the client area), keys and its timer, and on close stops the timer, sends
 *       SDK_EV_CLOSE and frees the code.
 *   Back closes the app window; MOCOR's window stack shows the list again; Back on the list closes it.
 * Both windows get the same heap state block as add_data, fetched with 0x88565866 and validated (DRAM
 * range, alignment, magic, self pointer); the v1 API functions find it the same way, from the app
 * window's id, because this image has no writable globals. Big buffers live in that block.
 *
 * Messages (NOTES.md "App SDK"): 0xf020 timer (param -> u8 timer id), 0xf021 open, 0xf022 close
 * (stock handlers free their memory there), 0xf024 get focus, 0xf025 full paint, 0xfa00 | code key press
 * (0xfb.., 0xfc.., 0xfd.. other key events), 0xe001 / 0xe002 / 0xe004 softkeys (OK / cancel / middle).
 *
 * Stock functions (firmware of the Nokia 235 4G TA-1614; NOTES.md "App SDK"), Thumb unless noted:
 *   MMK_CreateWin(table, add) 0x885644e0   MMK_CloseWin(win) 0x880e75ae   get_add_data(win) 0x88565866
 *   set_active_ctrl(win, ctrl) 0x88a0af24  set_title(win, w, len, f) 0x88a0ddc4
 *   set_text(ctrl, w, len, upd) 0x880d8ca8  send_msg(win, msg, param) 0x88535864
 *   list: set_max(ctrl, max, dyn) 0x880df5dc  set_cur(ctrl, i) 0x880da9d4  get_cur(ctrl) 0x880dfa3e
 *         append_str(w, len, user, skl, [skm, skr, ctrl, style]) 0x8831c3c4
 *   drawing (LCD dev = {0, 0}): fill_rect(dev, rect by value, rgb565) 0x88569e84
 *         client_rect(&rect) 0x885715e0   draw_text(dev, rect, clip, &{w, len}, style, state, dir) 0x880e6382
 *   text_width(style, &{w, len}, state) -> u16 0x880e4e4a
 *   layer: to_layer_rect(&out, 0, dev, rect lo, rect hi) 0x88566dbe
 *          info(dev, &stride, &w, &h, &buf) 0x88566d78   format(dev) 0x8852311c (0/9 ARGB8888, else RGB565)
 *          mark_dirty(dev, rect lo, rect hi) 0x8804965c
 *   timers: win_timer(win, ms, is_period, 0, 0) -> id 0x8853c6a0   stop_timer(id) 0x8853c6de
 *   ms tick (kernel, reads 0x4023000c) 0x80d1dca0
 *   write(h, b, n, &done, 0) 0x8809e298  seek(h, -, s64 off, origin) 0x8809e32a
 *   SFS_CreateDirectory(path) 0x8809d95c  SFS_DeleteFile(path, 0) 0x8809da3e
 *   open(path, mode, 0, 0) 0x88a078ba  size(h, &n) 0x8809e3e4  read(h, b, n, &got, 0) 0x8809e242
 *   close(h) 0x88a07820   SFS_FindFirstFile(pat, &fd) 0x8809e3e8   SFS_FindNextFile(h, &fd) 0x8809e6e8
 *   SFS_FindClose(h) 0x8809e726   find data: 0x22c bytes, UTF-16 name at +0x1c
 *   alloc(size, 0x44444444, file, line) 0x81098b98   free(p) 0x81098eca   (kernel)
 *   D-cache clean range(addr, len) 0x8147ca10 (ARM)   I-cache invalidate all 0x8147c9e0 (ARM)
 */
#include "sdk.h"

#define MMK_CreateWin         ((u32 (*)(const u32 *table, void *add_data))0x885644e1)
#define MMK_CloseWin          ((u32 (*)(u32 win_id))0x880e75af)
#define stock_get_add_data    ((void *(*)(u32 win_id))0x88565867)
#define stock_set_active_ctrl ((u32 (*)(u32 win_id, u32 ctrl_id))0x88a0af25)
#define stock_set_title       ((u32 (*)(u32 win_id, const u16 *wstr, u16 len, u32 flush))0x88a0ddc5)
#define stock_set_text        ((u32 (*)(u32 ctrl_id, const u16 *wstr, u16 len, u32 update))0x880d8ca9)
#define stock_send_msg        ((u32 (*)(u32 win_id, u32 msg, void *param))0x88535865)
/* list control (stock Settings lists 0x880c3456 and the string helper's callers) */
#define list_set_max          ((u32 (*)(u32 ctrl_id, u32 max, u32 is_dynamic))0x880df5dd)
#define list_set_cur          ((u32 (*)(u32 ctrl_id, u32 index))0x880da9d5)
#define list_get_cur          ((u32 (*)(u32 ctrl_id))0x880dfa3f)
#define list_append_str       ((void (*)(const u16 *wstr, u32 len, u32 user_data, u32 sk_l, u32 sk_m, \
                                         u32 sk_r, u32 ctrl_id, u32 style))0x8831c3c5)
/* drawing */
struct mmi_string { const u16 *wstr; u16 len; };
#define stock_fill_rect       ((void (*)(const u32 *dev, struct sdk_rect r, u32 colour))0x88569e85)
#define stock_client_rect     ((void (*)(struct sdk_rect *r))0x885715e1)
#define stock_draw_text       ((void (*)(const u32 *dev, const struct sdk_rect *r, const struct sdk_rect *clip, \
                                         const struct mmi_string *s, const u32 *style, u32 state, s32 dir))0x880e6383)
#define stock_text_width      ((u32 (*)(const u32 *style, const struct mmi_string *s, u32 state))0x880e4e4b)
#define layer_rect            ((void (*)(struct sdk_rect *out, u32 mode, const u32 *dev, u32 lo, u32 hi))0x88566dbf)
#define layer_info            ((u32 (*)(const u32 *dev, u32 *stride, u32 *w, u32 *h, u32 *buf))0x88566d79)
#define layer_format          ((u32 (*)(const u32 *dev))0x8852311d)
#define layer_dirty           ((void (*)(const u32 *dev, u32 lo, u32 hi))0x8804965d)
#define k_ticks               ((u32 (*)(void))0x80d1dca1)
/* timers */
#define stock_win_timer       ((u32 (*)(u32 win_id, u32 ms, u32 is_period, u32 a, u32 b))0x8853c6a1)
#define stock_stop_timer      ((u32 (*)(u32 timer_id))0x8853c6df)
/* files, memory, caches */
#define fs_open               ((u32 (*)(const u16 *path, u32 mode, u32 a, u32 b))0x88a078bb)
#define fs_size               ((u32 (*)(u32 h, u32 *size))0x8809e3e5)
#define fs_read               ((u32 (*)(u32 h, void *buf, u32 n, u32 *got, void *overlapped))0x8809e243)
#define fs_close              ((u32 (*)(u32 h))0x88a07821)
#define fs_write              ((u32 (*)(u32 h, const void *buf, u32 n, u32 *done, void *overlapped))0x8809e299)
#define fs_seek               ((u32 (*)(u32 h, u32 unused, long long off, u32 origin))0x8809e32b)
#define fs_mkdir              ((u32 (*)(const u16 *path))0x8809d95d)
#define fs_delete             ((u32 (*)(const u16 *path, void *overlapped))0x8809da3f)
#define fs_find_first         ((u32 (*)(const u16 *pattern, void *find_data))0x8809e3e9)
#define fs_find_next          ((u32 (*)(u32 h, void *find_data))0x8809e6e9)
#define fs_find_close         ((u32 (*)(u32 h))0x8809e727)
#define k_alloc               ((void *(*)(u32 size, u32 tag, const char *file, u32 line))0x81098b99)
#define k_free                ((void (*)(void *p))0x81098ecb)
#define dcache_clean          ((void (*)(u32 addr, u32 len))0x8147ca10)	/* ARM state */
#define icache_inv_all        ((void (*)(void))0x8147c9e0)			/* ARM state */

#define MSG_TIMER          0xf020u
#define MSG_OPEN_WINDOW    0xf021u
#define MSG_CLOSE_WINDOW   0xf022u
#define MSG_FULL_PAINT     0xf025u
#define MSG_LEFT_SOFTKEY   0xe001u
#define MSG_CANCEL_SOFTKEY 0xe002u
#define MSG_MID_SOFTKEY    0xe004u
#define MSG_KEY_FIRST      0xfa00u	/* 0xfa.. press, 0xfb.. / 0xfc.. / 0xfd.. other key events */
#define MSG_KEY_END        0xfe00u
#define MSG_MID_KEY        0xfa1bu
#define MSG_CANCEL_KEY     0xfa17u
#define FS_OPEN_READ       0x31u	/* open existing | read */
#define FS_CREATE_WRITE    0x22u	/* create always | write */
#define FS_OPEN_WRITE      0x42u	/* open always | write */
#define FIND_DATA_SIZE     0x22c
#define FIND_NAME          0x1c
#define TEXT_STATE         0x3015u	/* state, dir and style layout copied from the stock caller 0x880ecb7a */
#define TEXT_DIR           (-1)

#define WIN_ID    0x00150022u
#define CTRL_TEXT 0x0008002eu	/* the stock Help window's text control */
#define APP_WIN_ID 0x0008000au	/* the stock Help window's id (table 0x883f7504) */
#define CTRL_LIST 0x00110177u	/* a stock type-3 list control id (window 0x88633b90) */
#define LIST_TYPE_TEXT 3u	/* f009 type used with item style 6 */
#define ITEM_STYLE_TEXT 6u
#define SK_L 0x40110001u		/* softkey arguments as the stock caller passes them */
#define SK_M 0x40000001u
#define SK_R 0x4000118fu
#define TXT_HELLO 0x40000813u
#define TXT_NONE  0x40000001u
#define TXT_BACK  0x40000012u
#define TXT_OPEN  0x40000cbcu	/* "Open" */
#define MAX_APP   (512u * 1024)
#define MAX_APPS  9
#define NAME_LEN  40
#define STATE_MAGIC 0x4d505041u		/* "APPM" */
#define HDR sizeof(struct sdk_app_header)

struct msg { u16 w[640]; u32 n; };

/* everything big lives here, in the heap block, so the UI task's stack only carries small frames */
struct state {
	u32 magic;
	struct state *self;
	u32 n, sel;
	u8 *app;			/* the loaded app (header + code), 0 when none */
	u32 app_size, app_api;
	sdk_handler fn;			/* v1: the app's event handler and its context */
	void *ctx;
	u32 timer_id, timer_ms;
	u32 app_open;			/* the app window exists */
	u32 list_closed;		/* the list window closed while the app window was open */
	u32 want_close, want_paint, in_paint;
	u32 files[SDK_MAX_FILES];	/* open files of the app (stock handles), 0 = free */
	u16 names[MAX_APPS][NAME_LEN];
	struct msg text;		/* error text */
	u8 fd[FIND_DATA_SIZE];
};

static const u32 lcd_dev[2] = { 0, 0 };

/* ---- text composed in the state block ---- */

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

static void state_free(struct state *st)
{
	st->magic = 0;
	k_free(st);
}

/* ---- the API table (v0 + v1); the v1 functions find the state from the app window's id ---- */

static void *api_alloc(u32 size) { return k_alloc(size, 0x44444444u, "sdk app", 0); }

static void api_set_handler(sdk_handler fn, void *ctx)
{
	struct state *st = state_of(APP_WIN_ID);
	u32 a = (u32)fn, code;
	if (!st || !st->app) return;
	code = (u32)st->app + HDR;
	if (!(a & 1) || (a & ~1u) < code || (a & ~1u) >= (u32)st->app + st->app_size) return;	/* not the app's code */
	st->fn = fn;
	st->ctx = ctx;
}

/* a full paint is sent once the app's event handler has returned (see after_event). Not
 * 0x88a0dd94: that one repaints only in one global mode (it did nothing on the phone). */
static void api_redraw(void)
{
	struct state *st = state_of(APP_WIN_ID);
	if (st && !st->in_paint) st->want_paint = 1;
}

static void api_client(struct sdk_rect *r) { if (r) stock_client_rect(r); }

static void api_fill(const struct sdk_rect *r, u16 colour) { if (r) stock_fill_rect(lcd_dev, *r, colour); }

static void api_text(const struct sdk_rect *r, const u16 *w, u32 len, u16 colour, u32 size)
{
	u32 style[16];				/* the stock style struct, zeroed: +0 font size, +4 colour, +8 align */
	struct mmi_string s;
	u32 i;
	if (!r || !w || !len) return;
	for (i = 0; i < 16; i++) style[i] = 0;
	style[0] = size < 8 ? 8 : size > 52 ? 52 : size;
	style[1] = colour;
	s.wstr = w;
	s.len = (u16)(len > 1000 ? 1000 : len);
	stock_draw_text(lcd_dev, r, r, &s, style, TEXT_STATE, TEXT_DIR);
}

static void timer_off(struct state *st)
{
	if (st->timer_id) stock_stop_timer(st->timer_id);
	st->timer_id = 0;
}

static int api_timer(u32 ms)
{
	struct state *st = state_of(APP_WIN_ID);
	if (!st || !st->fn) return -1;
	timer_off(st);
	st->timer_ms = 0;
	if (!ms) return 0;
	if (ms < 20) ms = 20;
	st->timer_ms = ms;
	/* one-shot, re-armed on each tick. If the window is still opening and MOCOR refuses, the first
	 * full paint arms it (see canvas_msg). */
	st->timer_id = stock_win_timer(APP_WIN_ID, ms, 0, 0, 0) & 0xff;
	return 0;
}

static void api_close(void)
{
	struct state *st = state_of(APP_WIN_ID);
	if (st) st->want_close = 1;
}

/* ---- v2 ---- */

static u32 api_ticks(void) { return k_ticks(); }

static u32 api_text_width(const u16 *w, u32 len, u32 size)
{
	u32 style[16];
	struct mmi_string s;
	u32 i;
	if (!w || !len) return 0;
	for (i = 0; i < 16; i++) style[i] = 0;
	style[0] = size < 8 ? 8 : size > 52 ? 52 : size;
	style[1] = 0xffff;
	s.wstr = w;
	s.len = (u16)(len > 1000 ? 1000 : len);
	return stock_text_width(style, &s, TEXT_STATE) & 0xffff;
}

static u32 lo_of(const struct sdk_rect *r) { return (u16)r->left | (u32)(u16)r->top << 16; }
static u32 hi_of(const struct sdk_rect *r) { return (u16)r->right | (u32)(u16)r->bottom << 16; }

/* write the pixels straight into the UI layer's buffer, as the stock fill does (0x88569e84), then mark
 * the rectangle dirty */
static void api_blit(int x, int y, int w, int h, const u16 *px, u32 key)
{
	struct sdk_rect r, lr;
	u32 stride = 0, lw = 0, lh = 0, buf = 0, fmt;
	int i, j, dx, dy;
	if (!px || w <= 0 || h <= 0 || w > 2048 || h > 2048) return;
	r.left = (short)x; r.top = (short)y; r.right = (short)(x + w - 1); r.bottom = (short)(y + h - 1);
	layer_rect(&lr, 0, lcd_dev, lo_of(&r), hi_of(&r));
	if (!layer_info(lcd_dev, &stride, &lw, &lh, &buf) || !buf || !stride) return;
	fmt = layer_format(lcd_dev);
	dx = lr.left - x;
	dy = lr.top - y;
	for (j = 0; j < h; j++) {
		int ly = y + dy + j;
		const u16 *row = px + j * w;
		if (ly < 0 || ly >= (int)lh) continue;
		for (i = 0; i < w; i++) {
			int lx = x + dx + i;
			u32 c = row[i];
			if (lx < 0 || lx >= (int)lw || c == key) continue;
			if (fmt == 0 || fmt == 9)
				((u32 *)buf)[ly * stride + lx] = 0xff000000u | (c >> 8 & 0xf8) << 16 | (c >> 3 & 0xfc) << 8 | (c << 3 & 0xf8);
			else
				((u16 *)buf)[ly * stride + lx] = (u16)c;
		}
	}
	if (lr.left < 0) lr.left = 0;
	if (lr.top < 0) lr.top = 0;
	if (lr.right >= (int)lw) lr.right = (short)(lw - 1);
	if (lr.bottom >= (int)lh) lr.bottom = (short)(lh - 1);
	if (lr.left <= lr.right && lr.top <= lr.bottom) layer_dirty(lcd_dev, lo_of(&lr), hi_of(&lr));
}

/* E:\APPS\<app>\ (+ name): the app's folder, named after its .APP file without the extension */
static int app_path(struct state *st, const char *name, u16 *out, u32 cap)
{
	static const u16 dir[] = u"E:\\APPS\\";
	const u16 *app = st->names[st->sel];
	u32 n = 0, i;
	for (i = 0; dir[i]; i++) out[n++] = dir[i];
	for (i = 0; app[i] && app[i] != '.' && n < cap - 34; i++) out[n++] = app[i];
	out[n++] = '\\';
	if (name) {
		for (i = 0; name[i]; i++) {
			char c = name[i];
			if (i >= 31 || !((c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z') || (c >= '0' && c <= '9') ||
			                 c == '_' || c == '-' || (c == '.' && i > 0)))
				return -1;
			out[n++] = (u8)c;
		}
		if (!i) return -1;
	}
	out[n] = 0;
	return 0;
}

static u32 *file_slot(struct state *st, int h) { return h >= 1 && h <= SDK_MAX_FILES && st->files[h - 1] ? &st->files[h - 1] : 0; }

static int api_file_open(const char *name, u32 mode)
{
	struct state *st = state_of(APP_WIN_ID);
	u16 path[96];
	u32 h, k;
	if (!st || !st->app || !name || mode < SDK_FILE_READ || mode > SDK_FILE_APPEND) return 0;
	for (k = 0; k < SDK_MAX_FILES && st->files[k]; k++) ;
	if (k == SDK_MAX_FILES) return 0;
	if (mode != SDK_FILE_READ) {
		app_path(st, 0, path, 96);
		fs_mkdir(path);			/* fails harmlessly when it exists */
	}
	if (app_path(st, name, path, 96)) return 0;
	h = fs_open(path, mode == SDK_FILE_READ ? FS_OPEN_READ : mode == SDK_FILE_WRITE ? FS_CREATE_WRITE : FS_OPEN_WRITE, 0, 0);
	if (!h) return 0;
	if (mode == SDK_FILE_APPEND) fs_seek(h, 0, 0, SDK_SEEK_END);
	st->files[k] = h;
	return (int)k + 1;
}

static int api_file_read(int h, void *buf, u32 n)
{
	struct state *st = state_of(APP_WIN_ID);
	u32 *f = st ? file_slot(st, h) : 0, got = 0;
	if (!f || !buf) return -1;
	if (fs_read(*f, buf, n, &got, 0)) return got ? (int)got : -1;
	return (int)got;
}

static int api_file_write(int h, const void *buf, u32 n)
{
	struct state *st = state_of(APP_WIN_ID);
	u32 *f = st ? file_slot(st, h) : 0, done = 0;
	if (!f || !buf) return -1;
	if (fs_write(*f, buf, n, &done, 0)) return -1;
	return (int)done;
}

static int api_file_seek(int h, s32 off, u32 origin)
{
	struct state *st = state_of(APP_WIN_ID);
	u32 *f = st ? file_slot(st, h) : 0;
	if (!f || origin > SDK_SEEK_END) return -1;
	return fs_seek(*f, 0, (long long)off, origin) ? -1 : 0;
}

static s32 api_file_size(int h)
{
	struct state *st = state_of(APP_WIN_ID);
	u32 *f = st ? file_slot(st, h) : 0, size = 0;
	if (!f) return -1;
	return fs_size(*f, &size) ? -1 : (s32)size;
}

static void api_file_close(int h)
{
	struct state *st = state_of(APP_WIN_ID);
	u32 *f = st ? file_slot(st, h) : 0;
	if (f) { fs_close(*f); *f = 0; }
}

static int api_file_delete(const char *name)
{
	struct state *st = state_of(APP_WIN_ID);
	u16 path[96];
	if (!st || !name || app_path(st, name, path, 96)) return -1;
	return fs_delete(path, 0) ? -1 : 0;
}

static const struct sdk_api api = {
	.version = SDK_API_VERSION,
	.size = sizeof(struct sdk_api),
	.set_title = stock_set_title,
	.set_text = stock_set_text,
	.alloc = api_alloc,
	.free = k_free,
	.set_handler = api_set_handler,
	.redraw = api_redraw,
	.client = api_client,
	.fill = api_fill,
	.text = api_text,
	.timer = api_timer,
	.close = api_close,
	.ticks = api_ticks,
	.text_width = api_text_width,
	.blit = api_blit,
	.file_open = api_file_open,
	.file_read = api_file_read,
	.file_write = api_file_write,
	.file_seek = api_file_seek,
	.file_size = api_file_size,
	.file_close = api_file_close,
	.file_delete = api_file_delete,
};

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

/* fill the stock list control the way the stock windows do, and focus it so the arrows move it */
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

/* ---- loading, running and ending one app ---- */

/* read and check E:\APPS\<file>; on success st->app holds it, ready to run */
static int load_app(struct state *st, const u16 *file)
{
	struct msg *m = &st->text;
	u16 path[64];
	static const u16 dir[] = u"E:\\APPS\\";
	u32 h, size = 0, got = 0, start, end, i, k;
	u8 *buf;
	const struct sdk_app_header *hd;
	int rc;

	for (i = 0; dir[i]; i++) path[i] = dir[i];
	for (k = 0; file[k] && i < 63; k++) path[i++] = file[k];
	path[i] = 0;
	h = fs_open(path, FS_OPEN_READ, 0, 0);
	if (!h) { put(m, "Can't open "); putw(m, path); return -1; }
	fs_size(h, &size);
	if (size < HDR || size > MAX_APP) {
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
	if (hd->magic != SDK_APP_MAGIC || hd->header_size != HDR ||
	    hd->code_size != size - HDR || (hd->entry & ~1u) >= hd->code_size || !(hd->entry & 1)) {
		put(m, "Not an SDK app (bad header)"); k_free(buf); return -1;
	}
	if (hd->api_version > SDK_API_VERSION) {
		put(m, "App needs a newer App manager (API "); put_hex(m, hd->api_version, 4); put(m, ")");
		k_free(buf); return -1;
	}
	if (crc32(buf + HDR, hd->code_size) != hd->crc32) {
		put(m, "The app is damaged (CRC mismatch)"); k_free(buf); return -1;
	}
	start = (u32)buf & ~31u;
	end = ((u32)buf + size + 31) & ~31u;
	dcache_clean(start, end - start);
	icache_inv_all();
	__asm__ volatile ("dsb\n\tisb" ::: "memory");
	st->app = buf;
	st->app_size = size;
	st->app_api = hd->api_version;
	return 0;
}

static int call_main(struct state *st, u32 win_id, u32 ctrl)
{
	const struct sdk_app_header *hd = (const struct sdk_app_header *)st->app;
	int (*entry)(const struct sdk_api *, u32, u32) =
		(int (*)(const struct sdk_api *, u32, u32))((u32)st->app + HDR + hd->entry);
	return entry(&api, win_id, ctrl);
}

/* stop the timer, tell the app, free its code; safe to call more than once */
static void end_app(struct state *st)
{
	sdk_handler fn = st->fn;
	u32 k;
	timer_off(st);
	st->timer_ms = 0;
	st->fn = 0;
	if (fn) fn(st->ctx, SDK_EV_CLOSE, 0);
	st->ctx = 0;
	for (k = 0; k < SDK_MAX_FILES; k++)
		if (st->files[k]) { fs_close(st->files[k]); st->files[k] = 0; }
	if (st->app) { k_free(st->app); st->app = 0; }
}

/* the app window is going away (Back, or MOCOR closing it): end the app, free the state if the list
 * window has already gone */
static void app_gone(struct state *st)
{
	end_app(st);
	st->app_open = 0;
	if (st->list_closed) state_free(st);
}

/* after every call into a v1 app: honour api->close(), then api->redraw() - by sending the window
 * a full paint, as Torch does after changing its screen (and App manager v0.2 did, on hardware) */
static void after_event(struct state *st, u32 win_id)
{
	if (st->want_close) {
		st->want_close = st->want_paint = 0;
		app_gone(st);
		MMK_CloseWin(win_id);
		return;
	}
	if (st->want_paint && !st->in_paint) {
		st->want_paint = 0;
		stock_send_msg(win_id, MSG_FULL_PAINT, 0);
	}
}

/* ---- the windows ---- */

static const u32 text_window[13];	/* defined below */
static const u32 canvas_window[9];

static u32 list_msg(u32 win_id, u32 msg_id, void *param)
{
	struct state *st = state_of(win_id);
	(void)param;
	if (msg_id == MSG_CANCEL_SOFTKEY || msg_id == MSG_CANCEL_KEY) {
		if (st) state_free(st);
		MMK_CloseWin(win_id);
		return 1;
	}
	if (msg_id == MSG_CLOSE_WINDOW) {	/* e.g. the red key: everything closes */
		if (st) {
			if (st->app_open) st->list_closed = 1;	/* the app window frees it */
			else state_free(st);
		}
		return 1;
	}
	if (msg_id == MSG_OPEN_WINDOW) {
		if (st) {
			scan(st);
			fill_list(win_id, st);
		}
		return 1;
	}
	if (st && !st->app_open && (msg_id == MSG_LEFT_SOFTKEY || msg_id == MSG_MID_SOFTKEY || msg_id == MSG_MID_KEY)) {
		u32 i = list_get_cur(CTRL_LIST);	/* what the stock Settings list does on these */
		if (i < st->n) {
			st->sel = i;
			st->text.n = 0;
			st->fn = 0;
			st->want_close = st->want_paint = st->in_paint = 0;
			st->app_open = 1;
			if (load_app(st, st->names[i]) == 0 && st->app_api >= 1)
				MMK_CreateWin(canvas_window, st);
			else
				MMK_CreateWin(text_window, st);	/* a v0 app, or the load error */
		}
		return 1;
	}
	return 0;
}

/* v0 apps and load errors */
static u32 text_msg(u32 win_id, u32 msg_id, void *param)
{
	struct state *st = state_of(win_id);
	(void)param;
	if (msg_id == MSG_CANCEL_SOFTKEY || msg_id == MSG_CANCEL_KEY) {
		if (st) app_gone(st);
		MMK_CloseWin(win_id);
		return 1;
	}
	if (msg_id == MSG_CLOSE_WINDOW) {
		if (st) app_gone(st);
		return 1;
	}
	if (msg_id == MSG_OPEN_WINDOW) {
		if (!st) {
			static const u16 e[] = u"State lookup failed.";
			stock_set_text(CTRL_TEXT, e, SDK_WLEN(e), 0);
		} else {
			if (st->app) {
				int rc = call_main(st, win_id, CTRL_TEXT);
				k_free(st->app);
				st->app = 0;
				if (rc) { put(&st->text, "The app returned "); put_hex(&st->text, (u32)rc, 8); }
			}
			if (st->text.n) {
				static const u16 t[] = u"Apps";
				st->text.w[st->text.n] = 0;
				stock_set_title(win_id, t, SDK_WLEN(t), 0);
				stock_set_text(CTRL_TEXT, st->text.w, (u16)st->text.n, 0);
			}
		}
		return 1;
	}
	return 0;
}

/* v1 apps: everything is forwarded to the app's handler */
static u32 canvas_msg(u32 win_id, u32 msg_id, void *param)
{
	struct state *st = state_of(win_id);
	u32 r = 0;
	if (!st) return 0;
	if (msg_id == MSG_CANCEL_SOFTKEY || msg_id == MSG_CANCEL_KEY) {
		app_gone(st);
		MMK_CloseWin(win_id);
		return 1;
	}
	if (msg_id == MSG_CLOSE_WINDOW) {
		app_gone(st);
		return 1;
	}
	if (msg_id == MSG_OPEN_WINDOW) {
		int rc = call_main(st, win_id, 0);
		if (rc || !st->fn) {
			if (rc) { put(&st->text, "The app returned "); put_hex(&st->text, (u32)rc, 8); }
			else put(&st->text, "The app registered no event handler.");
			end_app(st);
		}
		after_event(st, win_id);
		return 1;
	}
	if (msg_id == MSG_FULL_PAINT) {
		struct sdk_rect c;
		stock_client_rect(&c);
		stock_fill_rect(lcd_dev, c, 0);
		if (st->fn && st->timer_ms && !st->timer_id)
			st->timer_id = stock_win_timer(win_id, st->timer_ms, 0, 0, 0) & 0xff;
		if (st->fn) {
			st->in_paint = 1;
			st->want_paint = 0;
			st->fn(st->ctx, SDK_EV_PAINT, 0);
			st->in_paint = 0;
			after_event(st, win_id);
		} else if (st->text.n) {
			api_text(&c, st->text.w, st->text.n, 0xffff, 16);
		}
		return 1;
	}
	if (!st->fn) return 0;
	if (msg_id == MSG_TIMER) {
		if (!param || !st->timer_id || *(const u8 *)param != st->timer_id) return 0;
		st->timer_id = 0;			/* one-shot: it is gone now */
		if (st->timer_ms) st->timer_id = stock_win_timer(win_id, st->timer_ms, 0, 0, 0) & 0xff;
		st->fn(st->ctx, SDK_EV_TIMER, 0);
		after_event(st, win_id);
		return 1;
	}
	if ((msg_id >= MSG_KEY_FIRST && msg_id < MSG_KEY_END) || msg_id == MSG_LEFT_SOFTKEY || msg_id == MSG_MID_SOFTKEY) {
		u32 k = msg_id == MSG_LEFT_SOFTKEY ? 0xfa00u | SDK_KEY_OK :
		        msg_id == MSG_MID_SOFTKEY ? 0xfa00u | SDK_KEY_CENTRE : msg_id;
		r = (u32)st->fn(st->ctx, SDK_EV_KEY, msg_id << 16 | (((k >> 8) - 0xfau) & 0xff) << 8 | (k & 0xff));
		after_event(st, win_id);
		return r ? 1 : 0;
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

/* a v0 app (or a load error): the stock Help window's id with its own text control */
static const u32 text_window[] = {
	0xf001, (u32)text_msg,
	0xf002, APP_WIN_ID,
	0xf021, TXT_HELLO,
	0xf008, CTRL_TEXT,
	0xf020, TXT_NONE, TXT_NONE, TXT_BACK,
	0xf030,
};

/* a v1/v2 app: same id, no controls - keys reach the handler, the app draws. No title either: on the
 * phone the title bar is drawn over the top ~24 px of the client rect after the app paints (DEMO's first
 * line and Catch's score bar were hidden), so the app gets the whole client rect and draws its own
 * header. set_title finds no title control and does nothing (0x88a0ddc4 checks for it). */
static const u32 canvas_window[] = {
	0xf001, (u32)canvas_msg,
	0xf002, APP_WIN_ID,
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
