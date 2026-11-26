@ boot0 boot-menu hook (Thumb-2). Appended to HMD's boot0 code at 0xd740 and called from 0x8030,
@ where boot0's boot1 loader computes its end block:
@     0x8018  movs r7, #2              start block (boot1)
@     0x802c  udiv r0, r1, r0          r0 = number of blocks of boot1
@     0x8030  adds r0, r0, #2          <- replaced by "bl hook" (4 bytes, together with the next one)
@     0x8032  str  r0, [sp, #0x58]     end block (exclusive)
@ The loader then reads blocks r7 .. end-1 to 0x80100000 and jumps to 0x80100200.
@
@ Before that, boot0 (0x7f10 -> 0x894a) scans the keypad (rows/cols 0-1 only, the same lines the boot ROM
@ uses) and keeps the raw result in RAM: [0x1048] = int_raw, [0x104c] = key_status. A press event in slot i
@ is int_raw bit i (0..3); its key code is byte i of key_status, & 0x77. Note fpdoom transposes keymap.bin
@ (dest[j*8+i] = keymap[i*8+j]), so keymap index 1 (key 7) is code 0x10 and index 8 (key 0) is code 0x01.
@ Stock boot0 uses code 0x10 (key 7) for "UART mode" and 0x11 (key 3) for "JTAG mode"; the boot ROM uses
@ 0x00 (key *) for download mode. Default menu key: 0x01 (key 0), unused by both (hardware-verified 2026-11-26:
@ holding 7 did nothing, i.e. it is not 0x01).
@
@ If the key is held: start block = PARAM_FIRST, end = PARAM_FIRST + PARAM_COUNT, i.e. the payload is
@ loaded instead of boot1, exactly the same way (same NAND reader, same ECC checks, same entry point).
@ Registers: may use r0-r3, r12; r4/r5 saved; r7 = start block (in/out). sp must be unchanged at the store.

	.syntax unified
	.thumb
	.text
	.global hook
	.thumb_func
hook:
	adds	r0, r0, #2		@ the replaced instruction: end = blocks + 2
	push	{r4, r5}
	adr	r4, params
	ldr	r1, [r4, #0]		@ &keyscan
	ldr	r2, [r1, #0]		@ int_raw
	ldr	r3, [r1, #4]		@ key_status
	ldr	r1, [r4, #4]		@ menu key code
	movs	r5, #4
1:	lsrs	r2, r2, #1		@ C = press event of this slot
	bcc	2f
	and	r12, r3, #0x77
	cmp	r12, r1
	beq	hit
2:	lsrs	r3, r3, #8
	subs	r5, r5, #1
	bne	1b
	b	done
hit:	ldr	r7, [r4, #8]		@ first payload block
	ldr	r5, [r4, #12]		@ payload block count
	adds	r0, r7, r5		@ end block
done:	pop	{r4, r5}
	str	r0, [sp, #0x58]		@ the replaced store
	bx	lr

	.p2align 2
params:					@ patched by tools/boot0_custom.py
	.word	0x1048			@ boot0's saved keypad scan
	.word	0x01			@ key code (0x01 = key 0)
	.word	605			@ first block
	.word	1			@ block count
