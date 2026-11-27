/* App SDK for the Nokia 235 4G (TA-1614) stock OS - version 0.
 *
 * An app is a position-independent blob of Thumb code with a 32-byte header (an .APP file). The loader
 * (sdk/loader/loader.c, reached from a main-menu entry) reads it from the memory card, checks it, and
 * calls its entry point with a pointer to the API table below, the id of the window it opened for the
 * app, and the id of that window's text control.
 *
 * Rules for app code (v0):
 *   - compile with -fropi (read-only position independence): code and constant data are addressed
 *     relative to the program counter, so the app runs wherever it is loaded;
 *   - no writable global data (.data / .bss): use the stack, or api->alloc;
 *   - no static tables of pointers (they would need relocation);
 *   - strings for the UI are UTF-16 (u"..." literals); the text control copies them, so they only need
 *     to live for the duration of the call;
 *   - apps run inside the phone OS with full privileges: a crash restarts the phone. Build text with the
 *     bounds-checked helpers in sdk_text.h (INFO.APP v0 overran a stack buffer and did exactly that), and
 *     keep stack frames small (well under 1 KB; use api->alloc for big buffers) - app code runs on the
 *     stack of the phone's UI task.
 */
#ifndef SDK_H
#define SDK_H

typedef unsigned int u32;
typedef unsigned short u16;
typedef unsigned char u8;

#define SDK_API_VERSION 0

struct sdk_api {
	u32 version;			/* SDK_API_VERSION */
	u32 size;			/* sizeof(struct sdk_api) as the loader knows it */
	/* the window the loader opened for the app */
	u32 (*set_title)(u32 win_id, const u16 *wstr, u16 len, u32 flush);
	u32 (*set_text)(u32 ctrl_id, const u16 *wstr, u16 len, u32 update);
	/* memory (the stock allocator) */
	void *(*alloc)(u32 size);
	void (*free)(void *p);
};

/* the entry point every app provides; return 0 on success */
int app_main(const struct sdk_api *api, u32 win_id, u32 text_ctrl_id);

#define SDK_WLEN(s) ((u16)(sizeof(s) / sizeof((s)[0]) - 1))

/* .APP header (little-endian), written by tools/build_app.py */
#define SDK_APP_MAGIC 0x50504153u	/* "SAPP" */
struct sdk_app_header {
	u32 magic;
	u16 header_size;		/* 32 */
	u16 api_version;		/* the SDK_API_VERSION the app was built for */
	u32 code_size;			/* bytes of code after the header */
	u32 entry;			/* offset of app_main in the code, Thumb bit set */
	u32 crc32;			/* of the code (IEEE, as zlib.crc32) */
	u32 reserved[3];
};

#endif
