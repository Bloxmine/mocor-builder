/* App SDK loader / App manager v0.8 (milestone M3, API v4): lists and runs app packages from the memory card.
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
 * Launchers (v0.8): eight Thumb entry points at 0x88c00100 + 4 * k. A main-menu row pointed at launcher
 * k (tools/build_mmi_mods.py, Theme Studio's Mods tab) opens the app named in launchers.h directly,
 * without the list; an unnamed launcher opens the App manager.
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
 *   network (NOTES.md "Network"; the template is the Puffin browser's [socket] layer):
 *     link settings: default index(sim, 0) 0x880a9e3c  count(sim) 0x880a9ba2  get(sim, idx) 0x880a3d88
 *     MMIAPIPDP_Active(&info) 0x880a2ae6   MMIAPIPDP_Deactive(app id) 0x880a2d76
 *     sci_sock: socket(fam, type, 0, netid) 0x88097972  setsockopt(so, opt, arg) 0x88097a28
 *       connect(so, addr, len) 0x880979fe  send 0x88097a82  recv 0x88097a62  sendto 0x88097a86
 *       recvfrom 0x88097a6e  errno(so) 0x88097a9e  close(so) 0x88097a9a   SO_NBIO = 0x1014
 *   mbedtls 2.24 (NOTES.md "TLS"; sequence and context sizes from Puffin's setup at 0x889b9f44):
 *     ssl_init 0x882d83dc  ssl_setup 0x882d83e4  ssl_free 0x882d97ba  set_hostname 0x882d88c0
 *     set_bio 0x882d86ae  handshake 0x882d8fd4  read 0x884f58c2  write 0x884f5eb8
 *     config_init 0x882d989a  config_defaults 0x882d98a0  config_free 0x882d99a8  conf_authmode 0x882d868e
 *     conf_rng 0x882d86a2  entropy_init 0x882d59ae  entropy_free 0x882d59e6  entropy_add_source 0x882d5950
 *     entropy_func 0x882d5b74  ctr_drbg_init 0x88090414  ctr_drbg_free 0x88090434  ctr_drbg_seed 0x88090746
 *     ctr_drbg_random 0x88090898   sizes: ssl 0x118, config 0xbc, ctr_drbg 0x144, entropy 0x278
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
/* network */
#define link_default          ((u32 (*)(u32 sim, u32 zero))0x880a9e3d)
#define link_count            ((u32 (*)(u32 sim))0x880a9ba3)
#define link_get              ((const u8 *(*)(u32 sim, u32 index))0x880a3d89)
#define pdp_active            ((u32 (*)(const u32 *info))0x880a2ae7)
#define pdp_deactive          ((u32 (*)(u32 app_id))0x880a2d77)
#define so_socket             ((s32 (*)(u32 family, u32 type, u32 proto, u32 netid))0x88097973)
#define so_setopt             ((s32 (*)(s32 so, u32 name, void *arg))0x88097a29)
#define so_connect            ((s32 (*)(s32 so, const void *addr, u32 len))0x880979ff)
#define so_send               ((s32 (*)(s32 so, const void *buf, u32 len, u32 flags))0x88097a83)
#define so_recv               ((s32 (*)(s32 so, void *buf, u32 len, u32 flags))0x88097a63)
#define so_sendto             ((s32 (*)(s32 so, const void *buf, u32 len, u32 flags, const void *to))0x88097a87)
#define so_recvfrom           ((s32 (*)(s32 so, void *buf, u32 len, u32 flags, void *from))0x88097a6f)
#define so_errno              ((s32 (*)(s32 so))0x88097a9f)
#define so_close              ((s32 (*)(s32 so))0x88097a9b)
/* mbedtls */
#define tls_ssl_init          ((void (*)(void *ssl))0x882d83dd)
#define tls_ssl_setup         ((int (*)(void *ssl, const void *conf))0x882d83e5)
#define tls_ssl_free          ((void (*)(void *ssl))0x882d97bb)
#define tls_set_hostname      ((int (*)(void *ssl, const char *host))0x882d88c1)
#define tls_set_bio           ((void (*)(void *ssl, void *p, void *f_send, void *f_recv, void *f_recv_timeout))0x882d86af)
#define tls_ssl_handshake     ((int (*)(void *ssl))0x882d8fd5)
#define tls_ssl_read          ((int (*)(void *ssl, void *buf, u32 len))0x884f58c3)
#define tls_ssl_write         ((int (*)(void *ssl, const void *buf, u32 len))0x884f5eb9)
#define tls_config_init       ((void (*)(void *conf))0x882d989b)
#define tls_config_defaults   ((int (*)(void *conf, int endpoint, int transport, int preset))0x882d98a1)
#define tls_config_free       ((void (*)(void *conf))0x882d99a9)
#define tls_conf_authmode     ((void (*)(void *conf, int mode))0x882d868f)
#define tls_conf_rng          ((void (*)(void *conf, void *f_rng, void *p_rng))0x882d86a3)
#define tls_entropy_init      ((void (*)(void *ctx))0x882d59af)
#define tls_entropy_free      ((void (*)(void *ctx))0x882d59e7)
#define tls_entropy_add_source ((int (*)(void *ctx, void *f_source, void *p, u32 threshold, int strong))0x882d5951)
#define TLS_ENTROPY_FUNC      ((void *)0x882d5b75)
#define tls_drbg_init         ((void (*)(void *ctx))0x88090415)
#define tls_drbg_free         ((void (*)(void *ctx))0x88090435)
#define tls_drbg_seed         ((int (*)(void *ctx, void *f_entropy, void *p_entropy, const void *custom, u32 len))0x88090747)
#define TLS_DRBG_RANDOM       ((void *)0x88090899)
#define TLS_SSL_SIZE          0x200	/* real sizes 0x118 / 0xbc / 0x144 / 0x278, rounded up */
#define TLS_CONF_SIZE         0x100
#define TLS_DRBG_SIZE         0x200
#define TLS_ENTROPY_SIZE      0x300
#define TLS_ERR_WANT_READ     (-0x6900)
#define TLS_ERR_WANT_WRITE    (-0x6880)
#define TLS_ERR_CLOSE_NOTIFY  (-0x7880)
#define NET_ERR_SEND_FAILED   (-0x004e)
#define NET_ERR_RECV_FAILED   (-0x004c)
#define SO_NBIO               0x1014u
#define AF_INET               2u
#define PDP_APP_ID            0x5344u	/* our id with the PDP manager (it keeps ids in a list, compared) */
#define PDP_ACTIVE_CNF        2u	/* callback message ids, as Puffin's callback handles them */
#define PDP_DEACTIVE_CNF      4u
#define PDP_DEACTIVE_IND      5u
#define E_WOULDBLOCK          35
#define E_INPROGRESS          36
#define E_ALREADY             37
#define E_ISCONN              56
#define SOCK_FREE             (-1)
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
	u32 net, net_id;		/* SDK_NET_*, the netId from the PDP manager */
	s32 socks[SDK_MAX_SOCKS];	/* sci_sock descriptors, SOCK_FREE = free. Descriptors are pointers
					 * (0x81xxxxxx: negative as s32) - only -1 means "none" */
	u8 sock_addr[SDK_MAX_SOCKS][16];	/* where each TCP socket connects (for sock_status) */
	struct { u8 used, sock; void *ssl, *conf; } tls[SDK_MAX_TLS];
	void *drbg, *entropy;		/* the app's random generator, seeded on the first tls_open */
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

/* ---- v3: network ---- */

static void net_event(struct state *st, u32 state);

/* MMIAPIPDP callback (called on the UI task): cnf +0x4 netId, +0xc message, +0x14 result (0 = ok) */
static void pdp_cb(const u32 *cnf)
{
	struct state *st = state_of(APP_WIN_ID);
	if (!cnf || !st || !st->app || st->net == SDK_NET_OFF) return;
	if (cnf[3] == PDP_ACTIVE_CNF) {
		if (cnf[5] == 0) { st->net_id = cnf[1]; net_event(st, SDK_NET_UP); }
		else net_event(st, SDK_NET_FAILED);
	} else if (cnf[3] == PDP_DEACTIVE_CNF || cnf[3] == PDP_DEACTIVE_IND) {
		net_event(st, SDK_NET_OFF);
	}
}

static int api_net_start(void)
{
	struct state *st = state_of(APP_WIN_ID);
	u32 info[32], sim, idx, i;
	const u8 *ls;
	if (!st || !st->app) return -1;
	if (st->net == SDK_NET_UP || st->net == SDK_NET_STARTING) return 0;
	for (sim = 0; sim < 2; sim++) {
		idx = link_default(sim, 0);
		if (idx >= link_count(sim)) continue;
		ls = link_get(sim, idx & 0xff);
		if (!ls) continue;
		for (i = 0; i < 32; i++) info[i] = 0;	/* layout as Puffin and the stock callers fill it */
		info[0] = PDP_APP_ID;
		info[1] = (u32)(ls + 0xd7);		/* APN */
		info[2] = (u32)(ls + 0x97);		/* user */
		info[3] = (u32)(ls + 0xb7);		/* password */
		info[4] = sim;
		info[7] = *(const u32 *)(ls + 4);	/* auth type */
		info[0x54 / 4] = 3;
		info[0x5c / 4] = (u32)pdp_cb;
		info[0x60 / 4] = 0;			/* cellular */
		info[0x64 / 4] = 2;
		info[0x68 / 4] = *(const u32 *)(ls + 0x174);	/* IP type */
		st->net = SDK_NET_STARTING;
		if (pdp_active(info)) return 0;
		st->net = SDK_NET_OFF;
	}
	return -1;
}

static int api_net_state(void)
{
	struct state *st = state_of(APP_WIN_ID);
	return st ? (int)st->net : SDK_NET_OFF;
}

static void tls_drop_sock(struct state *st, int h);

static void socks_close_all(struct state *st)
{
	u32 k;
	for (k = 0; k < SDK_MAX_SOCKS; k++)
		if (st->socks[k] != SOCK_FREE) { tls_drop_sock(st, (int)k + 1); so_close(st->socks[k]); st->socks[k] = SOCK_FREE; }
}

static void net_down(struct state *st)
{
	socks_close_all(st);
	if (st->net != SDK_NET_OFF) {
		st->net = SDK_NET_OFF;
		pdp_deactive(PDP_APP_ID);
	}
}

static void api_net_stop(void)
{
	struct state *st = state_of(APP_WIN_ID);
	if (st) net_down(st);
}

static s32 *sock_of(struct state *st, int h) { return h >= 1 && h <= SDK_MAX_SOCKS && st->socks[h - 1] != SOCK_FREE ? &st->socks[h - 1] : 0; }

/* the stock errno, negated; would-block and in-progress both become SDK_EAGAIN */
static int sock_err(s32 so)
{
	s32 e = so_errno(so);
	if (e == E_WOULDBLOCK || e == E_INPROGRESS || e == 0) return SDK_EAGAIN;
	return -(int)e;
}

static void sockaddr_in(u8 *sa, u32 ip, u32 port)	/* BSD sockaddr_in: family, port (BE), address (BE) */
{
	u32 i;
	for (i = 0; i < 16; i++) sa[i] = 0;
	sa[0] = AF_INET; sa[1] = 0;
	sa[2] = (u8)(port >> 8); sa[3] = (u8)port;
	sa[4] = (u8)(ip >> 24); sa[5] = (u8)(ip >> 16); sa[6] = (u8)(ip >> 8); sa[7] = (u8)ip;
}

static int api_sock_open(u32 type)
{
	struct state *st = state_of(APP_WIN_ID);
	s32 so;
	u32 k;
	if (!st || (type != SDK_SOCK_TCP && type != SDK_SOCK_UDP)) return -1;
	if (st->net != SDK_NET_UP) return -2;
	for (k = 0; k < SDK_MAX_SOCKS && st->socks[k] != SOCK_FREE; k++) ;
	if (k == SDK_MAX_SOCKS) return -3;
	so = so_socket(AF_INET, type, 0, st->net_id);
	if (so == SOCK_FREE) return -4;
	so_setopt(so, SO_NBIO, 0);		/* never block the UI task */
	st->socks[k] = so;
	return (int)k + 1;
}

static int api_sock_connect(int h, u32 ip, u32 port)
{
	struct state *st = state_of(APP_WIN_ID);
	s32 *so = st ? sock_of(st, h) : 0;
	int e;
	if (!so) return -1;
	sockaddr_in(st->sock_addr[h - 1], ip, port);
	if (so_connect(*so, st->sock_addr[h - 1], 16) == 0) return 0;
	e = sock_err(*so);
	return e == SDK_EAGAIN || e == -E_ALREADY ? 0 : e;
}

/* asking again: connect on a connecting socket says "already"/"in progress", on a connected one
 * "is connected" (or succeeds) */
static int api_sock_status(int h)
{
	struct state *st = state_of(APP_WIN_ID);
	s32 *so = st ? sock_of(st, h) : 0;
	s32 e;
	if (!so) return -1;
	if (so_connect(*so, st->sock_addr[h - 1], 16) == 0) return 1;
	e = so_errno(*so);
	if (e == E_ISCONN) return 1;
	if (e == E_ALREADY || e == E_INPROGRESS || e == E_WOULDBLOCK || e == 0) return 0;
	return -(int)e;
}

static int api_sock_send(int h, const void *buf, u32 n)
{
	struct state *st = state_of(APP_WIN_ID);
	s32 *so = st ? sock_of(st, h) : 0, r;
	if (!so || !buf) return -1;
	r = so_send(*so, buf, n, 0);
	return r >= 0 ? (int)r : sock_err(*so);
}

static int api_sock_recv(int h, void *buf, u32 n)
{
	struct state *st = state_of(APP_WIN_ID);
	s32 *so = st ? sock_of(st, h) : 0, r;
	if (!so || !buf) return -1;
	r = so_recv(*so, buf, n, 0);
	return r >= 0 ? (int)r : sock_err(*so);
}

static int api_sock_sendto(int h, const void *buf, u32 n, u32 ip, u32 port)
{
	struct state *st = state_of(APP_WIN_ID);
	s32 *so = st ? sock_of(st, h) : 0, r;
	u8 sa[0x24];
	u32 i;
	if (!so || !buf) return -1;
	for (i = 16; i < sizeof(sa); i++) sa[i] = 0;
	sockaddr_in(sa, ip, port);
	r = so_sendto(*so, buf, n, 0, sa);
	return r >= 0 ? (int)r : sock_err(*so);
}

static int api_sock_recvfrom(int h, void *buf, u32 n, u32 *ip, u32 *port)
{
	struct state *st = state_of(APP_WIN_ID);
	s32 *so = st ? sock_of(st, h) : 0, r;
	u8 sa[0x24];
	u32 i;
	if (!so || !buf) return -1;
	for (i = 0; i < sizeof(sa); i++) sa[i] = 0;
	r = so_recvfrom(*so, buf, n, 0, sa);
	if (r < 0) return sock_err(*so);
	if (ip) *ip = (u32)sa[4] << 24 | (u32)sa[5] << 16 | (u32)sa[6] << 8 | sa[7];
	if (port) *port = (u32)sa[2] << 8 | sa[3];
	return (int)r;
}

static void api_sock_close(int h)
{
	struct state *st = state_of(APP_WIN_ID);
	s32 *so = st ? sock_of(st, h) : 0;
	if (so) { tls_drop_sock(st, h); so_close(*so); *so = SOCK_FREE; }
}

/* ---- v4: TLS ---- */

/* entropy for mbedtls: how many loop turns fit before the ms counter moves (interrupts, caches and the
 * bus make that jitter), mixed with the CPU's generic timer if it runs. Not a hardware RNG - see NOTES. */
static int tls_entropy_source(void *data, unsigned char *out, u32 len, u32 *olen)
{
	u32 i, t, n, lo, hi, acc = (u32)data ^ (u32)&i;
	if (len > 32) len = 32;
	for (i = 0; i < len; i++) {
		t = k_ticks();
		n = 0;
		while (k_ticks() == t && n < 4000000u) n++;
		__asm__ volatile ("mrrc p15, 0, %0, %1, c14" : "=r"(lo), "=r"(hi));	/* CNTPCT */
		acc = (acc ^ n ^ t << 11 ^ lo ^ hi << 3) * 2654435761u;
		acc ^= acc >> 15;
		out[i] = (u8)(acc ^ acc >> 8 ^ acc >> 24);
	}
	*olen = len;
	return 0;
}

/* BIO callbacks: p = the socket slot */
static int tls_bio_send(void *p, const unsigned char *buf, u32 len)
{
	s32 so = *(s32 *)p, r, e;
	if (so == SOCK_FREE) return NET_ERR_SEND_FAILED;
	r = so_send(so, buf, len, 0);
	if (r >= 0) return (int)r;
	e = so_errno(so);
	return e == E_WOULDBLOCK || e == E_INPROGRESS ? TLS_ERR_WANT_WRITE : NET_ERR_SEND_FAILED;
}

static int tls_bio_recv(void *p, unsigned char *buf, u32 len)
{
	s32 so = *(s32 *)p, r, e;
	if (so == SOCK_FREE) return NET_ERR_RECV_FAILED;
	r = so_recv(so, buf, len, 0);
	if (r >= 0) return (int)r;
	e = so_errno(so);
	return e == E_WOULDBLOCK || e == E_INPROGRESS ? TLS_ERR_WANT_READ : NET_ERR_RECV_FAILED;
}

static void *zalloc(u32 n)
{
	u8 *p = k_alloc(n, 0x44444444u, "sdk tls", __LINE__);
	u32 i;
	if (p) for (i = 0; i < n; i++) p[i] = 0;
	return p;
}

static void tls_free_slot(struct state *st, u32 k)
{
	if (!st->tls[k].used) return;
	if (st->tls[k].ssl) { tls_ssl_free(st->tls[k].ssl); k_free(st->tls[k].ssl); }
	if (st->tls[k].conf) { tls_config_free(st->tls[k].conf); k_free(st->tls[k].conf); }
	st->tls[k].ssl = st->tls[k].conf = 0;
	st->tls[k].used = 0;
}

/* a socket is closing: free the TLS that runs over it (so a later socket in the same slot can't be
 * mistaken for it) */
static void tls_drop_sock(struct state *st, int h)
{
	u32 k;
	for (k = 0; k < SDK_MAX_TLS; k++)
		if (st->tls[k].used && st->tls[k].sock == h) tls_free_slot(st, k);
}

static void tls_end_all(struct state *st)
{
	u32 k;
	for (k = 0; k < SDK_MAX_TLS; k++) tls_free_slot(st, k);
	if (st->drbg) { tls_drbg_free(st->drbg); k_free(st->drbg); st->drbg = 0; }
	if (st->entropy) { tls_entropy_free(st->entropy); k_free(st->entropy); st->entropy = 0; }
}

/* the random generator, once per app run */
static int tls_rng(struct state *st)
{
	static const char pers[] = "nokia235 sdk tls";
	int r;
	if (st->drbg) return 0;
	st->entropy = zalloc(TLS_ENTROPY_SIZE);
	st->drbg = zalloc(TLS_DRBG_SIZE);
	if (!st->entropy || !st->drbg) goto fail;
	tls_entropy_init(st->entropy);
	r = tls_entropy_add_source(st->entropy, (void *)tls_entropy_source, st, 32, 1);
	if (r) goto fail_r;
	tls_drbg_init(st->drbg);
	r = tls_drbg_seed(st->drbg, TLS_ENTROPY_FUNC, st->entropy, pers, sizeof(pers) - 1);
	if (r) goto fail_r;
	return 0;
fail:
	r = -1;
fail_r:
	if (st->drbg) { tls_drbg_free(st->drbg); k_free(st->drbg); st->drbg = 0; }
	if (st->entropy) { tls_entropy_free(st->entropy); k_free(st->entropy); st->entropy = 0; }
	return r;
}

static int api_tls_open(int sock, const char *host, u32 flags)
{
	struct state *st = state_of(APP_WIN_ID);
	s32 *so = st ? sock_of(st, sock) : 0;
	u32 k;
	int r;
	if (!so || flags != SDK_TLS_NO_VERIFY) return -1;
	for (k = 0; k < SDK_MAX_TLS && st->tls[k].used; k++) ;
	if (k == SDK_MAX_TLS) return -3;
	r = tls_rng(st);
	if (r) return r < 0 ? r : -2;
	st->tls[k].used = 1;
	st->tls[k].sock = (u8)sock;
	st->tls[k].ssl = zalloc(TLS_SSL_SIZE);
	st->tls[k].conf = zalloc(TLS_CONF_SIZE);
	if (!st->tls[k].ssl || !st->tls[k].conf) { tls_free_slot(st, k); return -4; }
	tls_ssl_init(st->tls[k].ssl);
	tls_config_init(st->tls[k].conf);
	r = tls_config_defaults(st->tls[k].conf, 0, 0, 0);	/* client, stream, default preset */
	if (r) { tls_free_slot(st, k); return r; }
	tls_conf_authmode(st->tls[k].conf, 0);			/* MBEDTLS_SSL_VERIFY_NONE (for now) */
	tls_conf_rng(st->tls[k].conf, TLS_DRBG_RANDOM, st->drbg);
	r = tls_ssl_setup(st->tls[k].ssl, st->tls[k].conf);
	if (r) { tls_free_slot(st, k); return r; }
	if (host && host[0]) {
		r = tls_set_hostname(st->tls[k].ssl, host);	/* SNI */
		if (r) { tls_free_slot(st, k); return r; }
	}
	tls_set_bio(st->tls[k].ssl, so, (void *)tls_bio_send, (void *)tls_bio_recv, 0);
	return (int)k + 1;
}

static void *tls_of(struct state *st, int t)
{
	if (t < 1 || t > SDK_MAX_TLS || !st->tls[t - 1].used) return 0;
	if (!sock_of(st, st->tls[t - 1].sock)) return 0;		/* its socket is gone */
	return st->tls[t - 1].ssl;
}

static int tls_result(int r)
{
	return r == TLS_ERR_WANT_READ || r == TLS_ERR_WANT_WRITE ? SDK_EAGAIN : r;
}

static int api_tls_handshake(int t)
{
	struct state *st = state_of(APP_WIN_ID);
	void *ssl = st ? tls_of(st, t) : 0;
	int r;
	if (!ssl) return -1;
	r = tls_ssl_handshake(ssl);
	if (r == 0) return 1;
	return tls_result(r) == SDK_EAGAIN ? 0 : r;
}

static int api_tls_send(int t, const void *buf, u32 n)
{
	struct state *st = state_of(APP_WIN_ID);
	void *ssl = st ? tls_of(st, t) : 0;
	if (!ssl || !buf) return -1;
	return tls_result(tls_ssl_write(ssl, buf, n));
}

static int api_tls_recv(int t, void *buf, u32 n)
{
	struct state *st = state_of(APP_WIN_ID);
	void *ssl = st ? tls_of(st, t) : 0;
	int r;
	if (!ssl || !buf) return -1;
	r = tls_ssl_read(ssl, buf, n);
	if (r == TLS_ERR_CLOSE_NOTIFY) return 0;
	return tls_result(r);
}

static void api_tls_close(int t)
{
	struct state *st = state_of(APP_WIN_ID);
	if (st && t >= 1 && t <= SDK_MAX_TLS) tls_free_slot(st, (u32)t - 1);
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
	.net_start = api_net_start,
	.net_state = api_net_state,
	.net_stop = api_net_stop,
	.sock_open = api_sock_open,
	.sock_connect = api_sock_connect,
	.sock_status = api_sock_status,
	.sock_send = api_sock_send,
	.sock_recv = api_sock_recv,
	.sock_sendto = api_sock_sendto,
	.sock_recvfrom = api_sock_recvfrom,
	.sock_close = api_sock_close,
	.tls_open = api_tls_open,
	.tls_handshake = api_tls_handshake,
	.tls_send = api_tls_send,
	.tls_recv = api_tls_recv,
	.tls_close = api_tls_close,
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
	tls_end_all(st);
	net_down(st);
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

/* a network state change (from the PDP callback, outside the window handler) */
static void net_event(struct state *st, u32 state)
{
	if (state == SDK_NET_OFF || state == SDK_NET_FAILED) socks_close_all(st);
	st->net = state;
	if (st->fn) {
		st->fn(st->ctx, SDK_EV_NET, state);
		after_event(st, APP_WIN_ID);
	}
}

/* ---- the windows ---- */

static const u32 text_window[13];	/* defined below */
static const u32 canvas_window[9];

/* load names[i] and open its window (the canvas for v1+, the text window for v0 apps and errors) */
static void start_app(struct state *st, u32 i)
{
	u32 k;
	st->sel = i;
	st->text.n = 0;
	st->fn = 0;
	st->want_close = st->want_paint = st->in_paint = 0;
	st->net = SDK_NET_OFF;
	for (k = 0; k < SDK_MAX_SOCKS; k++) st->socks[k] = SOCK_FREE;
	st->app_open = 1;
	if (load_app(st, st->names[i]) == 0 && st->app_api >= 1)
		MMK_CreateWin(canvas_window, st);
	else
		MMK_CreateWin(text_window, st);
}

static struct state *new_state(void)
{
	struct state *st = k_alloc(sizeof(struct state), 0x44444444u, "sdk appmgr", __LINE__);
	u32 i;
	if (st) {
		u8 *p = (u8 *)st;
		for (i = 0; i < sizeof(*st); i++) p[i] = 0;
		st->magic = STATE_MAGIC;
		st->self = st;
		for (i = 0; i < SDK_MAX_SOCKS; i++) st->socks[i] = SOCK_FREE;
	}
	return st;
}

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
		if (i < st->n) start_app(st, i);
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
	MMK_CreateWin(list_window, new_state());
}

/* ---- launchers: a menu row opens one app directly ---- */

#ifdef LAUNCHERS_FILE			/* tools/build_mmi_mods.py passes its generated file */
#include LAUNCHERS_FILE
#else
#include "launchers.h"
#endif

static void launch(u32 k)
{
	struct state *st;
	u32 i;
	if (k >= LAUNCHERS || !launch_names[k][0]) { menu_entry(); return; }
	st = new_state();
	if (!st) return;
	for (i = 0; i < 12 && launch_names[k][i]; i++) st->names[0][i] = launch_names[k][i];
	st->names[0][i] = 0;
	st->n = 1;
	st->list_closed = 1;		/* no list window: the app window frees the state when it goes */
	start_app(st, 0);
}

__attribute__((used)) static void launch_0(void) { launch(0); }
__attribute__((used)) static void launch_1(void) { launch(1); }
__attribute__((used)) static void launch_2(void) { launch(2); }
__attribute__((used)) static void launch_3(void) { launch(3); }
__attribute__((used)) static void launch_4(void) { launch(4); }
__attribute__((used)) static void launch_5(void) { launch(5); }
__attribute__((used)) static void launch_6(void) { launch(6); }
__attribute__((used)) static void launch_7(void) { launch(7); }

/* fixed addresses (loader.ld puts .launch at 0x88c00100): one 4-byte branch per launcher */
__attribute__((naked, used, section(".launch")))
void launch_table(void)
{
	__asm__ volatile(
		"b.w launch_0\n\tb.w launch_1\n\tb.w launch_2\n\tb.w launch_3\n\t"
		"b.w launch_4\n\tb.w launch_5\n\tb.w launch_6\n\tb.w launch_7\n\t");
}
