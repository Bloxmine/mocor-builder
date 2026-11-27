/* Simulator host: runs an SDK app in a web browser (Theme Studio's Apps tab).
 *
 * tools/build_app.py --wasm compiles the app's own C files together with this file for wasm32. This file
 * provides what the App manager provides on the phone - the API table, the event handler registration and
 * memory - and passes drawing, timers and closing to JavaScript (tools/webapp/static/sdk.js), which
 * mirrors the loader's behaviour: the canvas window, clearing the client area before each paint, one
 * re-armed timer, redraw after the event, close after the event.
 *
 * Exports: sim_start() -> app_main's return value; sim_event(ev, arg) -> the handler's return value;
 * sim_has_handler(); sim_api_version(). Imports (module "sdk"): see the js_* declarations.
 */
#include "sdk.h"

#define IMPORT(name) __attribute__((import_module("sdk"), import_name(name)))
IMPORT("fill") void js_fill(int l, int t, int r, int b, u32 colour);
IMPORT("text") void js_text(int l, int t, int r, int b, const u16 *w, u32 len, u32 colour, u32 size);
IMPORT("redraw") void js_redraw(void);
IMPORT("timer") int js_timer(u32 ms);
IMPORT("close") void js_close(void);
IMPORT("set_title") void js_set_title(const u16 *w, u32 len);
IMPORT("set_text") void js_set_text(const u16 *w, u32 len);
IMPORT("alloc_failed") void js_alloc_failed(u32 size);
/* v2 */
IMPORT("ticks") u32 js_ticks(void);
IMPORT("text_width") u32 js_text_width(const u16 *w, u32 len, u32 size);
IMPORT("blit") void js_blit(int x, int y, int w, int h, const u16 *px, u32 key);
IMPORT("file_open") int js_file_open(const char *name, u32 mode);
IMPORT("file_read") int js_file_read(int h, void *buf, u32 n);
IMPORT("file_write") int js_file_write(int h, const void *buf, u32 n);
IMPORT("file_seek") int js_file_seek(int h, s32 off, u32 origin);
IMPORT("file_size") s32 js_file_size(int h);
IMPORT("file_close") void js_file_close(int h);
IMPORT("file_delete") int js_file_delete(const char *name);
/* v3: a browser has no raw sockets - the simulator's network is off (sdk.js) */
IMPORT("net_start") int js_net_start(void);
IMPORT("net_state") int js_net_state(void);
IMPORT("net_stop") void js_net_stop(void);
IMPORT("sock_open") int js_sock_open(u32 type);
IMPORT("sock_connect") int js_sock_connect(int s, u32 ip, u32 port);
IMPORT("sock_status") int js_sock_status(int s);
IMPORT("sock_send") int js_sock_send(int s, const void *buf, u32 n);
IMPORT("sock_recv") int js_sock_recv(int s, void *buf, u32 n);
IMPORT("sock_sendto") int js_sock_sendto(int s, const void *buf, u32 n, u32 ip, u32 port);
IMPORT("sock_recvfrom") int js_sock_recvfrom(int s, void *buf, u32 n, u32 *ip, u32 *port);
IMPORT("sock_close") void js_sock_close(int s);
IMPORT("tls_open") int js_tls_open(int sock, const char *host, u32 flags);
IMPORT("tls_handshake") int js_tls_handshake(int t);
IMPORT("tls_send") int js_tls_send(int t, const void *buf, u32 n);
IMPORT("tls_recv") int js_tls_recv(int t, void *buf, u32 n);
IMPORT("tls_close") void js_tls_close(int t);

/* the phone's client rect in portrait (0x885715e0: top = 28, bottom = 320 - 1 - 39) */
#define CLIENT_L 0
#define CLIENT_T 28
#define CLIENT_R 239
#define CLIENT_B 281
#define WIN_ID 0x0008000au
#define CTRL_TEXT 0x0008002eu

void *memset(void *d, int c, unsigned long n) { u8 *p = d; while (n--) *p++ = (u8)c; return d; }
void *memcpy(void *d, const void *s, unsigned long n) { u8 *p = d; const u8 *q = s; while (n--) *p++ = *q++; return d; }
void *memmove(void *d, const void *s, unsigned long n)
{
	u8 *p = d; const u8 *q = s;
	if (p < q) while (n--) *p++ = *q++;
	else { p += n; q += n; while (n--) *--p = *--q; }
	return d;
}

/* ---- memory: first-fit free list over the wasm heap ---- */
extern unsigned char __heap_base;
struct blk { u32 size; struct blk *next; };	/* size includes the header; next is only valid when free */
static struct blk *free_list;
static unsigned char *heap_end;

static void *sim_alloc(u32 size)
{
	struct blk **pp, *b;
	u32 need = (size + sizeof(struct blk) + 7) & ~7u;
	if (!heap_end) heap_end = (unsigned char *)(((unsigned long)&__heap_base + 7) & ~7ul);
	for (pp = &free_list; (b = *pp); pp = &b->next) {
		if (b->size >= need) {
			if (b->size - need >= 64) {	/* split */
				struct blk *rest = (struct blk *)((unsigned char *)b + need);
				rest->size = b->size - need;
				rest->next = b->next;
				*pp = rest;
				b->size = need;
			} else {
				*pp = b->next;
			}
			return b + 1;
		}
	}
	{
		unsigned long top = (unsigned long)__builtin_wasm_memory_size(0) * 65536ul;
		if ((unsigned long)heap_end + need > top) {
			unsigned long pages = ((unsigned long)heap_end + need - top + 65535) / 65536;
			if (__builtin_wasm_memory_grow(0, pages) == (unsigned long)-1) { js_alloc_failed(size); return 0; }
		}
		b = (struct blk *)heap_end;
		heap_end += need;
		b->size = need;
		return b + 1;
	}
}

static void sim_free(void *p)
{
	struct blk *b;
	if (!p) return;
	b = (struct blk *)p - 1;
	b->next = free_list;
	free_list = b;
}

/* ---- the API table ---- */
static sdk_handler handler;
static void *handler_ctx;
static int in_paint;

static u32 api_set_title(u32 win_id, const u16 *w, u16 len, u32 flush) { (void)win_id; (void)flush; js_set_title(w, len); return 1; }
static u32 api_set_text(u32 ctrl, const u16 *w, u16 len, u32 upd) { (void)ctrl; (void)upd; js_set_text(w, len); return 1; }
static void api_set_handler(sdk_handler fn, void *ctx) { handler = fn; handler_ctx = ctx; }
static void api_redraw(void) { if (!in_paint) js_redraw(); }
static void api_client(struct sdk_rect *r)
{
	if (!r) return;
	r->left = CLIENT_L; r->top = CLIENT_T; r->right = CLIENT_R; r->bottom = CLIENT_B;
}
static void api_fill(const struct sdk_rect *r, u16 c) { if (r) js_fill(r->left, r->top, r->right, r->bottom, c); }
static void api_text(const struct sdk_rect *r, const u16 *w, u32 len, u16 c, u32 size)
{
	if (!r || !w || !len) return;
	js_text(r->left, r->top, r->right, r->bottom, w, len > 1000 ? 1000 : len, c, size < 8 ? 8 : size > 52 ? 52 : size);
}
static int api_timer(u32 ms) { if (!handler) return -1; return js_timer(ms && ms < 20 ? 20 : ms); }
static void api_close(void) { js_close(); }

static u32 api_text_width(const u16 *w, u32 len, u32 size)
{
	if (!w || !len) return 0;
	return js_text_width(w, len > 1000 ? 1000 : len, size < 8 ? 8 : size > 52 ? 52 : size);
}
static void api_blit(int x, int y, int w, int h, const u16 *px, u32 key)
{
	if (px && w > 0 && h > 0 && w <= 2048 && h <= 2048) js_blit(x, y, w, h, px, key);
}

static const struct sdk_api api = {
	.version = SDK_API_VERSION,
	.size = sizeof(struct sdk_api),
	.set_title = api_set_title,
	.set_text = api_set_text,
	.alloc = sim_alloc,
	.free = sim_free,
	.set_handler = api_set_handler,
	.redraw = api_redraw,
	.client = api_client,
	.fill = api_fill,
	.text = api_text,
	.timer = api_timer,
	.close = api_close,
	.ticks = js_ticks,
	.text_width = api_text_width,
	.blit = api_blit,
	.file_open = js_file_open,
	.file_read = js_file_read,
	.file_write = js_file_write,
	.file_seek = js_file_seek,
	.file_size = js_file_size,
	.file_close = js_file_close,
	.file_delete = js_file_delete,
	.net_start = js_net_start,
	.net_state = js_net_state,
	.net_stop = js_net_stop,
	.sock_open = js_sock_open,
	.sock_connect = js_sock_connect,
	.sock_status = js_sock_status,
	.sock_send = js_sock_send,
	.sock_recv = js_sock_recv,
	.sock_sendto = js_sock_sendto,
	.sock_recvfrom = js_sock_recvfrom,
	.sock_close = js_sock_close,
	.tls_open = js_tls_open,
	.tls_handshake = js_tls_handshake,
	.tls_send = js_tls_send,
	.tls_recv = js_tls_recv,
	.tls_close = js_tls_close,
};

int app_main(const struct sdk_api *api, u32 win_id, u32 text_ctrl_id);

__attribute__((export_name("sim_start"))) int sim_start(u32 app_api)
{
	return app_main(&api, WIN_ID, app_api >= 1 ? 0 : CTRL_TEXT);
}

__attribute__((export_name("sim_event"))) int sim_event(u32 ev, u32 arg)
{
	sdk_handler fn = handler;
	int r;
	if (!fn) return 0;
	if (ev == SDK_EV_CLOSE) handler = 0;
	in_paint = ev == SDK_EV_PAINT;
	r = fn(handler_ctx, ev, arg);
	in_paint = 0;
	return r;
}

__attribute__((export_name("sim_has_handler"))) int sim_has_handler(void) { return handler != 0; }
