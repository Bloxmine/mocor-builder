/* SDK demo (API v1): a canvas app that uses every v1 call.
 *   arrows        move the square (holding a key repeats, if the phone sends repeat events)
 *   0-9           change its colour
 *   #             pause / resume the timer (the bar at the bottom moves 10 times a second)
 *   *             close the app through api->close()
 * The screen shows the last key message exactly as the phone sent it, so the key ranges in sdk.h
 * (press / release / long / repeat) can be checked on the device. Back closes the app as well. */
#include "sdk.h"
#include "sdk_text.h"

struct demo {
	const struct sdk_api *api;
	int x, y;			/* square, relative to the client area */
	u32 colour_index;
	u32 last_key, keys, ticks;
	int bar, dir;
	int running;
};

#define SQ 28
static const u16 colours[10] = {
	SDK_RGB(255, 255, 255), SDK_RGB(255, 80, 80), SDK_RGB(80, 220, 80), SDK_RGB(80, 140, 255),
	SDK_RGB(255, 220, 0), SDK_RGB(255, 150, 0), SDK_RGB(200, 90, 255), SDK_RGB(0, 220, 220),
	SDK_RGB(255, 120, 200), SDK_RGB(160, 160, 160),
};

static void line(const struct sdk_api *api, const struct sdk_rect *c, int row, struct sdk_text *t, u16 colour)
{
	struct sdk_rect r = { (short)(c->left + 6), (short)(c->top + 4 + row * 22), (short)(c->right - 6),
	                      (short)(c->top + 4 + row * 22 + 21) };
	api->text(&r, t->buf, sdk_len(t), colour, 16);
}

static void paint(struct demo *d)
{
	const struct sdk_api *api = d->api;
	struct sdk_rect c, r;
	u16 buf[64];
	struct sdk_text t = SDK_TEXT(buf);
	int w, h;

	api->client(&c);
	w = c.right - c.left + 1;
	h = c.bottom - c.top + 1;

	sdk_puts(&t, "Arrows move, 0-9 colour, # timer");
	line(api, &c, 0, &t, SDK_RGB(200, 200, 200));
	t.n = 0;
	sdk_puts(&t, "Key ");
	sdk_puthex(&t, d->last_key >> 16);
	sdk_puts(&t, " code ");
	sdk_putdec(&t, SDK_KEY_CODE(d->last_key));
	sdk_puts(&t, " kind ");
	sdk_putdec(&t, SDK_KEY_KIND(d->last_key));
	line(api, &c, 1, &t, SDK_RGB(255, 220, 0));
	t.n = 0;
	sdk_puts(&t, "Keys ");
	sdk_putdec(&t, d->keys);
	sdk_puts(&t, "  ticks ");
	sdk_putdec(&t, d->ticks);
	sdk_puts(&t, d->running ? "" : " (paused)");
	line(api, &c, 2, &t, SDK_RGB(120, 220, 255));

	/* the square, kept inside the area below the text */
	if (d->x < 0) d->x = 0;
	if (d->x > w - SQ) d->x = w - SQ;
	if (d->y < 72) d->y = 72;
	if (d->y > h - SQ - 12) d->y = h - SQ - 12;
	r.left = (short)(c.left + d->x);
	r.top = (short)(c.top + d->y);
	r.right = (short)(r.left + SQ - 1);
	r.bottom = (short)(r.top + SQ - 1);
	api->fill(&r, colours[d->colour_index]);

	/* the timer bar along the bottom */
	r.left = c.left;
	r.right = c.right;
	r.top = (short)(c.bottom - 5);
	r.bottom = c.bottom;
	api->fill(&r, SDK_RGB(40, 40, 40));
	r.left = (short)(c.left + d->bar);
	r.right = (short)(r.left + 23);
	api->fill(&r, SDK_RGB(0, 200, 120));
	(void)h;
}

static int key(struct demo *d, u32 arg)
{
	u32 code = SDK_KEY_CODE(arg), kind = SDK_KEY_KIND(arg);
	d->last_key = arg;
	d->keys++;
	d->api->redraw();
	if (kind != SDK_KEY_PRESS && kind != SDK_KEY_REPEAT)
		return code != 0x17;		/* releases etc.: shown, but cancel's are left to the phone */
	switch (code) {
	case SDK_KEY_UP: d->y -= 8; return 1;
	case SDK_KEY_DOWN: d->y += 8; return 1;
	case SDK_KEY_LEFT: d->x -= 8; return 1;
	case SDK_KEY_RIGHT: d->x += 8; return 1;
	case SDK_KEY_HASH:
		d->running = !d->running;
		d->api->timer(d->running ? 100 : 0);
		return 1;
	case SDK_KEY_STAR:
		d->api->close();
		return 1;
	case SDK_KEY_OK: case SDK_KEY_CENTRE:
		return 1;
	}
	if (code >= SDK_KEY_0 && code <= SDK_KEY_0 + 9) {
		d->colour_index = code - SDK_KEY_0;
		return 1;
	}
	return 0;				/* everything else (red key...) stays with the phone */
}

static int handler(void *ctx, u32 event, u32 arg)
{
	struct demo *d = ctx;
	switch (event) {
	case SDK_EV_PAINT:
		paint(d);
		return 1;
	case SDK_EV_KEY:
		return key(d, arg);
	case SDK_EV_TIMER:
		d->ticks++;
		d->bar += d->dir * 8;
		if (d->bar <= 0) { d->bar = 0; d->dir = 1; }
		if (d->bar >= 216) { d->bar = 216; d->dir = -1; }
		d->api->redraw();
		return 1;
	case SDK_EV_CLOSE:
		d->api->free(d);
		return 1;
	}
	return 0;
}

int app_main(const struct sdk_api *api, u32 win_id, u32 text_ctrl_id)
{
	static const u16 title[] = u"SDK demo";
	struct demo *d;
	u32 i;
	(void)text_ctrl_id;
	if (api->version < 1) return 1;
	d = api->alloc(sizeof(*d));
	if (!d) return 2;
	for (i = 0; i < sizeof(*d); i++) ((u8 *)d)[i] = 0;
	d->api = api;
	d->x = 100;
	d->y = 120;
	d->dir = 1;
	d->running = 1;
	api->set_title(win_id, title, SDK_WLEN(title), 0);
	api->set_handler(handler, d);
	api->timer(100);
	return 0;
}
