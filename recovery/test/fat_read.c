/* PC test: directory listing + seek + read with the fpdoom FAT code (the restore path of mocor recovery).
 * usage: fat_read IMAGE   (after fat_sim wrote MOCOR/NAND0001.BIN with its test pattern) */
#include <stdio.h>
#include <stdlib.h>
#include <stdint.h>
#include <string.h>
#include <unistd.h>
#include <fcntl.h>

static int fd;
static int rd(uint32_t s, uint8_t *b) { return pread(fd, b, 512, (off_t)s * 512) != 512; }
#define FAT_READ_SYS if (rd(sector, buf)) break;
#define FAT_WRITE_SYS break;
#include "../fp/microfat.h"
#include "../fp/fatfile.h"

static uint8_t fatbuf[1024];
static int cb(void *d, fat_entry_t *p, const char *name) {
	(void)d; printf("  %-20s attr %02x size %u\n", name, p->entry.attr, p->entry.size); return 0;
}

int main(int argc, char **argv) {
	static uint8_t blk[135168], want[135168];
	unsigned i, b, bad = 0; fatfile_t *f;
	(void)argc;
	fd = open(argv[1], O_RDONLY);
	fatdata_glob.buf = fatbuf;
	if (fat_init(&fatdata_glob, 0)) return 1;
	printf("MOCOR/:\n");
	fat_enum_name(&fatdata_glob, fat_dir_clust(&fatdata_glob, "MOCOR"), cb, 0);
	f = fat_fopen("MOCOR/NAND0001.BIN", "rb");
	if (!f) { printf("open failed\n"); return 1; }
	for (i = 0; i < sizeof(want); i++) want[i] = i * 7;
	if (fat_fseek(f, 445 * 135168, 0)) { printf("seek failed\n"); return 1; }
	for (b = 445; b < 605; b++) {
		if (fat_fread(blk, 1, sizeof(blk), f) != sizeof(blk)) { printf("read failed at %u\n", b); return 1; }
		if (memcmp(blk, want, sizeof(blk))) bad++;
	}
	printf("read blocks 445..604 after seek: %u wrong\n", bad);
	return bad != 0;
}
