/* App SDK loader, milestone M2: runs an app package from the memory card inside the stock OS.
 *
 * Reached from a main-menu entry (the menu row's handler points at menu_entry, 0x88c00000). It opens a
 * window shaped like the stock Help window (title + text control + Back), and when the window opens:
 *   1. reads E:\APPS\HELLO.APP with the stock file functions into a buffer from the stock allocator,
 *   2. checks the header (magic, sizes, API version) and the CRC-32 of the code,
 *   3. cleans the D-cache over the buffer and invalidates the I-cache (kernel routines), so the CPU
 *      fetches the code that was just written as data,
 *   4. calls app_main(api, win_id, text_ctrl_id) - the app fills the window through the API table,
 *   5. frees the buffer (the text control copies the strings it is given, so nothing points into it).
 * Any failure is written into the window as text. Back closes the window.
 *
 * Stock functions (firmware of the Nokia 235 4G TA-1614; NOTES.md "App SDK"), Thumb unless noted:
 *   MMK_CreateWin(table, add)           0x885644e0  MMK_CloseWin(win)              0x880e75ae
 *   stock_set_active_ctrl(win, ctrl)          0x88a0af24  stock_set_title(win, w, len, flush)  0x88a0ddc4
 *   stock_set_text(ctrl, w, len, upd)  0x880d8ca8
 *   file open(path, mode, 0, 0) -> h    0x88a078ba  (mode 0x31 = open existing, read; 0 = failure)
 *   file size(h, &size)                 0x8809e3e4  file read(h, buf, n, &got, 0) -> 0 = ok  0x8809e242
 *   file close(h)                       0x88a07820
 *   alloc(size, 0x44444444, file, line) 0x81098b98  free(p)                        0x81098eca  (kernel)
 *   D-cache clean range(addr, len)      0x8147ca10 (ARM)   I-cache invalidate all  0x8147c9e0 (ARM)
 */
#include "sdk.h"

#define MMK_CreateWin   ((u32 (*)(const u32 *table, void *add_data))0x885644e1)
#define MMK_CloseWin    ((u32 (*)(u32 win_id))0x880e75af)
#define stock_set_active_ctrl ((u32 (*)(u32 win_id, u32 ctrl_id))0x88a0af25)
#define stock_set_title       ((u32 (*)(u32 win_id, const u16 *wstr, u16 len, u32 flush))0x88a0ddc5)
#define stock_set_text ((u32 (*)(u32 ctrl_id, const u16 *wstr, u16 len, u32 update))0x880d8ca9)
#define fs_open         ((u32 (*)(const u16 *path, u32 mode, u32 a, u32 b))0x88a078bb)
#define fs_size         ((u32 (*)(u32 h, u32 *size))0x8809e3e5)
#define fs_read         ((u32 (*)(u32 h, void *buf, u32 n, u32 *got, void *overlapped))0x8809e243)
#define fs_close        ((u32 (*)(u32 h))0x88a07821)
#define k_alloc         ((void *(*)(u32 size, u32 tag, const char *file, u32 line))0x81098b99)
#define k_free          ((void (*)(void *p))0x81098ecb)
#define dcache_clean    ((void (*)(u32 addr, u32 len))0x8147ca10)	/* ARM state: even address */
#define icache_inv_all  ((void (*)(void))0x8147c9e0)			/* ARM state */

#define MSG_OPEN_WINDOW    0xf021u
#define MSG_CANCEL_SOFTKEY 0xe002u
#define MSG_CANCEL_KEY     0xfa17u
#define FS_OPEN_READ       0x31u

#define WIN_ID    0x00150022u	/* Torch's main window id (Torch is hidden from the menu) */
#define CTRL_TEXT 0x0008002eu	/* the stock Help window's text control id */
#define TXT_HELLO 0x40000813u
#define TXT_NONE  0x40000001u
#define TXT_BACK  0x40000012u
#define MAX_APP   (512u * 1024)

static const u16 app_path[] = u"E:\\APPS\\HELLO.APP";

static void *api_alloc(u32 size)
{
	return k_alloc(size, 0x44444444u, "sdk app", 0);
}

static const struct sdk_api api = {
	.version = SDK_API_VERSION,
	.size = sizeof(struct sdk_api),
	.set_title = stock_set_title,
	.set_text = stock_set_text,
	.alloc = api_alloc,
	.free = k_free,
};

/* ---- a status line in the window, composed on the stack (no writable globals) ---- */

struct msg { u16 w[96]; u32 n; };

static void put(struct msg *m, const char *s)
{
	while (*s && m->n < 95) m->w[m->n++] = (u8)*s++;
}

static void put_hex(struct msg *m, u32 v)
{
	int i;
	put(m, "0x");
	for (i = 28; i >= 0; i -= 4) {
		u32 d = v >> i & 15;
		if (m->n < 95) m->w[m->n++] = (u16)(d < 10 ? '0' + d : 'a' + d - 10);
	}
}

static void show(u32 win_id, struct msg *m)
{
	static const u16 t[] = u"SDK loader";
	m->w[m->n] = 0;
	stock_set_title(win_id, t, SDK_WLEN(t), 0);
	stock_set_text(CTRL_TEXT, m->w, (u16)m->n, 0);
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

/* load and run the app; returns 0, or fills m with what went wrong */
static int run_app(u32 win_id, struct msg *m)
{
	u32 h, size = 0, got = 0, start, end;
	u8 *buf;
	const struct sdk_app_header *hd;
	int (*entry)(const struct sdk_api *, u32, u32);
	int rc;

	h = fs_open(app_path, FS_OPEN_READ, 0, 0);
	if (!h) { put(m, "Can't open E:\\APPS\\HELLO.APP\n\nIs the memory card in, with the file in a folder APPS?"); return -1; }
	fs_size(h, &size);
	if (size < sizeof(struct sdk_app_header) || size > MAX_APP) {
		fs_close(h); put(m, "HELLO.APP has a bad size: "); put_hex(m, size); return -1;
	}
	buf = k_alloc(size, 0x44444444u, "sdk loader", __LINE__);
	if (!buf) { fs_close(h); put(m, "Out of memory for "); put_hex(m, size); return -1; }
	rc = (int)fs_read(h, buf, size, &got, 0);
	fs_close(h);
	if (rc || got != size) {
		put(m, "Read failed: rc "); put_hex(m, (u32)rc); put(m, ", got "); put_hex(m, got);
		k_free(buf); return -1;
	}
	hd = (const struct sdk_app_header *)buf;
	if (hd->magic != SDK_APP_MAGIC || hd->header_size != sizeof(*hd) ||
	    hd->code_size != size - sizeof(*hd) || (hd->entry & ~1u) >= hd->code_size || !(hd->entry & 1)) {
		put(m, "Not an SDK app (bad header)"); k_free(buf); return -1;
	}
	if (hd->api_version > SDK_API_VERSION) {
		put(m, "App needs a newer loader (API "); put_hex(m, hd->api_version); put(m, ")"); k_free(buf); return -1;
	}
	if (crc32(buf + sizeof(*hd), hd->code_size) != hd->crc32) {
		put(m, "HELLO.APP is damaged (CRC mismatch)"); k_free(buf); return -1;
	}
	/* the code was written as data: push it out of the D-cache, drop stale instruction lines */
	start = (u32)buf & ~31u;
	end = ((u32)buf + size + 31) & ~31u;
	dcache_clean(start, end - start);
	icache_inv_all();
	__asm__ volatile ("dsb\n\tisb" ::: "memory");

	entry = (int (*)(const struct sdk_api *, u32, u32))((u32)buf + sizeof(*hd) + hd->entry);
	rc = entry(&api, win_id, CTRL_TEXT);
	k_free(buf);
	if (rc) { put(m, "The app returned "); put_hex(m, (u32)rc); return -1; }
	return 0;
}

static u32 window_msg(u32 win_id, u32 msg_id, void *param)
{
	(void)param;
	switch (msg_id) {
	case MSG_OPEN_WINDOW: {
		struct msg m;
		m.n = 0;
		if (run_app(win_id, &m))
			show(win_id, &m);
		stock_set_active_ctrl(win_id, CTRL_TEXT);
		return 1;
	}
	case MSG_CANCEL_SOFTKEY:
	case MSG_CANCEL_KEY:
		MMK_CloseWin(win_id);
		return 1;
	}
	return 0;
}

static const u32 window[] = {
	0xf001, (u32)window_msg,
	0xf002, WIN_ID,
	0xf021, TXT_HELLO,
	0xf008, CTRL_TEXT,
	0xf020, TXT_NONE, TXT_NONE, TXT_BACK,
	0xf030,
};

/* the main-menu row's handler: first in the image, at the link address 0x88c00000 */
__attribute__((section(".entry"), used))
void menu_entry(void)
{
	MMK_CreateWin(window, 0);
}
