/* Second SDK app: reports where the loader put it and which API it was given.
 * v0 wrote 221 characters into a 200-character stack buffer and restarted the phone; text is now built
 * with the bounds-checked helpers from sdk_text.h. */
#include "sdk.h"
#include "sdk_text.h"

int app_main(const struct sdk_api *api, u32 win_id, u32 text_ctrl_id)
{
	static const u16 title[] = u"App info";
	u16 buf[256];
	struct sdk_text t = SDK_TEXT(buf);

	/* with -fropi this address is computed from the program counter: it is where the code runs */
	sdk_puts(&t, "This app is running at\n");
	sdk_puthex(&t, (u32)app_main & ~1u);
	sdk_puts(&t, "\n(a heap address chosen by the loader - the same file works anywhere).\n\nAPI version ");
	sdk_putdec(&t, api->version);
	sdk_puts(&t, ", table size ");
	sdk_putdec(&t, api->size);
	sdk_puts(&t, " bytes\nWindow ");
	sdk_puthex(&t, win_id);
	sdk_puts(&t, ", text control ");
	sdk_puthex(&t, text_ctrl_id);
	sdk_puts(&t, "\n\nBack returns to the list.");

	api->set_title(win_id, title, SDK_WLEN(title), 0);
	api->set_text(text_ctrl_id, t.buf, sdk_len(&t), 0);
	return 0;
}
