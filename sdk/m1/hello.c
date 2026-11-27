/* App SDK, milestone M1: a window of our own inside the stock MOCOR / Series 30+ OS.
 *
 * A main-menu row's handler (void handler(void)) is pointed at hello_open(), which opens a window
 * described by a static window table, the same way the stock apps do. The message handler leaves
 * every message to the framework (returns "not handled"), so MOCOR draws the title and softkeys
 * itself; the red key returns to the home screen. No drawing, file or message-ID knowledge is
 * needed yet - this only proves that our code runs inside the stock OS.
 *
 * Stock addresses (firmware of the Nokia 235 4G TA-1614, see NOTES.md "App SDK, M0"):
 *   MMK_CreateWin(win_table, add_data)   0x885644e0 (Thumb)
 * Window table: tag/value pairs ending in 0xf030; f001 handler, f002 window id, f021 title,
 * f020 softkeys (left, middle, right). Handlers return 1 = handled, 0 = not handled. */

typedef unsigned int u32;

#define MMK_CreateWin ((u32 (*)(const u32 *table, void *add_data))0x885644e1)

#define WIN_ID    0x00150022u	/* Torch's main window id: a real, registered id of an app that is
				   hidden from the menu, so nothing else should have it open */
#define TXT_HELLO 0x40000813u	/* "HELLO" */
#define TXT_NONE  0x40000001u	/* "" */
#define TXT_BACK  0x40000012u	/* "Back" */

static u32 hello_msg(u32 win_id, u32 msg_id, void *param)
{
	(void)win_id; (void)msg_id; (void)param;
	return 0;			/* not handled: the framework does its default */
}

static const u32 hello_win[] = {
	0xf001, (u32)hello_msg,
	0xf002, WIN_ID,
	0xf021, TXT_HELLO,
	0xf020, TXT_NONE, TXT_NONE, TXT_BACK,
	0xf030,
};

/* the menu row's handler: first in the image, so it sits at the link address */
__attribute__((section(".entry"), used))
void hello_open(void)
{
	MMK_CreateWin(hello_win, 0);
}
