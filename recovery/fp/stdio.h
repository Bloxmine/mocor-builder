/* shim for freestanding builds (mocor recovery) */
#ifndef STDIO_H_SHIM
#define STDIO_H_SHIM
#define SEEK_SET 0
#define SEEK_CUR 1
#define SEEK_END 2
#define fprintf(...) ((void)0)
#define printf(...) ((void)0)
#define EOF (-1)
#endif
