/* App SDK for the Nokia 235 4G (TA-1614) stock OS - API version 4.
 *
 * An app is a position-independent blob of Thumb code with a 32-byte header (an .APP file). The loader
 * (sdk/loader/loader.c, the App manager) reads it from the memory card, checks it, opens a window for it
 * and calls its entry point with a pointer to the API table below, the id of that window and, for v0
 * apps, the id of the window's text control.
 *
 * Which window an app gets depends on the API version in its header (sdk/apps/NAME/app.json, "api"):
 *   v0  a text window (title, a scrolling text control, Back). The app fills it in app_main and returns;
 *       the loader frees the code right away. Only the v0 part of the table may be used.
 *   v1  a canvas window (no title bar, Back, no controls), so the app gets every key and the whole
 *       client area (api->client: 240 x 254 below the status bar; set_title has no visible effect). app_main registers an
 *       event handler with api->set_handler and returns 0; the code stays loaded until the window
 *       closes. The loader then calls the handler with SDK_EV_PAINT (draw now: the client area has been
 *       cleared to black), SDK_EV_KEY, SDK_EV_TIMER and finally SDK_EV_CLOSE (free everything).
 *       Back (the right softkey) always closes the app. text_ctrl_id is 0.
 *   v2  as v1, plus ticks, text width, pixel blits and files in the app's own folder on the card.
 *   v3  as v2, plus the network: mobile data on/off and non-blocking TCP/UDP sockets (see below and
 *       sdk_dns.h for name lookups).
 *   v4  as v3, plus TLS (HTTPS etc.) over a connected TCP socket, through the phone's own mbedtls 2.24.
 *
 * Rules for app code:
 *   - compile with -fropi (read-only position independence): code and constant data are addressed
 *     relative to the program counter, so the app runs wherever it is loaded;
 *   - no writable global data (.data / .bss): use the stack, or api->alloc;
 *   - no static tables of pointers (they would need relocation);
 *   - strings for the UI are UTF-16 (u"..." literals); the text control copies them, so they only need
 *     to live for the duration of the call;
 *   - apps run inside the phone OS with full privileges: a crash restarts the phone. Build text with the
 *     bounds-checked helpers in sdk_text.h (INFO.APP v0 overran a stack buffer and did exactly that), and
 *     keep stack frames small (well under 1 KB; use api->alloc for big buffers) - app code runs on the
 *     stack of the phone's UI task.
 */
#ifndef SDK_H
#define SDK_H

typedef unsigned int u32;
typedef unsigned short u16;
typedef unsigned char u8;

#define SDK_API_VERSION 4

typedef int s32;

/* a screen rectangle in pixels, inclusive on all sides (the stock GUI_RECT_T); the screen is 240x320 */
struct sdk_rect { short left, top, right, bottom; };

/* events (v1): handler(ctx, event, arg) returns 1 if it used the event, 0 to let the phone handle it */
enum {
	SDK_EV_PAINT = 1,		/* arg 0: draw the client area now (api->fill, api->text) */
	SDK_EV_KEY = 2,			/* arg: see SDK_KEY_* below */
	SDK_EV_TIMER = 3,		/* arg 0: the timer started with api->timer fired */
	SDK_EV_CLOSE = 4,		/* arg 0: the window is closing; free what you allocated, return */
	SDK_EV_NET = 5,			/* v3, arg: the new SDK_NET_* state after api->net_start / a drop */
};
typedef int (*sdk_handler)(void *ctx, u32 event, u32 arg);

/* SDK_EV_KEY arg: (raw message << 16) | (kind << 8) | code. The raw message is the phone's own key
 * message: 0xfa00 | code for a key press, 0xfb00 | code for its release (seen on the phone). Kinds 2-3
 * are inferred from the firmware's message ranges (0xfc.., 0xfd..) and still to be confirmed. The left and middle softkeys may also
 * arrive as 0xe001 / 0xe004; the loader reports those as SDK_KEY_OK / SDK_KEY_CENTRE presses. */
#define SDK_KEY_CODE(arg) ((arg) & 0xffu)
#define SDK_KEY_KIND(arg) ((arg) >> 8 & 0xffu)
#define SDK_KEY_RAW(arg)  ((arg) >> 16)
enum { SDK_KEY_PRESS = 0, SDK_KEY_RELEASE = 1, SDK_KEY_LONG = 2, SDK_KEY_REPEAT = 3 };
/* Key codes. The digits run in keypad order 1..9, *, 0, # (0x08-0x13): seen on the phone for 1-9
 * (API v2, Catch: 5 = 0x0c); *, 0, # follow the firmware's own key table "123456789*0#" and keypad
 * jump table. Use sdk_key_digit() for digits. */
enum {
	SDK_KEY_UP = 0x01, SDK_KEY_DOWN = 0x02, SDK_KEY_LEFT = 0x03, SDK_KEY_RIGHT = 0x04,
	SDK_KEY_1 = 0x08,		/* SDK_KEY_1 + n - 1 for digit n, 1..9 */
	SDK_KEY_STAR = 0x11, SDK_KEY_0 = 0x12, SDK_KEY_HASH = 0x13,
	SDK_KEY_OK = 0x16,		/* left softkey */
	SDK_KEY_CENTRE = 0x1b,		/* centre (select) key */
};

/* 0-9 for a digit key code, -1 for anything else */
static inline int sdk_key_digit(u32 code)
{
	if (code >= SDK_KEY_1 && code <= SDK_KEY_1 + 8) return (int)(code - SDK_KEY_1) + 1;
	return code == SDK_KEY_0 ? 0 : -1;
}

/* colours are RGB565 */
#define SDK_RGB(r, g, b) ((u16)(((r) & 0xf8) << 8 | ((g) & 0xfc) << 3 | (b) >> 3))

struct sdk_api {
	u32 version;			/* SDK_API_VERSION */
	u32 size;			/* sizeof(struct sdk_api) as the loader knows it */
	/* the window the loader opened for the app */
	u32 (*set_title)(u32 win_id, const u16 *wstr, u16 len, u32 flush);
	u32 (*set_text)(u32 ctrl_id, const u16 *wstr, u16 len, u32 update);
	/* memory (the stock allocator) */
	void *(*alloc)(u32 size);
	void (*free)(void *p);
	/* ---- v1: only in the canvas window (api_version >= 1 in the app's header) ---- */
	void (*set_handler)(sdk_handler fn, void *ctx);	/* fn must be a function of this app */
	void (*redraw)(void);				/* ask for an SDK_EV_PAINT soon */
	void (*client)(struct sdk_rect *r);		/* the drawable area: below the title, above the softkeys */
	void (*fill)(const struct sdk_rect *r, u16 colour);
	void (*text)(const struct sdk_rect *r, const u16 *wstr, u32 len, u16 colour, u32 size);	/* size in px, 8..52 */
	int (*timer)(u32 ms);				/* SDK_EV_TIMER every ms (>= 20); 0 stops it. Call set_handler first */
	void (*close)(void);				/* close the app's window, as Back does */
	/* ---- v2 (api_version >= 2) ---- */
	u32 (*ticks)(void);				/* milliseconds since the phone started */
	u32 (*text_width)(const u16 *wstr, u32 len, u32 size);	/* in px, for api->text at that size */
	/* draw w x h RGB565 pixels (row by row) with the top-left corner at x, y; pixels equal to key are
	 * skipped (SDK_NO_KEY: none). Only in SDK_EV_PAINT, like fill and text. */
	void (*blit)(int x, int y, int w, int h, const u16 *pixels, u32 key);
	/* files in the app's own folder on the card, E:\APPS\<NAME>\ (NAME = the .APP file's name). name is a
	 * plain file name - letters, digits, '_', '-', '.', at most 31 characters, no folders. At most
	 * SDK_MAX_FILES open at once; the loader closes any left open when the app ends. */
	int (*file_open)(const char *name, u32 mode);	/* SDK_FILE_*; a handle > 0, or 0 on failure */
	int (*file_read)(int h, void *buf, u32 n);	/* bytes read (0 at the end), -1 on error */
	int (*file_write)(int h, const void *buf, u32 n);	/* bytes written, -1 on error */
	int (*file_seek)(int h, s32 offset, u32 origin);	/* SDK_SEEK_*; 0 = ok */
	s32 (*file_size)(int h);			/* -1 on error */
	void (*file_close)(int h);
	int (*file_delete)(const char *name);		/* 0 = ok */
	/* ---- v3 (api_version >= 3): network ----
	 * Mobile data is switched on with the phone's own data settings (APN) for the first SIM that works;
	 * SDK_EV_NET reports the result. Sockets never block: a call that would wait returns SDK_EAGAIN -
	 * poll again from the timer. IPv4 addresses are u32 a.b.c.d = a << 24 | b << 16 | c << 8 | d.
	 * Errors are negative errno values of the phone's TCP/IP stack (BSD numbering). The loader closes
	 * the app's sockets and switches data off when the app ends. */
	int (*net_start)(void);				/* 0: starting (SDK_EV_NET follows) or already up */
	int (*net_state)(void);				/* SDK_NET_* */
	void (*net_stop)(void);
	int (*sock_open)(u32 type);			/* SDK_SOCK_TCP / _UDP -> handle > 0; -2 data not up, -3 all in use, -4 refused */
	int (*sock_connect)(int s, u32 ip, u32 port);	/* TCP: starts connecting; 0 or < 0 */
	int (*sock_status)(int s);			/* TCP: 1 connected, 0 still connecting, < 0 failed */
	int (*sock_send)(int s, const void *buf, u32 n);	/* bytes queued, SDK_EAGAIN, or < 0 */
	int (*sock_recv)(int s, void *buf, u32 n);	/* bytes, 0 = closed by the peer, SDK_EAGAIN, < 0 */
	int (*sock_sendto)(int s, const void *buf, u32 n, u32 ip, u32 port);	/* UDP */
	int (*sock_recvfrom)(int s, void *buf, u32 n, u32 *ip, u32 *port);	/* UDP; ip/port may be 0 */
	void (*sock_close)(int s);
	/* ---- v4 (api_version >= 4): TLS over a connected TCP socket ----
	 * The server's certificate is NOT checked yet (SDK_TLS_NO_VERIFY is the only mode): the connection is
	 * encrypted, but someone in the middle could pretend to be the server. host is sent as SNI (needed by
	 * most HTTPS servers). Like sockets, nothing blocks: SDK_EAGAIN means "call again from the timer".
	 * At most SDK_MAX_TLS at once; each needs about 40 KB of heap while open. Errors < 0 other than
	 * SDK_EAGAIN are mbedtls error codes. Closing the socket or ending the app closes its TLS too. */
	int (*tls_open)(int sock, const char *host, u32 flags);	/* handle > 0, or < 0 */
	int (*tls_handshake)(int t);			/* 1 done, 0 in progress, < 0 failed */
	int (*tls_send)(int t, const void *buf, u32 n);	/* bytes, SDK_EAGAIN, < 0 */
	int (*tls_recv)(int t, void *buf, u32 n);	/* bytes, 0 = closed, SDK_EAGAIN, < 0 */
	void (*tls_close)(int t);
};

#define SDK_TLS_NO_VERIFY 0u
#define SDK_MAX_TLS 2

enum { SDK_NET_OFF = 0, SDK_NET_STARTING = 1, SDK_NET_UP = 2, SDK_NET_FAILED = 3 };
enum { SDK_SOCK_TCP = 1, SDK_SOCK_UDP = 2 };
#define SDK_EAGAIN (-35)			/* EWOULDBLOCK: nothing to do yet, try again later */
#define SDK_MAX_SOCKS 4
#define SDK_IP(a, b, c, d) ((u32)(a) << 24 | (u32)(b) << 16 | (u32)(c) << 8 | (u32)(d))

#define SDK_NO_KEY 0x10000u
#define SDK_MAX_FILES 4
enum { SDK_FILE_READ = 1, SDK_FILE_WRITE = 2 /* create or truncate */, SDK_FILE_APPEND = 3 /* create or extend */ };
enum { SDK_SEEK_SET = 0, SDK_SEEK_CUR = 1, SDK_SEEK_END = 2 };

/* the entry point every app provides; return 0 on success */
int app_main(const struct sdk_api *api, u32 win_id, u32 text_ctrl_id);

#define SDK_WLEN(s) ((u16)(sizeof(s) / sizeof((s)[0]) - 1))

/* .APP header (little-endian), written by tools/build_app.py */
#define SDK_APP_MAGIC 0x50504153u	/* "SAPP" */
struct sdk_app_header {
	u32 magic;
	u16 header_size;		/* 32 */
	u16 api_version;		/* the API the app uses: 0-4 (from its app.json) */
	u32 code_size;			/* bytes of code after the header */
	u32 entry;			/* offset of app_main in the code, Thumb bit set */
	u32 crc32;			/* of the code (IEEE, as zlib.crc32) */
	u32 reserved[3];
};

#endif
