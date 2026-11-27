/* Calendar probe (research, API v2): dumps the stock calendar's event records so their layout can be
 * decoded on the PC (NOTES.md "Stock app mods: the calendar").
 *
 * The stock alarm/schedule service keeps 53 event slots (ids 0-52; 0-9 are the alarms, the calendar
 * scans 10-29). For every slot this writes one 0x348-byte record to E:\APPS\CALPROBE\DUMP.BIN:
 *   u32  id | valid << 8 | 0x5000000 (magic in the top byte)
 *   0x344 bytes: for a valid slot the stock read_event() result (0x34-byte table entry + content),
 *                otherwise just the 0x34-byte table entry
 * and lists the valid slots on screen with a guessed date and the first text found in each.
 * Read-only: it never changes an event. */
#include "sdk.h"
#include "sdk_text.h"

/* stock functions (NOTES.md): the slot's 0x34-byte table entry (NULL for id >= 53), and the full event */
#define fast_entry ((const u8 *(*)(u32 id))0x88308c31)
#define read_event ((void (*)(u32 id, void *out))0x88309431)

#define SLOTS 53
#define EVENT 0x344
#define LINES 12

struct p {
	const struct sdk_api *api;
	u8 ev[EVENT];
	u16 line[LINES][40];
	u8 len[LINES];
	u32 n;
	int saved;
};

static void add_line(struct p *p, struct sdk_text *t)
{
	u32 i;
	if (p->n >= LINES) return;
	for (i = 0; i < t->n && i < 40; i++) p->line[p->n][i] = t->buf[i];
	p->len[p->n++] = (u8)i;
}

/* the first run of >= 3 printable UTF-16 characters after the table entry, as text */
static void first_text(const u8 *ev, struct sdk_text *t)
{
	u32 o, k;
	for (o = 0x34; o + 6 <= EVENT; o += 2) {
		for (k = 0; o + 2 * k + 1 < EVENT; k++) {
			u16 c = (u16)(ev[o + 2 * k] | ev[o + 2 * k + 1] << 8);
			if (c < 32 || c > 0x2fff) break;
		}
		if (k >= 3) {
			sdk_puts(t, " \"");
			for (u32 i = 0; i < k && i < 14; i++) sdk_putc(t, (u16)(ev[o + 2 * i] | ev[o + 2 * i + 1] << 8));
			sdk_puts(t, "\" @");
			sdk_putdec(t, o);
			return;
		}
	}
}

static void run(struct p *p)
{
	const struct sdk_api *api = p->api;
	u16 buf[48];
	struct sdk_text t = SDK_TEXT(buf);
	u32 id, i, valid_n = 0;
	int h = api->file_open("DUMP.BIN", SDK_FILE_WRITE);
	for (id = 0; id < SLOTS; id++) {
		const u8 *fe = fast_entry(id);
		u32 hdr, valid = fe && fe[0];
		for (i = 0; i < EVENT; i++) p->ev[i] = 0;
		if (fe) for (i = 0; i < 0x34; i++) p->ev[i] = fe[i];
		if (valid) read_event(id, p->ev);
		hdr = id | valid << 8 | 0x5000000u;
		if (h > 0) { api->file_write(h, &hdr, 4); api->file_write(h, p->ev, EVENT); }
		if (valid) {
			valid_n++;
			t.n = 0;
			sdk_putdec(&t, id);
			sdk_puts(&t, ": ");
			sdk_putdec(&t, (u32)(p->ev[0xe] | p->ev[0xf] << 8));
			sdk_puts(&t, "-");
			sdk_putdec(&t, p->ev[0x10]);
			sdk_puts(&t, "-");
			sdk_putdec(&t, p->ev[0x11]);
			sdk_puts(&t, " m");
			sdk_putdec(&t, p->ev[0x24]);
			first_text(p->ev, &t);
			add_line(p, &t);
		}
	}
	if (h > 0) api->file_close(h);
	p->saved = h > 0;
	t.n = 0;
	sdk_putdec(&t, valid_n);
	sdk_puts(&t, p->saved ? " valid slots; DUMP.BIN saved" : " valid slots; SAVE FAILED");
	add_line(p, &t);
}

static void paint(struct p *p)
{
	const struct sdk_api *api = p->api;
	struct sdk_rect c, r;
	u32 i;
	static const u16 title[] = u"Calendar probe";
	api->client(&c);
	r = c;
	r.bottom = (short)(c.top + 21);
	api->fill(&r, SDK_RGB(40, 60, 30));
	r.left += 4; r.top += 2;
	api->text(&r, title, SDK_WLEN(title), SDK_RGB(255, 255, 255), 16);
	for (i = 0; i < p->n; i++) {
		r.left = (short)(c.left + 4); r.right = c.right;
		r.top = (short)(c.top + 26 + (int)i * 18); r.bottom = (short)(r.top + 17);
		api->text(&r, p->line[i], p->len[i], i + 1 == p->n ? SDK_RGB(255, 220, 0) : SDK_RGB(220, 230, 255), 13);
	}
}

static int handler(void *ctx, u32 ev, u32 arg)
{
	struct p *p = ctx;
	(void)arg;
	if (ev == SDK_EV_PAINT) { paint(p); return 1; }
	if (ev == SDK_EV_CLOSE) { p->api->free(p); return 1; }
	return 0;
}

int app_main(const struct sdk_api *api, u32 win_id, u32 text_ctrl_id)
{
	struct p *p;
	u32 i;
	(void)win_id; (void)text_ctrl_id;
	if (api->version < 2) return 1;
	p = api->alloc(sizeof(*p));
	if (!p) return 2;
	for (i = 0; i < sizeof(*p); i++) ((u8 *)p)[i] = 0;
	p->api = api;
	run(p);
	api->set_handler(handler, p);
	return 0;
}
