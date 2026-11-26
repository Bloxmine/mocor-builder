/* PC test for the SD/FAT path of mocor recovery: the same fpdoom FAT code (../fp) on a disk image.
 * usage: fat_sim IMAGE [MB_TO_WRITE]   (IMAGE: an MBR disk image with a FAT32 first partition) */
#define _GNU_SOURCE
#include <stdio.h>
#include <stdlib.h>
#include <stdint.h>
#include <string.h>
#include <unistd.h>
#include <fcntl.h>
#include <time.h>

static int fd;
static long nread, nwrite;
static int rd(uint32_t s, uint8_t *b) { nread++; return pread(fd, b, 512, (off_t)s * 512) != 512; }
static int wr(uint32_t s, uint8_t *b) { nwrite++; return pwrite(fd, b, 512, (off_t)s * 512) != 512; }

#define FAT_READ_SYS if (rd(sector, buf)) break;
#define FAT_WRITE_SYS if (wr(sector, buf)) break;
#include "../fp/microfat.h"
#include "../fp/fatfile.h"

static uint8_t fatbuf[1024];

static void stage(const char *s) {
	static clock_t t0; clock_t t = clock();
	if (t0) fprintf(stderr, "   (%.2f s, reads %ld, writes %ld)\n", (double)(t - t0) / CLOCKS_PER_SEC, nread, nwrite);
	t0 = t; nread = nwrite = 0;
	if (s) fprintf(stderr, "%s\n", s);
}

int main(int argc, char **argv) {
	fatfile_t *f; char name[32]; unsigned i, mb = argc > 2 ? atoi(argv[2]) : 135;
	static uint8_t blk[135168];
	fd = open(argv[1], O_RDWR);
	if (fd < 0) return 1;
	stage("fat_init");
	fatdata_glob.buf = fatbuf;
	if (fat_init(&fatdata_glob, 0)) { fprintf(stderr, "fat_init failed\n"); return 1; }
	fprintf(stderr, "   csize %u cnum %u fat1 %u data %u root %u\n", fatdata_glob.csize, fatdata_glob.cnum,
		fatdata_glob.fat1, fatdata_glob.data_seg, fatdata_glob.root);
	stage("mkdir MOCOR");
	if (!fat_dir_clust(&fatdata_glob, "MOCOR") &&
	    fat_make_dir(&fatdata_glob, fatdata_glob.root, "MOCOR") == FAT_CLUST_ERR) { fprintf(stderr, "mkdir failed\n"); return 1; }
	stage("find free name");
	for (i = 1; i < 10000; i++) { sprintf(name, "MOCOR/NAND%04u.BIN", i); if (!fat_find_path(&fatdata_glob, name)) break; }
	stage("create"); fprintf(stderr, "   %s\n", name);
	f = fat_fopen(name, "wb");
	if (!f) { fprintf(stderr, "create failed\n"); return 1; }
	stage("write");
	for (i = 0; i < sizeof(blk); i++) blk[i] = i * 7;
	for (i = 0; (uint64_t)i * sizeof(blk) < (uint64_t)mb << 20; i++)
		if (fat_fwrite(blk, 1, sizeof(blk), f) != sizeof(blk)) { fprintf(stderr, "write failed at %u\n", i); break; }
	stage("close");
	fat_fclose(f); fat_flush_buf1(&fatdata_glob); fat_flush_buf2(&fatdata_glob);
	stage(NULL);
	return 0;
}
