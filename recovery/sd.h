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
void *sd_open(const char *path);		/* read */
int sd_read(void *f, void *data, uint32_t len);	/* 0 = all read */
uint32_t sd_size(void *f);
int sd_seek(void *f, uint32_t pos);
/* lists the files in a directory (long names); the callback returns nonzero to stop */
typedef int (*sd_list_cb)(void *data, const char *name, uint32_t size);
int sd_list(const char *dir, sd_list_cb cb, void *data);
#endif
