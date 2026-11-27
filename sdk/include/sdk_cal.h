/* The stock calendar's events, for SDK apps (header only; read-only).
 *
 * The phone's alarm/schedule service keeps the calendar's events in slots 10-29 (NOTES.md "Stock app
 * mods: the calendar", decoded from calprobe's dump). This header reads them with the firmware's own
 * functions, gives today's date, works out on which days an event happens (repeat rules), and can
 * open the stock calendar - which stays the place to add, change and delete events, so reminders keep
 * working through the alarm service.
 *
 * Firmware: Nokia 235 4G TA-1614 MMI (these addresses are specific to it).
 *   slot entry(id) 0x88308c30   read_event(id, out[0x344]) 0x88309430   TM_GetSysDate veneer 0x880d7648 (ARM)
 *   stock calendar's entry (opens its month view) 0x882ea078
 * Event record (0x344 bytes): +0 valid, +4 u32 record number, +8 type (4 = calendar), +0xe u16 year,
 * u8 month, u8 day, u8 hour, u8 minute (first occurrence), +0x14 u16 year, u8 month, u8 day (start of the
 * repeat), +0x1e u16 year, u8 month, u8 day (end; 2099-12-31 = forever), +0x24 u32 repeat (0 once,
 * 1 daily, 2 weekly; 3 monthly and 4 yearly assumed), +0x28 u8 weekdays (bit 0 = Sunday),
 * +0x34 u16 title length, +0x36 UTF-16 title.
 * In the browser simulator (wasm) the events are samples and "today" is 2026-11-28.
 */
#ifndef SDK_CAL_H
#define SDK_CAL_H
#include "sdk.h"

struct sdk_date { u16 y; u8 m, d; };

struct sdk_cal_event {
	u8 slot, repeat, wdays, hour, min, title_len;
	struct sdk_date start, end;
	u32 record;
	u16 title[40];
};

#define SDK_CAL_MAX 20
#define SDK_CAL_SCRATCH 0x344
enum { SDK_REPEAT_ONCE = 0, SDK_REPEAT_DAILY = 1, SDK_REPEAT_WEEKLY = 2, SDK_REPEAT_MONTHLY = 3, SDK_REPEAT_YEARLY = 4 };

/* ---- dates ---- */
static inline int sdk_leap(u32 y) { return (y % 4 == 0 && y % 100 != 0) || y % 400 == 0; }
static inline u32 sdk_days_in_month(u32 y, u32 m)
{
	static const u8 n[12] = { 31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31 };
	return m == 2 && sdk_leap(y) ? 29 : n[(m - 1) % 12];
}
/* days since 2000-01-01 (a Saturday) */
static inline s32 sdk_day_number(const struct sdk_date *d)
{
	s32 n = 0;
	u32 y, m;
	for (y = 2000; y < d->y; y++) n += sdk_leap(y) ? 366 : 365;
	for (m = 1; m < d->m; m++) n += (s32)sdk_days_in_month(d->y, m);
	return n + d->d - 1;
}
static inline u32 sdk_weekday(const struct sdk_date *d) { return (u32)(sdk_day_number(d) + 6) % 7; }	/* 0 = Sunday */
static inline int sdk_date_cmp(const struct sdk_date *a, const struct sdk_date *b)
{
	if (a->y != b->y) return a->y < b->y ? -1 : 1;
	if (a->m != b->m) return a->m < b->m ? -1 : 1;
	return a->d < b->d ? -1 : a->d > b->d;
}
static inline void sdk_date_add(struct sdk_date *d, s32 days)
{
	while (days > 0) {
		if (++d->d > sdk_days_in_month(d->y, d->m)) { d->d = 1; if (++d->m > 12) { d->m = 1; d->y++; } }
		days--;
	}
	while (days < 0) {
		if (--d->d == 0) { if (--d->m == 0) { d->m = 12; d->y--; } d->d = (u8)sdk_days_in_month(d->y, d->m); }
		days++;
	}
}

/* does the event happen on that day? */
static inline int sdk_cal_occurs(const struct sdk_cal_event *e, const struct sdk_date *d)
{
	if (sdk_date_cmp(d, &e->start) < 0 || sdk_date_cmp(d, &e->end) > 0) return 0;
	switch (e->repeat) {
	case SDK_REPEAT_DAILY: return 1;
	case SDK_REPEAT_WEEKLY: return e->wdays >> sdk_weekday(d) & 1;
	case SDK_REPEAT_MONTHLY: return d->d == e->start.d;
	case SDK_REPEAT_YEARLY: return d->m == e->start.m && d->d == e->start.d;
	default: return sdk_date_cmp(d, &e->start) == 0;
	}
}

#ifndef __wasm__
#define SDK_CAL__ENTRY ((const u8 *(*)(u32 id))0x88308c31)
#define SDK_CAL__READ ((void (*)(u32 id, void *out))0x88309431)
#define SDK_CAL__TODAY ((void (*)(void *date))0x880d7648)		/* ARM veneer to TM_GetSysDate */
#define SDK_CAL__OPEN ((void (*)(void))0x882ea079)

static inline void sdk_today(struct sdk_date *t)
{
	u8 b[8] = { 0 };				/* SCI_DATE_T: u8 day, u8 month, u16 year, u8 weekday */
	SDK_CAL__TODAY(b);
	t->d = b[0]; t->m = b[1]; t->y = (u16)(b[2] | b[3] << 8);
}

static inline void sdk_cal_open_stock(void) { SDK_CAL__OPEN(); }

/* read all events (slots 10-29) into ev[SDK_CAL_MAX]; scratch: SDK_CAL_SCRATCH bytes. Returns the count. */
static inline int sdk_cal_read(struct sdk_cal_event *ev, u8 *scratch)
{
	int n = 0;
	u32 id, i;
	for (id = 10; id < 30; id++) {
		const u8 *fe = SDK_CAL__ENTRY(id);
		struct sdk_cal_event *e = &ev[n];
		const u8 *r = scratch;
		if (!fe || !fe[0] || fe[8] != 4) continue;
		SDK_CAL__READ(id, scratch);
		e->slot = (u8)id;
		e->record = (u32)(r[4] | r[5] << 8 | r[6] << 16 | (u32)r[7] << 24);
		e->hour = r[0x12]; e->min = r[0x13];
		e->start.y = (u16)(r[0x14] | r[0x15] << 8); e->start.m = r[0x16]; e->start.d = r[0x17];
		if (!e->start.y) { e->start.y = (u16)(r[0xe] | r[0xf] << 8); e->start.m = r[0x10]; e->start.d = r[0x11]; }
		e->end.y = (u16)(r[0x1e] | r[0x1f] << 8); e->end.m = r[0x20]; e->end.d = r[0x21];
		if (!e->end.y) e->end = e->start;
		e->repeat = r[0x24];
		e->wdays = r[0x28];
		e->title_len = (u8)(r[0x34] > 40 ? 40 : r[0x34]);
		for (i = 0; i < e->title_len; i++) e->title[i] = (u16)(r[0x36 + 2 * i] | r[0x37 + 2 * i] << 8);
		n++;
	}
	return n;
}
#else
/* browser simulator: today and three sample events (the ones used to decode the format) */
static inline void sdk_today(struct sdk_date *t) { t->y = 2026; t->m = 11; t->d = 28; }
static inline void sdk_cal_open_stock(void) {}
static inline int sdk_cal_read(struct sdk_cal_event *ev, u8 *scratch)
{
	static const u16 t1[] = u"Test one", t2[] = u"Weekly two", t3[] = u"Daily three";
	static const u8 f[3][12] = {		/* hour, min, repeat, wdays, start y-2000, m, d, end y-2000, m, d, slot, len */
		{ 10, 15, 0, 0x3e, 26, 11, 28, 26, 11, 28, 10, 8 },
		{ 18, 30, 2, 0x04, 26, 12, 1, 99, 12, 31, 11, 10 },
		{ 9, 0, 1, 0x3e, 26, 11, 30, 99, 12, 31, 12, 11 },
	};
	int k;
	u32 i;
	(void)scratch;
	for (k = 0; k < 3; k++) {
		struct sdk_cal_event *e = &ev[k];
		const u16 *t = k == 0 ? t1 : k == 1 ? t2 : t3;
		e->hour = f[k][0]; e->min = f[k][1]; e->repeat = f[k][2]; e->wdays = f[k][3];
		e->start.y = (u16)(2000 + f[k][4]); e->start.m = f[k][5]; e->start.d = f[k][6];
		e->end.y = (u16)(2000 + f[k][7]); e->end.m = f[k][8]; e->end.d = f[k][9];
		e->slot = f[k][10]; e->record = 7u + (u32)k; e->title_len = f[k][11];
		for (i = 0; i < e->title_len; i++) e->title[i] = t[i];
	}
	return 3;
}
#endif

#endif
