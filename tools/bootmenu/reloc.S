@ Payload entry (ARM). boot0 loads the payload blocks to 0x80100000 and jumps to 0x80100200 with the
@ MMU and caches off (boot0 0xbd94). This copies the embedded program (a boot-ROM style image: DHTB header
@ + code, linked for IRAM 0x6200) to 0x6200 and starts it at 0x6400 - the same place and the same way the
@ boot ROM starts boot0, FDL1 or fpdoom's SD-card bootloader.
@ Optional diagnostic: if the blink count (0x3f8) is not 0, the LCD backlight is flashed that many times first
@ (PMIC backlight registers as in fpdoom's ums9117 backlight_init/sys_brightness, all 4 channels = 0x14),
@ and left on. That shows "the menu key was seen and the payload runs" without any display driver.
@ Layout: 0x200 this code, 0x3f8 blink count, 0x3fc image length (bytes), 0x400 the image.

	.syntax unified
	.arm
	.text
	.global reloc
reloc:
	ldr	r4, blinks
	cmp	r4, #0
	blne	blink
	adr	r0, image
	ldr	r2, [r0, #-4]		@ length
	mov	r1, #0x6200
1:	ldr	r3, [r0], #4
	str	r3, [r1], #4
	subs	r2, r2, #4
	bgt	1b
	mov	r0, #0
	mcr	p15, 0, r0, c7, c5, 0	@ invalidate the I-cache (it is off; harmless)
	dsb
	isb
	mov	r0, #0x6400
	bx	r0			@ ARM entry, like the boot ROM

@ --- PMIC access through the ADI bus (0x40600000), as boot0 and fpdoom do ---
adi_write:				@ r0 = addr, r1 = value; clobbers r2, r3
	ldr	r2, =0x40600000
1:	ldr	r3, [r2, #0x30]
	tst	r3, #0x800		@ FIFO full
	bne	1b
	str	r1, [r0]
	bx	lr
adi_read:				@ r0 = addr -> r0; clobbers r2
	ldr	r2, =0x40600000
	str	r0, [r2, #0x28]
1:	ldr	r0, [r2, #0x2c]
	cmp	r0, #0
	blt	1b
	uxth	r0, r0
	bx	lr
adi_rmw:				@ r0 = addr, r1 = clear mask, r12 = set mask
	push	{r4, r5, lr}
	mov	r4, r0
	mov	r5, r1
	bl	adi_read
	bic	r1, r0, r5
	orr	r1, r1, r12
	mov	r0, r4
	bl	adi_write
	pop	{r4, r5, pc}
wait_ms:				@ r0 = ms, timer 0x4023000c counts ms (boot0 uses it too)
	ldr	r2, =0x4023000c
	ldr	r3, [r2]
1:	ldr	r1, [r2]
	sub	r1, r1, r3
	cmp	r1, r0
	blo	1b
	bx	lr
bl_set:					@ r0 = 1 on, 0 off
	push	{r4, lr}
	mov	r4, r0
	ldr	r0, =0x406081d8		@ bit 0 = off
	mov	r1, #1
	eor	r12, r4, #1
	bl	adi_rmw
	ldr	r0, =0x40608180		@ channel enables
	cmp	r4, #0
	ldrne	r1, =0xcccc
	moveq	r1, #0
	bl	adi_write
	pop	{r4, pc}
blink:					@ r4 = count
	push	{r4, lr}
	ldr	r0, =0x40608c08
	mov	r1, #0
	mov	r12, #0x200
	bl	adi_rmw
	ldr	r0, =0x40608c10
	mov	r1, #0
	mov	r12, #0x80
	bl	adi_rmw
	ldr	r0, =0x40608dec
	mov	r1, #5
	mov	r12, #0
	bl	adi_rmw
	ldr	r0, =0x406081c8
	mov	r1, #0xff
	mov	r12, #0
	bl	adi_rmw
	ldr	r0, =0x406081b8		@ 4 channels: level 0x14 (--bl_extra rgbw=0x14)
	mov	r1, #0x3f
	mov	r12, #0x14
	bl	adi_rmw
	ldr	r0, =0x406081bc
	mov	r1, #0x3f
	mov	r12, #0x14
	bl	adi_rmw
	ldr	r0, =0x406081c0
	mov	r1, #0x3f
	mov	r12, #0x14
	bl	adi_rmw
	ldr	r0, =0x406081c4
	mov	r1, #0x3f
	mov	r12, #0x14
	bl	adi_rmw
2:	mov	r0, #1
	bl	bl_set
	mov	r0, #300
	bl	wait_ms
	mov	r0, #0
	bl	bl_set
	mov	r0, #300
	bl	wait_ms
	ldr	r4, [sp]
	subs	r4, r4, #1
	str	r4, [sp]
	bne	2b
	mov	r0, #1			@ leave it on
	bl	bl_set
	pop	{r4, pc}
	.ltorg

	.org	reloc + 0x1f8
blinks:	.word	0			@ patched by tools/boot_payload.py (--blink N)
length:	.word	0			@ patched by tools/boot_payload.py
image:
