/* mocor recovery: read-only SPI-NAND (see nand.c) */
#ifndef NAND_H
#define NAND_H
#include <stdint.h>

#define NAND_BLOCKS 1024			/* 1 Gbit: 1024 blocks x 64 pages x 2048 bytes */
#define NAND_PAGES_PER_BLOCK 64
#define NAND_PAGE 2048
#define NAND_SPARE 64

int nand_read_page(uint32_t page, uint8_t *main, uint8_t *spare, int cfg_b0);

#endif
