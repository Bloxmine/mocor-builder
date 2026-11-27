/* Bounds-checked UTF-16 text building for SDK apps (header only, compiled into each app).
 *
 * Apps run inside the phone OS with full privileges: overrunning a stack buffer overwrites the saved
 * return address and the phone restarts (INFO.APP v0 did exactly that - 221 characters into 200). Build
 * text through these helpers instead of hand-written loops: they never write past cap - 1 and always
 * leave the text NUL-terminated.
 *
 *   u16 buf[128];
 *   struct sdk_text t = SDK_TEXT(buf);
 *   sdk_puts(&t, "Loaded at "); sdk_puthex(&t, addr);
 *   api->set_text(ctrl, t.buf, sdk_len(&t), 0);
 */
#ifndef SDK_TEXT_H
#define SDK_TEXT_H
#include "sdk.h"

struct sdk_text {
	u16 *buf;
	u32 cap;			/* in characters, including the terminator */
	u32 n;
};

#define SDK_TEXT(array) ((struct sdk_text){ (array), sizeof(array) / sizeof((array)[0]), 0 })

static inline void sdk_putc(struct sdk_text *t, u16 c)
{
	if (t->n + 1 < t->cap) t->buf[t->n++] = c;
	t->buf[t->n] = 0;
}

static inline void sdk_puts(struct sdk_text *t, const char *s)		/* ASCII / Latin-1 */
{
	while (*s) sdk_putc(t, (u8)*s++);
}

static inline void sdk_putw(struct sdk_text *t, const u16 *s)		/* UTF-16 */
{
	while (*s) sdk_putc(t, *s++);
}

static inline void sdk_puthex(struct sdk_text *t, u32 v)
{
	int i;
	sdk_puts(t, "0x");
	for (i = 28; i >= 0; i -= 4) {
		u32 d = v >> i & 15;
		sdk_putc(t, (u16)(d < 10 ? '0' + d : 'a' + d - 10));
	}
}

static inline void sdk_putdec(struct sdk_text *t, u32 v)
{
	char d[10];
	int i = 0;
	do d[i++] = (char)('0' + v % 10); while (v /= 10);
	while (i) sdk_putc(t, (u16)d[--i]);
}

static inline u16 sdk_len(const struct sdk_text *t) { return (u16)t->n; }

#endif
