/* Catch (API v2 example): catch the falling coins with the paddle.
 *   left / right (or 4 / 6)   move the paddle
 *   centre key or 5           start / restart
 * Shows every v2 call: ticks (frame-rate independent movement), text_width (centred text), blit (sprites
 * with a transparent key colour) and files (the best score is kept in E:\APPS\CATCH\best.dat). */
#include "sdk.h"
#include "sdk_text.h"

#define KEY 0xf81fu			/* magenta = transparent in the sprites */
#define PW 40				/* paddle */
#define PH 8
#define CW 14				/* coin */
#define MAX_COINS 6
#define FP 256				/* fixed point for positions */

struct coin { int x, y, vy; int live; };

struct game {
	const struct sdk_api *api;
	struct sdk_rect c;		/* client area */
	u16 *paddle, *coin;		/* sprites */
	int px, dir;			/* paddle x (pixels), held direction */
	struct coin coins[MAX_COINS];
	u32 score, best, lives, seed, last, spawn_ms;
	int playing, over;
};

static u32 rnd(struct game *g) { g->seed = g->seed * 1103515245u + 12345u; return g->seed >> 16; }

static void make_sprites(struct game *g)
{
	int x, y;
	for (y = 0; y < PH; y++)
		for (x = 0; x < PW; x++) {
			int edge = (x == 0 || x == PW - 1) && (y == 0 || y == PH - 1);
			g->paddle[y * PW + x] = edge ? KEY : SDK_RGB(80, 160 + y * 10, 255);
		}
	for (y = 0; y < CW; y++)
		for (x = 0; x < CW; x++) {
			int dx = 2 * x - (CW - 1), dy = 2 * y - (CW - 1), d = dx * dx + dy * dy, r = CW * CW;
			g->coin[y * CW + x] = d > r ? KEY : d > r * 6 / 10 ? SDK_RGB(200, 140, 0) :
			                      (dx < 0 && dy < 0) ? SDK_RGB(255, 245, 160) : SDK_RGB(255, 210, 0);
		}
}

static void load_best(struct game *g)
{
	u8 b[4];
	int h = g->api->file_open("best.dat", SDK_FILE_READ);
	g->best = 0;
	if (h > 0) {
		if (g->api->file_read(h, b, 4) == 4) g->best = b[0] | b[1] << 8 | b[2] << 16 | (u32)b[3] << 24;
		g->api->file_close(h);
	}
}

static void save_best(struct game *g)
{
	u8 b[4] = { (u8)g->best, (u8)(g->best >> 8), (u8)(g->best >> 16), (u8)(g->best >> 24) };
	int h = g->api->file_open("best.dat", SDK_FILE_WRITE);
	if (h > 0) { g->api->file_write(h, b, 4); g->api->file_close(h); }
}

static void start(struct game *g)
{
	int i;
	g->score = 0;
	g->lives = 3;
	g->px = (g->c.right - g->c.left + 1 - PW) / 2;
	for (i = 0; i < MAX_COINS; i++) g->coins[i].live = 0;
	g->spawn_ms = 0;
	g->playing = 1;
	g->over = 0;
	g->last = g->api->ticks();
}

static void step(struct game *g)
{
	u32 now = g->api->ticks(), dt = now - g->last;
	int w = g->c.right - g->c.left + 1, h = g->c.bottom - g->c.top + 1, i;
	int paddle_y = h - 30;
	g->last = now;
	if (dt > 100) dt = 100;			/* after a pause, don't jump */
	if (!g->playing) return;
	g->px += g->dir * (int)dt * 220 / 1000;	/* 220 px/s */
	if (g->px < 0) g->px = 0;
	if (g->px > w - PW) g->px = w - PW;
	if (g->spawn_ms <= dt) {
		for (i = 0; i < MAX_COINS && g->coins[i].live; i++) ;
		if (i < MAX_COINS) {
			struct coin *k = &g->coins[i];
			k->live = 1;
			k->x = (int)(rnd(g) % (u32)(w - CW));
			k->y = -CW * FP;
			k->vy = (60 + (int)(rnd(g) % 40) + (int)g->score * 3) * FP;	/* px/s, faster as you score */
		}
		g->spawn_ms = 700 - (g->score > 50 ? 350 : g->score * 7);
	} else {
		g->spawn_ms -= dt;
	}
	for (i = 0; i < MAX_COINS; i++) {
		struct coin *k = &g->coins[i];
		int y;
		if (!k->live) continue;
		k->y += k->vy / 1000 * (int)dt;
		y = k->y / FP;
		if (y + CW >= paddle_y && y < paddle_y + PH && k->x + CW > g->px && k->x < g->px + PW) {
			k->live = 0;
			g->score++;
		} else if (y > h) {
			k->live = 0;
			if (g->lives && --g->lives == 0) {
				g->playing = 0;
				g->over = 1;
				if (g->score > g->best) { g->best = g->score; save_best(g); }
				return;
			}
		}
	}
}

static void centred(struct game *g, int y, const u16 *w, u32 n, u16 colour, u32 size)
{
	const struct sdk_api *api = g->api;
	int tw = (int)api->text_width(w, n, size), cx = (g->c.left + g->c.right) / 2;
	struct sdk_rect r = { (short)(cx - tw / 2), (short)(g->c.top + y), (short)(cx + tw / 2 + 2), (short)(g->c.top + y + size + 6) };
	api->text(&r, w, n, colour, size);
}

static void paint(struct game *g)
{
	const struct sdk_api *api = g->api;
	u16 buf[48];
	struct sdk_text t = SDK_TEXT(buf);
	int h = g->c.bottom - g->c.top + 1, i;
	struct sdk_rect r = { g->c.left, g->c.top, g->c.right, (short)(g->c.top + 23) };

	api->fill(&r, SDK_RGB(20, 30, 60));
	sdk_puts(&t, "Score ");
	sdk_putdec(&t, g->score);
	sdk_puts(&t, "   Best ");
	sdk_putdec(&t, g->best);
	if (g->playing) {
		sdk_puts(&t, "   Lives ");
		sdk_putdec(&t, g->lives);
	}
	r.left += 6; r.top += 3;
	api->text(&r, t.buf, sdk_len(&t), SDK_RGB(255, 255, 255), 16);

	for (i = 0; i < MAX_COINS; i++)
		if (g->coins[i].live)
			api->blit(g->c.left + g->coins[i].x, g->c.top + g->coins[i].y / FP, CW, CW, g->coin, KEY);
	api->blit(g->c.left + g->px, g->c.top + h - 30, PW, PH, g->paddle, KEY);

	if (!g->playing) {
		static const u16 title[] = u"CATCH";
		static const u16 over[] = u"Game over";
		static const u16 hint[] = u"Centre key to play";
		if (g->over) centred(g, 70, over, SDK_WLEN(over), SDK_RGB(255, 90, 90), 28);
		else centred(g, 70, title, SDK_WLEN(title), SDK_RGB(255, 210, 0), 36);
		centred(g, 130, hint, SDK_WLEN(hint), SDK_RGB(200, 200, 200), 16);
	}
}

static int key(struct game *g, u32 arg)
{
	u32 code = SDK_KEY_CODE(arg), kind = SDK_KEY_KIND(arg);
	int digit = sdk_key_digit(code);
	int left = code == SDK_KEY_LEFT || digit == 4;
	int right = code == SDK_KEY_RIGHT || digit == 6;
	if (left || right) {
		if (kind == SDK_KEY_PRESS || kind == SDK_KEY_REPEAT) g->dir = left ? -1 : 1;
		else if (kind == SDK_KEY_RELEASE) g->dir = 0;
		return 1;
	}
	if ((code == SDK_KEY_CENTRE || digit == 5) && kind == SDK_KEY_PRESS) {
		if (!g->playing) start(g);
		return 1;
	}
	return 0;
}

static int handler(void *ctx, u32 event, u32 arg)
{
	struct game *g = ctx;
	switch (event) {
	case SDK_EV_PAINT: paint(g); return 1;
	case SDK_EV_KEY: return key(g, arg);
	case SDK_EV_TIMER: step(g); g->api->redraw(); return 1;
	case SDK_EV_CLOSE:
		g->api->free(g->paddle);
		g->api->free(g->coin);
		g->api->free(g);
		return 1;
	}
	return 0;
}

int app_main(const struct sdk_api *api, u32 win_id, u32 text_ctrl_id)
{
	static const u16 title[] = u"Catch";
	struct game *g;
	u32 i;
	(void)text_ctrl_id;
	if (api->version < 2) return 1;
	g = api->alloc(sizeof(*g));
	if (!g) return 2;
	for (i = 0; i < sizeof(*g); i++) ((u8 *)g)[i] = 0;
	g->api = api;
	g->paddle = api->alloc(PW * PH * 2);
	g->coin = api->alloc(CW * CW * 2);
	if (!g->paddle || !g->coin) return 3;
	api->client(&g->c);
	make_sprites(g);
	load_best(g);
	g->seed = api->ticks();
	g->px = (g->c.right - g->c.left + 1 - PW) / 2;
	g->last = api->ticks();
	api->set_title(win_id, title, SDK_WLEN(title), 0);
	api->set_handler(handler, g);
	api->timer(40);
	return 0;
}
