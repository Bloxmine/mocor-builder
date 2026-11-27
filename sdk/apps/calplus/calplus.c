/* Calendar+ (API v2): more views and tags for the stock calendar's events.
 *
 *   1 Agenda   2 Day   3 Week   4 Month   (* cycles)      0 today      # stock calendar (add / edit)
 *   arrows: move (Agenda / Day: up/down select, left/right day; Week / Month: move the day)
 *   centre: Agenda / Day - give the selected event the next tag; Week / Month - open that day
 *
 * Events are the stock calendar's (sdk_cal.h, read-only), so reminders keep ringing through the phone's
 * alarm service; add, change and delete them in the stock calendar (#). Tags live in the app's folder:
 *   E:\APPS\CALPLUS\EVTAGS.BIN  which event has which tag (by slot, checked against its record number)
 *   E:\APPS\CALPLUS\TAGS.TXT    optional tag names and colours, one per line: "Name RRGGBB"
 */
#include "sdk.h"
#include "sdk_text.h"
#include "sdk_cal.h"

#define TAGS 7
#define TAG_NAME 12
#define AGENDA_DAYS 28
#define AGENDA_MAX 64
#define ROW 18

enum { V_AGENDA, V_DAY, V_WEEK, V_MONTH, V_COUNT };

struct item { struct sdk_date d; u8 ev; u8 head; };	/* agenda / day rows; head = a date header row */

struct app {
	const struct sdk_api *api;
	struct sdk_cal_event ev[SDK_CAL_MAX];
	int n;
	u8 scratch[SDK_CAL_SCRATCH];
	struct sdk_date today, sel;
	int view, cur, top;
	struct item items[AGENDA_MAX];
	int nitems;
	struct { u32 record; u8 tag, pad[3]; } tags_of[30];	/* by slot */
	char tag_name[TAGS][TAG_NAME];
	u16 tag_colour[TAGS];
	struct sdk_rect c;
};

static const char default_names[TAGS][TAG_NAME] = { "None", "Work", "Personal", "Family", "Health", "Travel", "Study" };
static const u16 default_colours[TAGS] = {
	SDK_RGB(150, 150, 150), SDK_RGB(70, 140, 255), SDK_RGB(80, 200, 90), SDK_RGB(255, 150, 40),
	SDK_RGB(240, 70, 70), SDK_RGB(190, 100, 255), SDK_RGB(40, 210, 210),
};
static const char wd[7][3] = { "Su", "Mo", "Tu", "We", "Th", "Fr", "Sa" };
static const char mon[12][4] = { "Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec" };

/* ---- tags ---- */

static u32 tag_of(struct app *a, const struct sdk_cal_event *e)
{
	if (e->slot >= 30 || a->tags_of[e->slot].record != e->record) return 0;
	return a->tags_of[e->slot].tag < TAGS ? a->tags_of[e->slot].tag : 0;
}

static void save_tags(struct app *a)
{
	int h = a->api->file_open("EVTAGS.BIN", SDK_FILE_WRITE);
	if (h > 0) { a->api->file_write(h, a->tags_of, sizeof(a->tags_of)); a->api->file_close(h); }
}

static void load_tags(struct app *a)
{
	char buf[256];
	int h, n, i, line = 0, k;
	for (i = 0; i < TAGS; i++) {
		for (k = 0; k < TAG_NAME; k++) a->tag_name[i][k] = default_names[i][k];
		a->tag_colour[i] = default_colours[i];
	}
	h = a->api->file_open("EVTAGS.BIN", SDK_FILE_READ);
	if (h > 0) { a->api->file_read(h, a->tags_of, sizeof(a->tags_of)); a->api->file_close(h); }
	h = a->api->file_open("TAGS.TXT", SDK_FILE_READ);	/* "Name RRGGBB" lines replace tags 1.. */
	if (h <= 0) return;
	n = a->api->file_read(h, buf, sizeof(buf) - 1);
	a->api->file_close(h);
	if (n <= 0) return;
	buf[n] = 0;
	for (i = 0; i < n && line < TAGS - 1;) {
		int s = i, e, sp = -1;
		u32 v = 0;
		while (i < n && buf[i] != '\n' && buf[i] != '\r') { if (buf[i] == ' ') sp = i; i++; }
		e = i;
		while (i < n && (buf[i] == '\n' || buf[i] == '\r')) i++;
		if (sp <= s || e - sp - 1 != 6) continue;
		for (k = sp + 1; k < e; k++) {
			char ch = buf[k];
			v = v << 4 | (u32)(ch >= '0' && ch <= '9' ? ch - '0' : ch >= 'a' && ch <= 'f' ? ch - 'a' + 10 : ch >= 'A' && ch <= 'F' ? ch - 'A' + 10 : 0);
		}
		line++;
		for (k = 0; k < TAG_NAME - 1 && s + k < sp; k++) a->tag_name[line][k] = buf[s + k];
		a->tag_name[line][k] = 0;
		a->tag_colour[line] = SDK_RGB(v >> 16 & 255, v >> 8 & 255, v & 255);
	}
}

static void next_tag(struct app *a, int ei)
{
	struct sdk_cal_event *e = &a->ev[ei];
	u32 t = (tag_of(a, e) + 1) % TAGS;
	a->tags_of[e->slot].record = e->record;
	a->tags_of[e->slot].tag = (u8)t;
	save_tags(a);
}

/* ---- events per day ---- */

/* the events of day d sorted by time, into out[]; returns the count */
static int day_events(struct app *a, const struct sdk_date *d, u8 *out, int max)
{
	int n = 0, i, j;
	for (i = 0; i < a->n && n < max; i++) {
		if (!sdk_cal_occurs(&a->ev[i], d)) continue;
		for (j = n; j > 0 && (a->ev[out[j - 1]].hour * 60 + a->ev[out[j - 1]].min) > (a->ev[i].hour * 60 + a->ev[i].min); j--) out[j] = out[j - 1];
		out[j] = (u8)i;
		n++;
	}
	return n;
}

static void build_items(struct app *a)
{
	struct sdk_date d = a->sel;
	u8 list[SDK_CAL_MAX];
	int day, k, n;
	a->nitems = 0;
	for (day = 0; day < (a->view == V_DAY ? 1 : AGENDA_DAYS) && a->nitems < AGENDA_MAX; day++) {
		n = day_events(a, &d, list, SDK_CAL_MAX);
		if (n || a->view == V_DAY) {
			if (a->view == V_AGENDA) { a->items[a->nitems].d = d; a->items[a->nitems].head = 1; a->nitems++; }
			for (k = 0; k < n && a->nitems < AGENDA_MAX; k++) {
				a->items[a->nitems].d = d; a->items[a->nitems].ev = list[k]; a->items[a->nitems].head = 0;
				a->nitems++;
			}
		}
		sdk_date_add(&d, 1);
	}
	if (a->cur >= a->nitems) a->cur = a->nitems - 1;
	if (a->cur < 0) a->cur = 0;
	while (a->cur < a->nitems - 1 && a->items[a->cur].head) a->cur++;
}

static void reload(struct app *a)
{
	a->n = sdk_cal_read(a->ev, a->scratch);
	if (a->view == V_AGENDA || a->view == V_DAY) build_items(a);
}

/* ---- drawing ---- */

static void put2(struct sdk_text *t, u32 v) { sdk_putc(t, (u16)('0' + v / 10 % 10)); sdk_putc(t, (u16)('0' + v % 10)); }

static void text_at(struct app *a, int x, int y, int w, struct sdk_text *t, u16 colour, u32 size)
{
	struct sdk_rect r = { (short)x, (short)y, (short)(x + w - 1), (short)(y + (int)size + 4) };
	a->api->text(&r, t->buf, sdk_len(t), colour, size);
}

static void box(struct app *a, int x, int y, int w, int h, u16 colour)
{
	struct sdk_rect r = { (short)x, (short)y, (short)(x + w - 1), (short)(y + h - 1) };
	a->api->fill(&r, colour);
}

static void date_text(struct sdk_text *t, const struct sdk_date *d, int with_wd)
{
	if (with_wd) { sdk_puts(t, wd[sdk_weekday(d)]); sdk_puts(t, " "); }
	sdk_putdec(t, d->d);
	sdk_puts(t, " ");
	sdk_puts(t, mon[(d->m - 1) % 12]);
}

static void header(struct app *a, struct sdk_text *t)
{
	static const char names[V_COUNT][8] = { "Agenda", "Day", "Week", "Month" };
	u16 b2[16];
	struct sdk_text v = SDK_TEXT(b2);
	box(a, a->c.left, a->c.top, 240, 22, SDK_RGB(25, 45, 85));
	text_at(a, a->c.left + 5, a->c.top + 2, 160, t, SDK_RGB(255, 255, 255), 16);
	sdk_puts(&v, names[a->view]);
	text_at(a, a->c.right - 62, a->c.top + 4, 60, &v, SDK_RGB(150, 190, 255), 13);
}

static void event_row(struct app *a, int y, const struct sdk_cal_event *e, int selected)
{
	u16 b[56];
	struct sdk_text t = SDK_TEXT(b);
	u32 i;
	if (selected) box(a, a->c.left, y, 240, ROW, SDK_RGB(45, 70, 120));
	box(a, a->c.left + 3, y + 3, 5, ROW - 6, a->tag_colour[tag_of(a, e)]);
	put2(&t, e->hour); sdk_puts(&t, ":"); put2(&t, e->min); sdk_puts(&t, "  ");
	for (i = 0; i < e->title_len; i++) sdk_putc(&t, e->title[i]);
	text_at(a, a->c.left + 12, y + 1, 226, &t, SDK_RGB(235, 240, 255), 14);
}

static void paint_list(struct app *a)
{
	u16 b[40];
	struct sdk_text t = SDK_TEXT(b);
	int rows = (a->c.bottom - a->c.top + 1 - 24 - 20) / ROW, i, y;
	if (a->view == V_DAY) date_text(&t, &a->sel, 1); else { sdk_puts(&t, "From "); date_text(&t, &a->sel, 0); }
	header(a, &t);
	if (a->cur < a->top) a->top = a->cur;
	if (a->cur >= a->top + rows) a->top = a->cur - rows + 1;
	if (a->top > 0 && a->items[a->top].head == 0 && a->cur - a->top < rows - 1) a->top--;
	y = a->c.top + 24;
	if (!a->nitems || (a->view == V_DAY && a->nitems == 0)) {
		t.n = 0; sdk_puts(&t, a->view == V_DAY ? "No events" : "No events in the next 4 weeks");
		text_at(a, a->c.left + 8, y + 10, 230, &t, SDK_RGB(160, 170, 190), 15);
	}
	for (i = a->top; i < a->nitems && i < a->top + rows; i++, y += ROW) {
		if (a->items[i].head) {
			t.n = 0;
			date_text(&t, &a->items[i].d, 1);
			if (!sdk_date_cmp(&a->items[i].d, &a->today)) sdk_puts(&t, "  (today)");
			box(a, a->c.left, y, 240, ROW, SDK_RGB(30, 30, 38));
			text_at(a, a->c.left + 4, y + 1, 236, &t, SDK_RGB(255, 210, 90), 14);
		} else {
			event_row(a, y, &a->ev[a->items[i].ev], i == a->cur);
		}
	}
	/* legend line: the selected event's tag */
	if (a->nitems && !a->items[a->cur].head) {
		const struct sdk_cal_event *e = &a->ev[a->items[a->cur].ev];
		static const char rep[5][8] = { "once", "daily", "weekly", "monthly", "yearly" };
		t.n = 0;
		sdk_puts(&t, "Tag: ");
		sdk_puts(&t, a->tag_name[tag_of(a, e)]);
		sdk_puts(&t, "   ");
		sdk_puts(&t, e->repeat < 5 ? rep[e->repeat] : "?");
		box(a, a->c.left, a->c.bottom - 18, 240, 19, SDK_RGB(20, 24, 32));
		text_at(a, a->c.left + 4, a->c.bottom - 17, 236, &t, a->tag_colour[tag_of(a, e)], 13);
	}
}

static void paint_week(struct app *a)
{
	u16 b[40];
	struct sdk_text t = SDK_TEXT(b);
	struct sdk_date d = a->sel;
	u8 list[SDK_CAL_MAX];
	int col, k, n, x, y, w = 34;
	sdk_date_add(&d, -(s32)((sdk_weekday(&a->sel) + 6) % 7));	/* Monday */
	sdk_puts(&t, "Week of "); date_text(&t, &d, 0);
	header(a, &t);
	for (col = 0; col < 7; col++, sdk_date_add(&d, 1)) {
		x = a->c.left + 1 + col * w;
		y = a->c.top + 24;
		box(a, x, y, w - 2, 30, !sdk_date_cmp(&d, &a->sel) ? SDK_RGB(60, 100, 170) :
		    !sdk_date_cmp(&d, &a->today) ? SDK_RGB(70, 60, 30) : SDK_RGB(28, 32, 44));
		t.n = 0; sdk_puts(&t, wd[sdk_weekday(&d)]);
		text_at(a, x + 2, y, w - 3, &t, SDK_RGB(180, 190, 210), 12);
		t.n = 0; sdk_putdec(&t, d.d);
		text_at(a, x + 2, y + 14, w - 3, &t, SDK_RGB(255, 255, 255), 13);
		n = day_events(a, &d, list, SDK_CAL_MAX);
		for (k = 0, y += 33; k < n && y + 34 <= a->c.bottom; k++, y += 36) {
			const struct sdk_cal_event *e = &a->ev[list[k]];
			u32 i;
			box(a, x, y, w - 2, 34, a->tag_colour[tag_of(a, e)]);
			t.n = 0; put2(&t, e->hour); put2(&t, e->min);
			text_at(a, x + 1, y, w - 2, &t, SDK_RGB(0, 0, 0), 11);
			t.n = 0;
			for (i = 0; i < e->title_len && i < 6; i++) sdk_putc(&t, e->title[i]);
			text_at(a, x + 1, y + 16, w - 2, &t, SDK_RGB(0, 0, 0), 11);
		}
	}
}

static void paint_month(struct app *a)
{
	u16 b[40];
	struct sdk_text t = SDK_TEXT(b);
	struct sdk_date d = { a->sel.y, a->sel.m, 1 };
	u8 list[SDK_CAL_MAX];
	int col, row, k, n, x, y, cw = 34, ch = 34;
	sdk_puts(&t, mon[(a->sel.m - 1) % 12]); sdk_puts(&t, " "); sdk_putdec(&t, a->sel.y);
	header(a, &t);
	for (col = 0; col < 7; col++) {
		t.n = 0; sdk_puts(&t, wd[(col + 1) % 7]);
		text_at(a, a->c.left + 1 + col * cw + 8, a->c.top + 23, cw, &t, SDK_RGB(150, 160, 180), 11);
	}
	col = (int)(sdk_weekday(&d) + 6) % 7;
	for (row = 0; d.m == a->sel.m; ) {
		x = a->c.left + 1 + col * cw;
		y = a->c.top + 38 + row * ch;
		box(a, x, y, cw - 2, ch - 2, !sdk_date_cmp(&d, &a->sel) ? SDK_RGB(60, 100, 170) :
		    !sdk_date_cmp(&d, &a->today) ? SDK_RGB(70, 60, 30) : SDK_RGB(28, 32, 44));
		t.n = 0; sdk_putdec(&t, d.d);
		text_at(a, x + 3, y + 1, cw - 4, &t, SDK_RGB(240, 240, 250), 13);
		n = day_events(a, &d, list, SDK_CAL_MAX);
		for (k = 0; k < n && k < 4; k++) box(a, x + 3 + k * 7, y + ch - 10, 5, 5, a->tag_colour[tag_of(a, &a->ev[list[k]])]);
		sdk_date_add(&d, 1);
		if (++col == 7) { col = 0; row++; }
	}
}

static void paint(struct app *a)
{
	a->api->client(&a->c);
	reload(a);				/* cheap (20 slots), and picks up changes made in the stock calendar */
	if (a->view == V_WEEK) paint_week(a);
	else if (a->view == V_MONTH) paint_month(a);
	else paint_list(a);
}

/* ---- keys ---- */

static void move_sel(struct app *a, s32 days) { sdk_date_add(&a->sel, days); a->cur = 0; a->top = 0; }

static int key(struct app *a, u32 arg)
{
	u32 code = SDK_KEY_CODE(arg), kind = SDK_KEY_KIND(arg);
	int digit = sdk_key_digit(code), list = a->view == V_AGENDA || a->view == V_DAY;
	if (kind != SDK_KEY_PRESS && kind != SDK_KEY_REPEAT) return code != 0x17;
	if (digit >= 1 && digit <= 4) { a->view = digit - 1; a->cur = a->top = 0; }
	else if (code == SDK_KEY_STAR) { a->view = (a->view + 1) % V_COUNT; a->cur = a->top = 0; }
	else if (digit == 0) { a->sel = a->today; a->cur = a->top = 0; }
	else if (code == SDK_KEY_HASH) { sdk_cal_open_stock(); return 1; }
	else if (code == SDK_KEY_CENTRE || code == SDK_KEY_OK) {
		if (list) { reload(a); if (a->nitems && !a->items[a->cur].head) next_tag(a, a->items[a->cur].ev); }
		else { a->view = V_DAY; a->cur = a->top = 0; }
	} else if (list && (code == SDK_KEY_UP || code == SDK_KEY_DOWN)) {
		int step = code == SDK_KEY_UP ? -1 : 1, i = a->cur + step;
		reload(a);
		while (i >= 0 && i < a->nitems && a->items[i].head) i += step;
		if (i >= 0 && i < a->nitems) a->cur = i;
	} else if (code == SDK_KEY_LEFT) move_sel(a, -1);
	else if (code == SDK_KEY_RIGHT) move_sel(a, 1);
	else if (code == SDK_KEY_UP) move_sel(a, -7);
	else if (code == SDK_KEY_DOWN) move_sel(a, 7);
	else return 0;
	if (list) build_items(a);
	a->api->redraw();
	return 1;
}

static int handler(void *ctx, u32 ev, u32 arg)
{
	struct app *a = ctx;
	switch (ev) {
	case SDK_EV_PAINT: paint(a); return 1;
	case SDK_EV_KEY: return key(a, arg);
	case SDK_EV_TIMER: a->api->redraw(); return 1;	/* refresh after the stock calendar was used */
	case SDK_EV_CLOSE: a->api->free(a); return 1;
	}
	return 0;
}

int app_main(const struct sdk_api *api, u32 win_id, u32 text_ctrl_id)
{
	struct app *a;
	u32 i;
	(void)win_id; (void)text_ctrl_id;
	if (api->version < 2) return 1;
	a = api->alloc(sizeof(*a));
	if (!a) return 2;
	for (i = 0; i < sizeof(*a); i++) ((u8 *)a)[i] = 0;
	a->api = api;
	sdk_today(&a->today);
	a->sel = a->today;
	load_tags(a);
	reload(a);
	api->set_handler(handler, a);
	api->timer(5000);
	return 0;
}
