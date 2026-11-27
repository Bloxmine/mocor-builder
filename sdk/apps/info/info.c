/* Second SDK app: reports where the loader put it and which API it was given. */
#include "sdk.h"

static u16 *put(u16 *p, const char *s) { while (*s) *p++ = (u8)*s++; return p; }

static u16 *put_hex(u16 *p, u32 v)
{
	int i;
	p = put(p, "0x");
	for (i = 28; i >= 0; i -= 4) {
		u32 d = v >> i & 15;
		*p++ = (u16)(d < 10 ? '0' + d : 'a' + d - 10);
	}
	return p;
}

int app_main(const struct sdk_api *api, u32 win_id, u32 text_ctrl_id)
{
	static const u16 title[] = u"App info";
	u16 buf[200], *p = buf;
	/* with -fropi this address is computed from the program counter: it is where the code runs */
	p = put(p, "This app is running at\n");
	p = put_hex(p, (u32)app_main & ~1u);
	p = put(p, "\n(a heap address chosen by the loader - the same file works anywhere).\n\nAPI version ");
	p = put_hex(p, api->version);
	p = put(p, ", table size ");
	p = put_hex(p, api->size);
	p = put(p, "\nWindow ");
	p = put_hex(p, win_id);
	p = put(p, ", text control ");
	p = put_hex(p, text_ctrl_id);
	p = put(p, "\n\nBack returns to the list.");
	*p = 0;
	api->set_title(win_id, title, SDK_WLEN(title), 0);
	api->set_text(text_ctrl_id, buf, (u16)(p - buf), 0);
	return 0;
}
