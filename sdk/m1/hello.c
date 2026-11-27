/* App SDK, milestone M1: a window of our own inside the stock MOCOR / Series 30+ OS.
 *
 * A main-menu row's handler (void handler(void)) is pointed at hello_open(), which opens a window
 * described by a static window table, the same way the stock apps do.
 *
 * History (hardware, 2026-11-27):
 *   M1   handler answered "not handled" to everything: the window opened (title HELLO, softkey Back),
 *        but nothing painted the background (menu icons stayed visible) and nothing closed it.
 *   M1.1 close on cancel, as Torch's handler does: works.
 *   M1.2 (this) copies the stock "Help" window: a text control (tag 0xf008) fills the window, and on
 *        open we set our own title and text from UTF-16 strings in our code, then focus the control.
 *
 * Stock addresses (firmware of the Nokia 235 4G TA-1614, see NOTES.md "App SDK"), all Thumb:
 *   MMK_CreateWin(win_table, add_data)        0x885644e0   661 sites with a window table
 *   MMK_CloseWin(win_id)                      0x880e75ae   2917 sites; Torch and Help, on cancel
 *   set_active_control(win_id, ctrl_id)       0x88a0af24   1044 sites; Help, on open
 *   set_title(win_id, wstr, len, flush)       0x88a0ddc4   65 sites; Help, on open
 *   text_set_string(ctrl_id, wstr, len, upd)  0x880d8ca8   146 sites; Help, on open
 * Window table: tag/value pairs ending in 0xf030; f001 handler, f002 window id, f021 title,
 * f008 text control (1 value: control id), f020 softkeys (left, middle, right).
 * Messages: 0xf021 open; 0xe002 / 0xfa17 cancel; 0xf025 full paint. Handlers return 1 = handled. */

typedef unsigned int u32;
typedef unsigned short u16;

#define MMK_CreateWin   ((u32 (*)(const u32 *table, void *add_data))0x885644e1)
#define MMK_CloseWin    ((u32 (*)(u32 win_id))0x880e75af)
#define set_active_ctrl ((u32 (*)(u32 win_id, u32 ctrl_id))0x88a0af25)
#define set_title       ((u32 (*)(u32 win_id, const u16 *wstr, u16 len, u32 flush))0x88a0ddc5)
#define text_set_string ((u32 (*)(u32 ctrl_id, const u16 *wstr, u16 len, u32 update))0x880d8ca9)

#define MSG_OPEN_WINDOW    0xf021u
#define MSG_CANCEL_SOFTKEY 0xe002u
#define MSG_CANCEL_KEY     0xfa17u

#define WIN_ID    0x00150022u	/* Torch's main window id (Torch is hidden from the menu) */
#define CTRL_TEXT 0x0008002eu	/* the stock Help window's text control id */
#define TXT_HELLO 0x40000813u	/* "HELLO" - initial title, replaced on open */
#define TXT_NONE  0x40000001u	/* "" */
#define TXT_BACK  0x40000012u	/* "Back" */

#define WLEN(s) ((u16)(sizeof(s) / sizeof((s)[0]) - 1))

static const u16 title[] = u"Hello, SDK";
static const u16 text[] = u"This window is our own code, running inside the stock phone OS.\n\n"
			  u"It was started from the main menu and draws with the phone's own text control.\n\n"
			  u"Press Back to close it.";

static u32 hello_msg(u32 win_id, u32 msg_id, void *param)
{
	(void)param;
	switch (msg_id) {
	case MSG_OPEN_WINDOW:
		set_title(win_id, title, WLEN(title), 0);
		text_set_string(CTRL_TEXT, text, WLEN(text), 0);
		set_active_ctrl(win_id, CTRL_TEXT);
		return 1;
	case MSG_CANCEL_SOFTKEY:
	case MSG_CANCEL_KEY:
		MMK_CloseWin(win_id);
		return 1;
	}
	return 0;			/* not handled: the framework does its default */
}

static const u32 hello_win[] = {
	0xf001, (u32)hello_msg,
	0xf002, WIN_ID,
	0xf021, TXT_HELLO,
	0xf008, CTRL_TEXT,
	0xf020, TXT_NONE, TXT_NONE, TXT_BACK,
	0xf030,
};

/* the menu row's handler: first in the image, so it sits at the link address */
__attribute__((section(".entry"), used))
void hello_open(void)
{
	MMK_CreateWin(hello_win, 0);
}
