/* mocor recovery: SD card + FAT32 through fpdoom's sdio.c / microfat.c / fatfile.c (recovery/fp/) */
#include <stdint.h>
#include <string.h>
#include "fp/sdio.h"

#define FAT_READ_SYS if (sdio_read_block(sector, buf)) break;
#define FAT_WRITE_SYS if (sdio_write_block(sector, buf)) break;
#include "fp/microfat.h"
#include "fp/fatfile.h"
#include "sd.h"

static uint8_t fatbuf[1024] __attribute__((aligned(32)));
static int mounted;

extern void (*sdio_trace)(unsigned cmd, uint32_t arg);

int sd_mount(void (*status)(const char *), void (*trace)(unsigned, uint32_t)) {
	if (mounted) return 0;
	if (status) status("SD: controller init");
	sdio_init();
	if (status) status("SD: card init");
	sdio_trace = trace;
	if (sdcard_init()) { sdio_trace = 0; return -1; }
	if (status) status("SD: reading FAT");
	fatdata_glob.buf = fatbuf;
	if (fat_init(&fatdata_glob, 0)) { sdio_trace = 0; return -2; }
	sdio_trace = 0;
	mounted = 1;
	return 0;
}

void sd_set_trace(void (*trace)(unsigned, uint32_t)) { sdio_trace = trace; }

int sd_mkdir(const char *name) {
	unsigned c = fat_dir_clust(&fatdata_glob, name);
	if (c) return 0;
	c = fat_make_dir(&fatdata_glob, fatdata_glob.root, name);
	return c == FAT_CLUST_ERR ? -1 : 0;
}

int sd_exists(const char *path) {
	return fat_find_path(&fatdata_glob, path) != 0;
}

void *sd_create(const char *path) { return fat_fopen(path, "wb"); }

int sd_write(void *f, const void *data, uint32_t len) {
	return fat_fwrite(data, 1, len, f) == len ? 0 : -1;
}

int sd_close(void *f) {
	int r = fat_fclose(f);
	fat_flush_buf1(&fatdata_glob);
	fat_flush_buf2(&fatdata_glob);
	return r;
}

void *sd_open(const char *path) { return fat_fopen(path, "rb"); }

int sd_read(void *f, void *data, uint32_t len) {
	return fat_fread(data, 1, len, f) == len ? 0 : -1;
}

uint32_t sd_size(void *f) { return ((fatfile_t *)f)->size; }

int sd_seek(void *f, uint32_t pos) { return fat_fseek(f, pos, 0); }

typedef struct { sd_list_cb cb; void *data; } list_ctx;

static int list_cb(void *d, fat_entry_t *p, const char *name) {
	list_ctx *c = d;
	if (p->entry.attr & (FAT_ATTR_DIR | FAT_ATTR_VOL)) return 0;
	return c->cb(c->data, name, p->entry.size);
}

int sd_list(const char *dir, sd_list_cb cb, void *data) {
	list_ctx c = { cb, data };
	unsigned clust = fat_dir_clust(&fatdata_glob, dir);
	if (!clust) return -1;
	fat_enum_name(&fatdata_glob, clust, list_cb, &c);
	return 0;
}
