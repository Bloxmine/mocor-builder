/* mocor recovery: read-only SPI-NAND (see nand.c) */
#ifndef NAND_H
#define NAND_H
#include <stdint.h>

#define NAND_BLOCKS 1024			/* 1 Gbit: 1024 blocks x 64 pages x 2048 bytes */
#define NAND_PAGES_PER_BLOCK 64
#define NAND_PAGE 2048
#define NAND_SPARE 64

/* writing is limited to the resource partition (MMIRes 445..636) without the boot-menu payload (605..) */
#define NAND_WR_FIRST 445
#define NAND_WR_LAST 604

int nand_read_page(uint32_t page, uint8_t *main, uint8_t *spare, int cfg_b0);
/* 0 ok, -1 timeout, -2 block not allowed, -3 bad block, -4 erase failed, -5 program failed */
int nand_erase_block(uint32_t block);
int nand_program_page(uint32_t page, const uint8_t *data);	/* 2048 data + 64 spare, raw */

#endif
