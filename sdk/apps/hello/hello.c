/* The first SDK app: loaded from the memory card by the loader, it fills the window it is given. */
#include "sdk.h"

int app_main(const struct sdk_api *api, u32 win_id, u32 text_ctrl_id)
{
	static const u16 title[] = u"Loaded from SD";
	static const u16 text[] = u"This app was read from E:\\APPS\\HELLO.APP on the memory card, "
				  u"loaded into RAM and started by the SDK loader.\n\n"
				  u"It talks to the phone only through the SDK's API table.\n\n"
				  u"Press Back to return to the list.";
	if (api->version != SDK_API_VERSION)
		return 1;
	api->set_title(win_id, title, SDK_WLEN(title), 0);
	api->set_text(text_ctrl_id, text, SDK_WLEN(text), 0);
	return 0;
}
