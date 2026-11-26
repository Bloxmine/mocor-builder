/* mocor recovery: SD card (FAT32), see sd.c */
#ifndef SD_H
#define SD_H
#include <stdint.h>
/* 0 = ok, -1 no card / init failed, -2 no FAT32; status/trace (may be 0) show progress */
int sd_mount(void (*status)(const char *), void (*trace)(unsigned cmd, uint32_t arg));
void sd_set_trace(void (*trace)(unsigned cmd, uint32_t arg));
int sd_mkdir(const char *name);		/* in the root directory; 0 if it exists or was made */
int sd_exists(const char *path);
void *sd_create(const char *path);	/* 8.3 names; directories must exist */
int sd_write(void *f, const void *data, uint32_t len);
int sd_close(void *f);
#endif
