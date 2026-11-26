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
	mov	r0, #0
	mcr	p15, 0, r0, c7, c5, 0	@ invalidate the I-cache
	mrc	p15, 0, r0, c1, c0, 0
	orr	r0, r0, #0x1000		@ I-cache on (MMU and D-cache stay off: DMA needs no cache maintenance)
	mcr	p15, 0, r0, c1, c0, 0
	isb
	ldr	r0, =mem_jmp		@ the probe guard must read as off before the vectors go live
	mov	r1, #0			@ (BSS is cleared below, but a fault during that clear must still
	str	r1, [r0, #8]		@  reach the crash screen, not long-jump into uninitialised state)
	ldr	r0, =vectors		@ our own exception vectors (crash screen instead of a silent hang)
	mcr	p15, 0, r0, c12, c0, 0	@ VBAR
	mrc	p15, 0, r0, c1, c0, 0
	bic	r0, r0, #0x2000		@ SCTLR.V = 0: use VBAR, not the boot ROM's high vectors
	mcr	p15, 0, r0, c1, c0, 0
	isb
	msr	cpsr_c, #0xd7		@ abort mode stack
	ldr	sp, =0x80e00000
	msr	cpsr_c, #0xdb		@ undefined mode stack
	ldr	sp, =0x80e00000
	msr	cpsr_c, #0xd3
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

	.p2align 5
vectors:
	b	.			@ reset
	b	und_h
	b	.			@ svc
	b	pabt_h
	b	dabt_h
	b	.
	b	.			@ irq (masked)
	b	.			@ fiq (masked)
und_h:	mov	r0, #1
	b	fault_common
pabt_h:	mov	r0, #2
	b	fault_common

	@ Data abort. While mem_guarded() has the guard set (the DRAM size probe), an abort is expected:
	@ long-jump back into the guarded call instead of showing the crash screen. Skipping the faulting
	@ instruction is not safe here, because Thumb instructions are 2 or 4 bytes wide.
dabt_h:
	ldr	sp, =0x80e00000		@ fresh abort stack: the probe may fault more than once
	ldr	r0, =mem_jmp
	ldr	r1, [r0, #8]		@ guard active?
	cmp	r1, #0
	beq	1f
	mov	r1, #0
	str	r1, [r0, #8]		@ one-shot: mem_guarded() re-arms it
	ldr	r1, [r0, #4]		@ resume address (bit 0 = Thumb)
	ldr	r2, [r0]		@ saved SVC stack pointer
	dsb
	msr	cpsr_c, #0xd3		@ back to SVC mode (sp is banked, so restore it there)
	mov	sp, r2
	bx	r1
1:	mov	r0, #3
fault_common:
	mov	r1, lr
	mrc	p15, 0, r2, c6, c0, 0	@ DFAR
	mrc	p15, 0, r3, c5, c0, 0	@ DFSR
	ldr	r12, =fault
	blx	r12
	b	.
	.ltorg

	@ int mem_guarded(void (*fn)(void *), void *arg)
	@ Calls fn(arg) with data aborts caught. Returns 0 if it finished, 1 if it faulted.
	@ Used only by the DRAM size probe, which deliberately touches addresses that may not decode.
	.thumb
	.p2align 2
	.global	mem_guarded
	.type	mem_guarded, %function
	.thumb_func
mem_guarded:
	push	{r4-r11, lr}
	ldr	r2, =mem_jmp
	mov	r3, sp
	str	r3, [r2]		@ [0] = sp to restore
	ldr	r3, =mem_abort_ret
	orr	r3, r3, #1		@ resume in Thumb state
	str	r3, [r2, #4]		@ [1] = resume address
	movs	r3, #1
	str	r3, [r2, #8]		@ [2] = guard armed
	dsb
	mov	r3, r0
	mov	r0, r1
	blx	r3
	movs	r0, #0
mem_done:
	ldr	r2, =mem_jmp
	movs	r3, #0
	str	r3, [r2, #8]		@ guard off
	dsb
	pop	{r4-r11, pc}
	.type	mem_abort_ret, %function
	.thumb_func
mem_abort_ret:
	movs	r0, #1
	b	mem_done
	.ltorg
