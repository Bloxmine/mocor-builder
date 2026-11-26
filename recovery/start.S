@ mocor recovery: image header and entry.
@ The image is linked at 0x80100000 (where boot0 loads the payload) with a DHTB header; boot0 (and the
@ FDL1 over USB) jump to +0x200 in ARM state, MMU and caches off.
@ 0x100: blob table, filled in by tools/build_recovery.py:
@   "MRCV", count, then count x { tag (4 chars), offset from the image start, length }

	.syntax unified
	.section .head, "ax"
	.arm
	.global _start
_start:
	.ascii	"DHTB"
	.long	1
	.org	_start + 0x30
	.long	0			@ image size - 0x200 (filled in by the build)
	.org	_start + 0x100
	.global	blob_table
blob_table:
	.org	_start + 0x200
entry:
	msr	cpsr_c, #0xd3		@ SVC mode, IRQ/FIQ masked
	ldr	sp, =0x80f00000		@ stack in DRAM, far from the image, BSS (0x80400000) and IRAM
	ldr	r0, =_bss_start
	ldr	r1, =_bss_end
	mov	r2, #0
1:	cmp	r0, r1
	strlo	r2, [r0], #4
	blo	1b
	ldr	r3, =main
	blx	r3
2:	b	2b
	.ltorg
